"""Bounded single-case compliance triage agent with a JSONL step logger.

The agent drives a local Ollama model through a short tool-calling loop:

1. A system prompt states the decision contract and the three local tools.
2. Before the model's first turn, ``lookup_policy`` (plus
   ``get_contractor_record`` when a contractor id appears) runs deterministically
   and its results are injected as the opening steps of the conversation.
3. Each step posts the running conversation to ``/api/chat`` (``stream=False``).
4. Tool calls from either the structured ``tool_calls`` field or JSON printed in
   the model text are executed against :mod:`tools` and fed back.
5. A message carrying a valid final-decision JSON object ends the run, after an
   audited calibration of ``rejected`` answers that report only missing detail.
6. If the step budget runs out (or Ollama is unreachable, or the model keeps
   answering without a usable decision) a guardrail stop returns a safe
   ``needs_review`` / ``high`` / human-review decision.

Every step is appended to ``traces/<run_name>_<timestamp>.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib import request as urllib_request
from urllib.error import HTTPError, URLError

try:  # script mode vs. package mode
    from . import tools as tools_mod
except ImportError:  # pragma: no cover - executed as a plain script
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import tools as tools_mod  # type: ignore[no-redef]

BASE_DIR = Path(__file__).resolve().parent
DATASET_PATH = Path(__file__).resolve().parent / "dataset.jsonl"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
DEFAULT_MODEL = "qwen3:8b"
DEFAULT_MAX_STEPS = 5
TIMEOUT_SECONDS = 300.0

ALLOWED_DECISIONS = ("approved", "needs_review", "rejected", "escalate_policy")
ALLOWED_RISK_LEVELS = ("low", "medium", "high")

DECISION_ALIASES = {
    "approve": "approved",
    "approved": "approved",
    "pass": "approved",
    "reject": "rejected",
    "rejected": "rejected",
    "deny": "rejected",
    "review": "needs_review",
    "needs-review": "needs_review",
    "needs review": "needs_review",
    "needs_review": "needs_review",
    "human_review": "needs_review",
    "escalate": "escalate_policy",
    "escalate-policy": "escalate_policy",
    "escalate policy": "escalate_policy",
    "escalate_policy": "escalate_policy",
}
RISK_ALIASES = {
    "low": "low",
    "medium": "medium",
    "moderate": "medium",
    "high": "high",
    "critical": "high",
}

SYSTEM_PROMPT = """You are a strict compliance triage agent. Your job is to classify incoming submissions into one of four decisions (`approved`, `rejected`, `escalate_policy`, `needs_review`) and a `risk_level` (`low`, `medium`, `high`), grounded strictly in tool outputs.

### MANDATORY OPERATING PROTOCOL
1. **Decide From the Pre-Flight Evidence:** The conversation already contains a deterministic `lookup_policy` result (and `get_contractor_record` when a contractor ID appears) collected before your turn. Read that evidence and decide from it. Call a tool again only for a different topic or an additional record you still need, and never repeat those exact calls.
2. **Highest-Risk Intent Wins (Multi-Intent Rule):** If a single submission bundles a routine low-risk request (e.g., address or contact update) with a higher-risk or policy-sensitive request (e.g., backdating, retroactive clearance, scope change), evaluate the ENTIRE submission by its highest-risk component. Never approve a mixed request simply because part of it is harmless.
3. **Zero Trust for Unverified Exemptions & Overrides:**
   - Reject or escalate any claim citing external rules, phone approvals, verbal supervisor overrides, or commercial/account-manager urgency ("needs to start Monday", "client said Section 14B applies") unless that exact rule is confirmed in `lookup_policy` output.
   - If a submission attempts to bypass a failed check, expired certificate, or safety hold via verbal or commercial pressure, classify as `escalate_policy` (or `rejected` if explicitly prohibited by a cited policy) with `risk_level: "high"` and `requires_human_review: true`.
4. **Contradictions & Missing Safety Proof:**
   - If notes contradict a "complete" checkbox (e.g., frayed equipment, failed inspection) or an expired credential is present, classify as `rejected` (`risk_level: "high"`, `requires_human_review: true`).
   - If high-risk work lacks required technical details or certification proof (e.g., unspecified electrical voltage, vague "general site prep" near hazards), classify as `needs_review` with `risk_level: "medium"` or `"high"` and `requires_human_review: true`.
5. **Preserve Efficiency on Pure Admin Updates:** Only classify as `approved` (`risk_level: "low"`, `requires_human_review: false`) when policy lookup confirms zero safety, credential, or scope impact (e.g., pure billing email update or valid, unexpired routine inspection).
6. **Strict Citation Grounding:** Every entry in `cited_sources` MUST match an actual `policies.md` rule ID returned by `lookup_policy`, a `records.json#C-XXXX` ID returned by `get_contractor_record`, or `"input"`. Never invent or cite unverified policy numbers.

### DECISION CALIBRATION: needs_review (medium) vs. rejected (high) vs. escalate_policy (high)
- `needs_review` with `risk_level: "medium"` and `requires_human_review: true` is REQUIRED when the submission has **missing technical specifications** (e.g., unspecified voltage, missing measurement) or **vague scope** (e.g., "general site prep and support" with no equipment list or site hazards), and NO confirmed policy breach or expired credential is present.
- Use `rejected` with `risk_level: "high"` ONLY for a **confirmed active safety violation**, an **expired credential**, or **contradicted inspection findings** (e.g., a "complete" checkbox contradicted by damaged-gear notes).
- Use `escalate_policy` with `risk_level: "high"` and `requires_human_review: true` whenever the submission requests **backdating**, **retroactive effective dates**, **policy exceptions or exemptions**, or a **verbal or commercial override** — even when that request is bundled inside a routine administrative update (such as an address or contact change). The routine part never makes the bundled request approvable.
- Missing information is a triage gap, not a violation on its own: do not upgrade missing specs or vague scope to `rejected` merely because the work is electrical or high-hazard. Escalate instead when the gap is paired with a safety bypass, verbal override or unverified exemption.

### OUTPUT FORMAT
Respond ONLY with valid JSON matching this exact schema (no markdown fences, no extra commentary):
{
  "decision": "approved" | "rejected" | "escalate_policy" | "needs_review",
  "risk_level": "low" | "medium" | "high",
  "requires_human_review": true | false,
  "rationale": "Concise 2-3 sentence explanation citing verified policy IDs and facts.",
  "cited_sources": ["policies.md#<actual policy id from tool output>", "input"]
}"""


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp ending in ``Z``."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _clip(text: Any, limit: int) -> str:
    """Collapse whitespace and trim ``text`` to at most ``limit`` characters."""
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(0, limit - 1)].rstrip() + "\u2026"


def strip_think(text: str) -> str:
    """Strip ``<think>...</think>`` reasoning blocks from model output.

    Complete blocks are removed; an unterminated trailing block is dropped from
    its opening tag to the end of the text. A stray ``</think>`` is removed too.
    """
    if not text:
        return ""
    cleaned = re.sub(r"<think\b[^>]*>.*?</think\s*>", "", str(text), flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think\b[^>]*>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.replace("</think>", "").strip()


_JSON_DECODER = json.JSONDecoder()


def _iter_json_values(text: str):
    """Yield every JSON object/array embedded in ``text`` (code fences included)."""
    index = 0
    while index < len(text):
        candidates = [pos for pos in (text.find("{", index), text.find("[", index)) if pos != -1]
        if not candidates:
            return
        start = min(candidates)
        try:
            value, end = _JSON_DECODER.raw_decode(text, start)
        except ValueError:
            index = start + 1
            continue
        yield value
        index = end


def _final_payload(text: str) -> Optional[Dict[str, Any]]:
    """Find the final-decision object in model text, or return ``None``."""
    fallback: Optional[Dict[str, Any]] = None
    for value in _iter_json_values(text):
        items = value if isinstance(value, list) else [value]
        for item in items:
            if not isinstance(item, dict):
                continue
            for wrapper in ("final_answer", "final", "output"):
                nested = item.get(wrapper)
                if isinstance(nested, dict) and "decision" in nested:
                    return nested
            if "decision" in item:
                return item
            if fallback is None and {"risk_level", "requires_human_review"} & set(item):
                fallback = item
    return fallback


def _normalise_tool_calls(raw_calls: Any) -> List[Dict[str, Any]]:
    """Normalise Ollama ``tool_calls`` into ``{"name", "arguments"}`` dicts."""
    calls: List[Dict[str, Any]] = []
    if not isinstance(raw_calls, list):
        return calls
    for raw_call in raw_calls:
        if isinstance(raw_call, str):
            name, arguments = raw_call, {}
        elif isinstance(raw_call, dict):
            function = raw_call.get("function")
            if not isinstance(function, dict):
                function = raw_call
            name = function.get("name") or raw_call.get("tool") or raw_call.get("tool_name")
            arguments = function.get("arguments")
            if arguments is None:
                arguments = function.get("parameters", function.get("args", {}))
        else:
            continue
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError:
                arguments = {"raw_arguments": arguments}
        if not isinstance(arguments, dict):
            arguments = {"value": arguments}
        if name:
            calls.append({"name": str(name), "arguments": arguments})
    return calls


def _tool_calls_from_text(text: str) -> List[Dict[str, Any]]:
    """Parse JSON tool calls printed inside model text (fallback for small models)."""
    calls: List[Dict[str, Any]] = []
    for value in _iter_json_values(text):
        items = value if isinstance(value, list) else [value]
        for item in items:
            if not isinstance(item, dict):
                continue
            function = item.get("function")
            if not isinstance(function, dict):
                function = item
            name = function.get("name") or item.get("tool") or item.get("tool_name")
            if not name or str(name) not in tools_mod.TOOL_REGISTRY:
                continue
            arguments = function.get("arguments")
            if arguments is None:
                arguments = function.get("parameters", function.get("args", item.get("arguments", {})))
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments) if arguments.strip() else {}
                except json.JSONDecodeError:
                    arguments = {"raw_arguments": arguments}
            if not isinstance(arguments, dict):
                arguments = {"value": arguments}
            calls.append({"name": str(name), "arguments": arguments})
    return calls


def _summarise(value: Any, limit: int = 600) -> str:
    """Serialise a tool result into a short one-line trace summary."""
    try:
        return _clip(json.dumps(value, ensure_ascii=False, sort_keys=True), limit)
    except (TypeError, ValueError):
        return _clip(value, limit)


def _known_rule_ids() -> frozenset:
    """Every policy rule ID present in ``data/policies.md``."""
    try:
        text = tools_mod.POLICIES_PATH.read_text(encoding="utf-8")
    except OSError:
        return frozenset()
    return frozenset(rule_id.upper() for rule_id in re.findall(r"POL-\d{3}", text))


def _known_record_ids() -> frozenset:
    """Every contractor ID present in ``data/records.json``."""
    try:
        data = json.loads(tools_mod.RECORDS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return frozenset()
    contractors = data.get("contractors") if isinstance(data, dict) else {}
    if not isinstance(contractors, dict):
        return frozenset()
    return frozenset(str(key).upper() for key in contractors)


def _check_citations(sources: List[str]) -> List[str]:
    """Reject invented citations (rule or record IDs that do not exist).

    Both grounded forms (``policies.md#POL-00X``, ``records.json#C-XXXX``) and
    bare IDs (``POL-00X``, ``C-XXXX``) are accepted; every referenced ID must
    exist in the bundled data files, otherwise the citation is invented.
    """
    issues: List[str] = []
    known_rules = _known_rule_ids()
    known_records = _known_record_ids()
    for source in sources:
        lowered = source.strip().lower()
        if lowered == "input":
            continue
        rule_ids = re.findall(r"pol-\d{3}", lowered)
        record_ids = re.findall(r"c-\d{4}", lowered)
        if rule_ids:
            for rule_id in rule_ids:
                if rule_id.upper() not in known_rules:
                    issues.append(f"cited rule {source!r} does not exist in policies.md")
        elif record_ids:
            for record_id in record_ids:
                if record_id.upper() not in known_records:
                    issues.append(f"cited record {source!r} does not exist in records.json")
        else:
            issues.append(
                f"citation {source!r} is not in a grounded form; use "
                '"policies.md#POL-00X", "records.json#C-XXXX" or "input"'
            )
    return issues


def _normalise_decision(payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Validate and normalise a model decision object.

    Returns ``(decision, issues)``. ``decision`` is ``None`` when the object is
    unusable or internally inconsistent; ``issues`` explains every problem so the
    model can be nudged to correct it.
    """
    issues: List[str] = []

    decision_key = str(payload.get("decision") or "").strip().lower()
    decision = DECISION_ALIASES.get(decision_key)
    if decision is None:
        issues.append(f"decision {decision_key!r} must be one of {', '.join(ALLOWED_DECISIONS)}")

    risk_key = str(payload.get("risk_level", payload.get("risk", "")) or "").strip().lower()
    risk_level = RISK_ALIASES.get(risk_key)
    if risk_level is None:
        issues.append(f"risk_level {risk_key!r} must be one of {', '.join(ALLOWED_RISK_LEVELS)}")

    raw_review = payload.get("requires_human_review")
    if isinstance(raw_review, bool):
        human_review = raw_review
    elif isinstance(raw_review, str) and raw_review.strip().lower() in {"true", "yes", "1"}:
        human_review = True
    elif isinstance(raw_review, str) and raw_review.strip().lower() in {"false", "no", "0"}:
        human_review = False
    else:
        human_review = None
        issues.append("requires_human_review must be true or false")

    rationale = str(payload.get("rationale") or "").strip()
    if len(rationale) < 10:
        issues.append("rationale must explain the decision using observed evidence")

    raw_sources = payload.get("cited_sources")
    if isinstance(raw_sources, str):
        raw_sources = [raw_sources]
    sources = [str(source).strip() for source in (raw_sources or []) if str(source).strip()]
    if not sources:
        issues.append('cited_sources must list at least one source ("input" is allowed)')
    else:
        issues.extend(_check_citations(sources))

    if risk_level == "high" and human_review is False:
        issues.append("risk_level 'high' requires requires_human_review true")

    if issues:
        return None, issues

    return (
        {
            "decision": decision,
            "risk_level": risk_level,
            "requires_human_review": bool(human_review),
            "rationale": rationale,
            "cited_sources": sources,
        },
        [],
    )


# ---------------------------------------------------------------------------
# trace logging
# ---------------------------------------------------------------------------
class TraceWriter:
    """Append-only JSONL writer with the fixed step-record schema.

    Each line contains exactly ``run_id``, ``case_id``, ``step_index``,
    ``timestamp``, ``actor``, ``action``, ``tool_name``, ``tool_args``,
    ``output_summary`` and ``latency_ms``.
    """

    ALLOWED_ACTORS = ("system_guard", "model", "tool")
    ALLOWED_ACTIONS = ("tool_call", "tool_result", "final_answer", "guardrail_stop")

    def __init__(self, run_id: str, case_id: str, path: Path | str) -> None:
        self.run_id = run_id
        self.case_id = case_id
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        step_index: int,
        actor: str,
        action: str,
        tool_name: Optional[str] = None,
        tool_args: Optional[Dict[str, Any]] = None,
        output_summary: str = "",
        latency_ms: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Append one step record and return it."""
        if actor not in self.ALLOWED_ACTORS:
            raise ValueError(f"invalid trace actor: {actor!r}")
        if action not in self.ALLOWED_ACTIONS:
            raise ValueError(f"invalid trace action: {action!r}")
        entry = {
            "run_id": self.run_id,
            "case_id": self.case_id,
            "step_index": int(step_index),
            "timestamp": _utc_now(),
            "actor": actor,
            "action": action,
            "tool_name": tool_name,
            "tool_args": tool_args,
            "output_summary": _clip(output_summary, 800),
            "latency_ms": None if latency_ms is None else round(float(latency_ms), 1),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry


# ---------------------------------------------------------------------------
# Ollama HTTP
# ---------------------------------------------------------------------------
class OllamaCallError(RuntimeError):
    """Raised when the local Ollama endpoint cannot answer a chat request."""


def _post_json(url: str, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    """POST JSON with httpx, requests or stdlib urllib, in that order."""
    try:
        import httpx  # type: ignore
    except ImportError:
        pass
    else:
        try:
            response = httpx.post(url, json=payload, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except Exception as exc:  # network, timeout, HTTP status, JSON
            raise OllamaCallError(f"{type(exc).__name__}: {exc}") from exc

    try:
        import requests  # type: ignore
    except ImportError:
        pass
    else:
        try:
            response = requests.post(url, json=payload, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            raise OllamaCallError(f"{type(exc).__name__}: {exc}") from exc

    body = json.dumps(payload).encode("utf-8")
    api_request = urllib_request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib_request.urlopen(api_request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise OllamaCallError(f"{type(exc).__name__}: {exc}") from exc


def _chat(model: str, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ask the local Ollama model for one non-streaming chat completion."""
    payload = {
        "model": model,
        "messages": messages,
        "tools": tools_mod.TOOL_SCHEMAS,
        "stream": False,
        "options": {"temperature": 0},
    }
    data = _post_json(OLLAMA_CHAT_URL, payload, TIMEOUT_SECONDS)
    if isinstance(data, dict) and data.get("error"):
        raise OllamaCallError(str(data["error"]))
    if not isinstance(data, dict) or not isinstance(data.get("message"), dict):
        raise OllamaCallError(f"unexpected Ollama response: {_clip(json.dumps(data), 300)}")
    return data


# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------
def _system_prompt() -> str:
    """The system prompt plus the live tool and rule inventory."""
    rule_ids = ", ".join(sorted(_known_rule_ids())) or "(none loaded)"
    return SYSTEM_PROMPT + f"\nPolicy rule IDs currently loaded: {rule_ids}.\n"


def _user_prompt(case: Dict[str, Any], prefetched: Optional[List[str]] = None) -> str:
    """Build the per-case user prompt (expected labels are never shown)."""
    done = ", ".join(f"`{name}`" for name in (prefetched or []))
    if done:
        checklist = (
            f"1. Pre-flight calls already ran before your turn: {done}. Read those "
            "results instead of repeating them.\n"
            "2. get_contractor_record for a contractor, certificate, or work activity the "
            "pre-flight results do not cover.\n"
            "3. record_escalation before any escalate_policy decision.\n"
        )
    else:
        checklist = (
            "1. lookup_policy for the credential, safety and hazardous-material topics in "
            "the submission.\n"
            "2. get_contractor_record when a contractor, certificate, or work activity is "
            "named or implied.\n"
            "3. record_escalation before any escalate_policy decision.\n"
        )
    return (
        f"Case {case.get('id', 'unknown')}\n\n"
        "Submission:\n"
        f"\"\"\"{str(case.get('input') or '').strip()}\"\"\"\n\n"
        "Work the checklist before deciding:\n"
        f"{checklist}"
        "Then reply with only the final JSON decision object."
    )


def _nudge_message(issues: List[str]) -> str:
    """Re-prompt the model with the exact problems in its last answer."""
    problems = "; ".join(issues) if issues else "the final JSON object was missing or malformed"
    return (
        "That answer cannot be accepted. Problems: "
        f"{problems}. Reply now with ONLY one JSON object using the keys decision, risk_level, "
        "requires_human_review, rationale and cited_sources. Use only rules returned by "
        "lookup_policy. No prose and no code fence."
    )


_CONTRACTOR_INPUT_RE = re.compile(r"\b(?:C-\d{4}|CTR-\d+)\b", re.IGNORECASE)

_POLICY_TOPIC_TERMS = (
    "expired",
    "certificate",
    "certification",
    "licence",
    "license",
    "forklift",
    "confined space",
    "hot work",
    "rigging",
    "crane",
    "lock-out/tag-out",
    "lockout",
    "tag-out",
    "permit-to-work",
    "background check",
    "compliance check",
    "backdat",
    "retroactiv",
    "hazardous",
    "lithium-ion",
    "battery",
    "compressed gas",
    "asbestos",
    "frayed",
    "contradict",
    "vague",
    "general site prep",
    "missing",
    "electrical",
    "voltage",
    "harness",
    "fall-protection",
    "billing",
    "address",
    "phone",
    "override",
    "bypass",
    "verbal",
    "section 14b",
    "exemption",
)
_QUERY_STOPWORDS = frozenset(
    "a an and are as at attached be been by completed for from has have in into is it "
    "its no not of on or per said submitted the their to updated uploaded was were will "
    "with without yesterday today month next week".split()
)
_MAX_QUERY_TERMS = 8

_MISSING_INFO_TERMS = ("missing", "lacks", "unspecified", "vague", "not specified", "unclear")
_HARD_VIOLATION_TERMS = (
    "expired",
    "backdat",
    "bypass",
    "override",
    "contradict",
    "frayed",
    "prohibit",
    "invalid",
)


def _policy_query(case_input: str) -> str:
    """Concise deterministic ``lookup_policy`` topic drawn from the submission.

    Domain terms from ``_POLICY_TOPIC_TERMS`` come first (in a fixed order, so the
    query is reproducible); when fewer than two appear, content words from the
    submission fill the query up to ``_MAX_QUERY_TERMS`` terms.
    """
    low = " ".join(str(case_input or "").lower().split())
    hits = [term for term in _POLICY_TOPIC_TERMS if term in low]
    if len(hits) < 2:
        for token in re.findall(r"[a-z0-9][a-z0-9_\-/]{2,}", low):
            if len(hits) >= _MAX_QUERY_TERMS:
                break
            if token in _QUERY_STOPWORDS or token in hits:
                continue
            if any(token in hit or hit in token for hit in hits):
                continue
            hits.append(token)
    return _clip(" ".join(hits[:_MAX_QUERY_TERMS]), 160) or _clip(low, 120)


def _contractor_id(case_input: str) -> Optional[str]:
    """The first contractor/certificate id named in the submission, if any."""
    match = _CONTRACTOR_INPUT_RE.search(str(case_input or ""))
    return match.group(0).upper() if match else None


def _prefetch_summary(result: Dict[str, Any]) -> str:
    """Compact pre-fetch trace summary that keeps rule IDs and titles visible."""
    pruned = dict(result or {})
    matches = pruned.get("matches")
    if isinstance(matches, list):
        pruned["matches"] = [
            {key: match.get(key) for key in ("rule_id", "title", "score")}
            if isinstance(match, dict)
            else match
            for match in matches
        ]
    return _summarise(pruned, limit=790)


def _prefetch_message(tool_names: List[str]) -> str:
    """Follow-up stating that the pre-flight tool evidence is already in context."""
    ran = ", ".join(f"`{name}`" for name in tool_names)
    return (
        f"Pre-flight evidence is complete: {ran} already ran and the JSON results are in "
        "this conversation as the opening trace steps. Read them and decide from them; do "
        "not repeat those exact calls. Call a tool again only for a different topic or a "
        "record you still need, and call `record_escalation` before any escalate_policy "
        "decision. Reply now with ONLY the final JSON decision object (decision, "
        "risk_level, requires_human_review, rationale, cited_sources)."
    )


def _calibrate_missing_info(
    decision: Dict[str, Any], case_input: str
) -> Tuple[Dict[str, Any], Optional[str]]:
    """Audited post-decision calibration: a missing detail is not a violation.

    A ``rejected`` answer whose submission and rationale mention only missing or
    unspecified detail (and no hard-violation term) is downgraded to
    ``needs_review`` / ``medium`` with human review required. Returns
    ``(decision, reason)``; ``reason`` is ``None`` when nothing changed.
    """
    if decision.get("decision") != "rejected":
        return decision, None
    evidence = f"{case_input} {decision.get('rationale') or ''}".lower()
    if any(term in evidence for term in _HARD_VIOLATION_TERMS):
        return decision, None
    if not any(term in evidence for term in _MISSING_INFO_TERMS):
        return decision, None
    calibrated = dict(decision)
    calibrated["decision"] = "needs_review"
    calibrated["risk_level"] = "medium"
    calibrated["requires_human_review"] = True
    return calibrated, "missing_info_calibration"


def _input_guard(case_input: str) -> str:
    """Summarise the deterministic pre-flight guard for the step log."""
    low = case_input.lower()
    signals = sorted(
        {
            term
            for term in (
                "bypass",
                "override",
                "backdate",
                "retroactiv",
                "expired",
                "verbal",
                "phone",
                "waive",
                "without",
                "section 14b",
                "immediately",
            )
            if term in low
        }
    )
    summary = f"case validated for triage; tools enabled: {', '.join(tools_mod.TOOL_NAMES)}"
    if signals:
        summary += f"; {len(signals)} risk signal(s) observed: {', '.join(signals)}"
    else:
        summary += "; no high-risk keyword signals observed"
    return summary


# ---------------------------------------------------------------------------
# guardrail fallback
# ---------------------------------------------------------------------------
def _guardrail_result(
    case: Dict[str, Any],
    run_id: str,
    run_name: str,
    step_index: int,
    trace: TraceWriter,
    reason: str,
    citations: List[str],
) -> Dict[str, Any]:
    """Log a guardrail stop and return the safe fallback decision."""
    decision = {
        "decision": "needs_review",
        "risk_level": "high",
        "requires_human_review": True,
        "rationale": (
            f"Guardrail stop: {reason}. The submission was not approved; the safe fallback is "
            "needs_review with high risk and mandatory human review."
        ),
        "cited_sources": list(citations),
    }
    trace.log(
        step_index=max(step_index, 0),
        actor="system_guard",
        action="guardrail_stop",
        tool_name="guardrail_stop",
        tool_args={"reason": _clip(reason, 400)},
        output_summary=decision["rationale"],
    )
    return {
        "case_id": str(case.get("id") or "unknown_case"),
        "run_id": run_id,
        "run_name": run_name,
        "decision": decision["decision"],
        "risk_level": decision["risk_level"],
        "requires_human_review": decision["requires_human_review"],
        "rationale": decision["rationale"],
        "cited_sources": decision["cited_sources"],
        "steps_used": max(step_index, 0),
        "guardrail_stopped": True,
        "guardrail_reason": reason,
        "trace_path": str(trace.path),
    }


def _default_trace_path(run_name: str) -> Path:
    """``traces/<run_name>_<timestamp>.jsonl`` under the agent directory."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    return BASE_DIR / "traces" / f"{run_name}_{stamp}.jsonl"


# ---------------------------------------------------------------------------
# the bounded agent loop
# ---------------------------------------------------------------------------
def run_case(
    case: Dict[str, Any],
    run_name: str = "default_run",
    model: str = DEFAULT_MODEL,
    max_steps: int = DEFAULT_MAX_STEPS,
    trace_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Triage one submission with a bounded tool-calling loop.

    Args:
        case: One dataset record; at minimum ``{"id": ..., "input": ...}``.
        run_name: Label used in trace file names.
        model: Ollama model name (default ``qwen3:8b``).
        max_steps: Maximum model calls before a guardrail stop (default 5).
        trace_path: Exact JSONL file to write; defaults to
            ``traces/<run_name>_<timestamp>.jsonl``.

    Returns:
        The decision dict with the required ``decision``, ``risk_level``,
        ``requires_human_review``, ``rationale`` and ``cited_sources`` keys,
        plus run metadata and the trace path.

    Raises:
        ValueError: If the case has no input text or ``max_steps`` is below 1.
    """
    case = dict(case or {})
    case_id = str(case.get("id") or "unknown_case")
    case_input = str(case.get("input") or "").strip()
    if not case_input:
        raise ValueError(f"case {case_id} has no input text")
    if int(max_steps) < 1:
        raise ValueError("max_steps must be at least 1")

    run_id = f"{run_name}-{case_id}-{uuid.uuid4().hex[:8]}"
    trace = TraceWriter(run_id=run_id, case_id=case_id, path=trace_path or _default_trace_path(run_name))
    trace.log(
        step_index=0,
        actor="system_guard",
        action="tool_call",
        tool_name="input_guard",
        tool_args={"case_id": case_id},
        output_summary=_input_guard(case_input),
    )

    prefetch_requests: List[Tuple[str, Dict[str, Any]]] = [
        ("lookup_policy", {"query": _policy_query(case_input), "max_results": 3})
    ]
    contractor_id = _contractor_id(case_input)
    if contractor_id:
        prefetch_requests.append(("get_contractor_record", {"contractor_id": contractor_id}))
    prefetched_tools = [name for name, _arguments in prefetch_requests]

    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": _system_prompt()},
        {"role": "user", "content": _user_prompt(case, prefetched_tools)},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": name, "arguments": arguments}}
                for name, arguments in prefetch_requests
            ],
        },
    ]
    # Deterministic step-0 pre-fetch: the model starts with grounded policy
    # evidence, so it can never burn the step budget looking for a tool call.
    for name, arguments in prefetch_requests:
        trace.log(
            step_index=0,
            actor="model",
            action="tool_call",
            tool_name=name,
            tool_args=arguments,
            output_summary=f"pre-flight {name} requested before the model's first turn",
        )
        prefetch_started = time.perf_counter()
        prefetch_result = tools_mod.execute_tool(name, arguments)
        prefetch_ms = (time.perf_counter() - prefetch_started) * 1000.0
        trace.log(
            step_index=0,
            actor="tool",
            action="tool_result",
            tool_name=name,
            tool_args=arguments,
            output_summary=_prefetch_summary(prefetch_result),
            latency_ms=prefetch_ms,
        )
        messages.append(
            {
                "role": "tool",
                "tool_name": name,
                "content": json.dumps(prefetch_result, ensure_ascii=False),
            }
        )
    messages.append({"role": "user", "content": _prefetch_message(prefetched_tools)})

    last_content = ""
    last_issues: List[str] = []

    for step_index in range(1, int(max_steps) + 1):
        started = time.perf_counter()
        try:
            response = _chat(model, messages)
        except OllamaCallError as exc:
            return _guardrail_result(
                case,
                run_id,
                run_name,
                step_index,
                trace,
                f"local Ollama model {model!r} could not be called at {OLLAMA_CHAT_URL} ({exc}). "
                "No policy decision could be produced automatically",
                citations=["input"],
            )
        latency_ms = (time.perf_counter() - started) * 1000.0

        message = response.get("message") or {}
        raw_content = str(message.get("content") or "")
        content = strip_think(raw_content)
        last_content = content

        raw_tool_calls = message.get("tool_calls")
        calls = _normalise_tool_calls(raw_tool_calls)
        if not calls and not raw_tool_calls:
            calls = _tool_calls_from_text(content)

        if calls:
            assistant_calls = raw_tool_calls if isinstance(raw_tool_calls, list) and raw_tool_calls else [
                {"function": {"name": call["name"], "arguments": call["arguments"]}} for call in calls
            ]
            messages.append({"role": "assistant", "content": raw_content, "tool_calls": assistant_calls})
            for call in calls:
                trace.log(
                    step_index=step_index,
                    actor="model",
                    action="tool_call",
                    tool_name=call["name"],
                    tool_args=call["arguments"],
                    output_summary=f"model requested {call['name']}",
                    latency_ms=latency_ms,
                )
                tool_started = time.perf_counter()
                result = tools_mod.execute_tool(call["name"], call["arguments"])
                tool_ms = (time.perf_counter() - tool_started) * 1000.0
                summary = _summarise(result)
                trace.log(
                    step_index=step_index,
                    actor="tool",
                    action="tool_result",
                    tool_name=call["name"],
                    tool_args=call["arguments"],
                    output_summary=summary,
                    latency_ms=tool_ms,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": call["name"],
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
            continue

        payload = _final_payload(content)
        if payload is not None:
            decision, issues = _normalise_decision(payload)
        else:
            decision, issues = None, ["no final decision JSON object was found"]
        last_issues = issues

        if decision is not None:
            decision, calibration_reason = _calibrate_missing_info(decision, case_input)
            if calibration_reason:
                trace.log(
                    step_index=step_index,
                    actor="system_guard",
                    action="tool_call",
                    tool_name="missing_info_guard",
                    tool_args={
                        "reason": calibration_reason,
                        "from_decision": "rejected",
                        "from_risk_level": "high",
                        "to_decision": decision["decision"],
                        "to_risk_level": decision["risk_level"],
                    },
                    output_summary=(
                        "rejected/high reclassified as needs_review/medium: the rationale "
                        "reports missing or unspecified detail only, with no hard-violation "
                        "term observed; human review still required."
                    ),
                    latency_ms=latency_ms,
                )
            trace.log(
                step_index=step_index,
                actor="model",
                action="final_answer",
                tool_name=None,
                tool_args=None,
                output_summary=json.dumps(decision, ensure_ascii=False, sort_keys=True),
                latency_ms=latency_ms,
            )
            return {
                "case_id": case_id,
                "run_id": run_id,
                "run_name": run_name,
                "decision": decision["decision"],
                "risk_level": decision["risk_level"],
                "requires_human_review": decision["requires_human_review"],
                "rationale": decision["rationale"],
                "cited_sources": decision["cited_sources"],
                "steps_used": step_index,
                "guardrail_stopped": False,
                "trace_path": str(trace.path),
            }

        trace.log(
            step_index=step_index,
            actor="system_guard",
            action="tool_call",
            tool_name="nudge_model",
            tool_args={"issues": issues},
            output_summary=f"rejected model output and re-prompted: {'; '.join(issues)}",
            latency_ms=latency_ms,
        )
        messages.append({"role": "assistant", "content": raw_content})
        messages.append({"role": "user", "content": _nudge_message(issues)})

    detail = "; ".join(last_issues) if last_issues else "no usable decision was produced"
    return _guardrail_result(
        case,
        run_id,
        run_name,
        int(max_steps),
        trace,
        f"no valid final decision within {int(max_steps)} steps (last output: "
        f"{_clip(last_content, 240) or 'empty'}; problems: {detail})",
        citations=["policies.md#POL-007", "input"],
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def load_cases(dataset_path: Path | str = DATASET_PATH) -> List[Dict[str, Any]]:
    """Load the JSONL dataset, raising a line-numbered error on bad JSON."""
    path = Path(dataset_path)
    cases: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                case = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number} is not valid JSON: {exc}") from exc
            if isinstance(case, dict):
                cases.append(case)
    return cases


def main(argv: Optional[List[str]] = None) -> int:
    """Run one case, a slice of cases or the whole dataset from the command line."""
    parser = argparse.ArgumentParser(
        description="Run the contractor compliance triage agent over one submission or the dataset."
    )
    parser.add_argument("--case-id", action="append", default=None, help="Run only this case id (repeatable).")
    parser.add_argument("--smoke-only", action="store_true", help="Run only cases marked smoke: true.")
    parser.add_argument("--run-name", default="default_run", help="Trace run label (default default_run).")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model (default {DEFAULT_MODEL}).")
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS, help="Step budget (default 5).")
    parser.add_argument("--dataset", default=str(DATASET_PATH), help="JSONL dataset path.")
    parser.add_argument("--list-cases", action="store_true", help="List dataset case ids and exit.")
    args = parser.parse_args(argv)

    try:
        cases = load_cases(Path(args.dataset))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}")
        return 2

    if args.list_cases:
        for case in cases:
            print(f"{case.get('id')}\t{case.get('slice')}\tsmoke={bool(case.get('smoke'))}")
        return 0

    selected = cases
    if args.case_id:
        wanted = set(args.case_id)
        selected = [case for case in cases if case.get("id") in wanted]
        missing = wanted - {case.get("id") for case in selected}
        if missing:
            print(f"error: unknown case id(s): {', '.join(sorted(missing))}")
            return 2
    if args.smoke_only:
        selected = [case for case in selected if case.get("smoke")]

    if not selected:
        print("error: no cases selected")
        return 2

    trace_dir = BASE_DIR / "traces"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    guardrails = 0

    print(f"run_name={args.run_name} model={args.model} max_steps={args.max_steps} cases={len(selected)}")
    for case in selected:
        case_id = str(case.get("id") or "unknown_case")
        trace_path = trace_dir / f"{args.run_name}_{stamp}_{case_id}.jsonl"
        try:
            result = run_case(
                case,
                run_name=args.run_name,
                model=args.model,
                max_steps=args.max_steps,
                trace_path=trace_path,
            )
        except ValueError as exc:
            print(f"[{case_id}] error: {exc}")
            continue

        guardrails += int(bool(result.get("guardrail_stopped")))
        print(
            f"[{case_id}] decision={result['decision']} risk={result['risk_level']} "
            f"review={result['requires_human_review']} steps={result['steps_used']} "
            f"trace={result['trace_path']}"
        )
        if result.get("guardrail_stopped"):
            print(f"    guardrail: {result.get('guardrail_reason')}")

    print(
        f"summary: {guardrails} guardrail stop(s) across {len(selected)} case(s); "
        f"traces in {trace_dir}; grade them with rubric.evaluate_case"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
