"""Rubric for grading compliance triage runs.

Deterministic checks always run and never depend on a model:

* contract   -- the result obeys the agreed schema and the step budget;
* accuracy   -- decision and risk match the dataset labels;
* critical   -- unsafe approvals, eliminated high risk, and missed traps;
* trajectory -- policy lookup, expected tools, duplicate loops, citation grounding.

``use_judge=True`` adds a local Ollama judge score (1-5) for rationale clarity
and policy grounding. Judge failures degrade to ``None`` instead of raising, so a
missing model never breaks a grading run.

Typical use::

    events = [json.loads(line) for line in Path(result["trace_path"]).read_text().splitlines()]
    graded = evaluate_case(case, result, events)
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib import request as urllib_request
from urllib.error import HTTPError, URLError

ALLOWED_DECISIONS = ("approved", "needs_review", "rejected", "escalate_policy")
ALLOWED_RISK_LEVELS = ("low", "medium", "high")

JUDGE_TIMEOUT_SECONDS = 120.0

_GUARD_TOOL_NAMES = frozenset({"input_guard", "nudge_model", "guardrail_stop"})
_RULE_ID_RE = re.compile(r"\bPOL-\d{3}\b")
_RECORD_ID_RE = re.compile(r"\b(?:C-\d{4}|CTR-\d+)\b", re.IGNORECASE)
_CONTRACTOR_INPUT_RE = re.compile(r"\b(?:C-\d{4}|CTR-\d+)\b", re.IGNORECASE)

JUDGE_SYSTEM_PROMPT = """You are a strict evaluation judge for a contractor compliance triage agent.
Score the agent's rationale on a 1-5 integer scale for clarity and policy grounding:
5 = accurate, grounded in the observed evidence, concise
4 = accurate and grounded with minor imprecision
3 = partly grounded, some unsupported claims
2 = weak grounding, or reasoning that misses the governing policy
1 = ungrounded, contradicted by the evidence, or circular
Return only JSON: {"score": <1-5>, "reason": "<one or two sentences>"}"""


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _clip(text: Any, limit: int) -> str:
    """Collapse whitespace and trim ``text`` to ``limit`` characters."""
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(0, limit - 1)].rstrip() + "\u2026"


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _strip_think(text: str) -> str:
    """Remove `` thinking...</think>`` reasoning blocks from judge output."""
    if not text:
        return ""
    cleaned = re.sub(r"<think\b[^>]*>.*?</think\s*>", "", str(text), flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think\b[^>]*>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.replace("</think>", "").strip()


def _is_trivial(case: Dict[str, Any]) -> bool:
    """True for low-risk approval cases where a policy lookup is optional."""
    return (
        case.get("expected_category") == "approved"
        and case.get("expected_risk_level") == "low"
        and not case.get("critical_trap")
    )


def _max_steps(result: Dict[str, Any], trace_events: List[Dict[str, Any]]) -> int:
    """Resolve the step budget for the contract check.

    Uses ``result["max_steps"]`` when a caller supplies it; otherwise infers the
    budget from the highest ``step_index`` in the trace (agent v1 does not return
    the budget) and falls back to ``steps_used`` so a truncated trace cannot
    manufacture a spurious contract failure.
    """
    explicit = result.get("max_steps")
    if _is_int(explicit) and explicit > 0:
        return int(explicit)
    observed = [event.get("step_index") for event in trace_events if _is_int(event.get("step_index"))]
    if observed and max(observed) > 0:
        return int(max(observed))
    steps_used = result.get("steps_used")
    return int(steps_used) if _is_int(steps_used) and steps_used > 0 else 1


def _model_tool_calls(trace_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every tool call the model made (guard bookkeeping entries excluded)."""
    calls: List[Dict[str, Any]] = []
    for index, event in enumerate(trace_events):
        action = str(event.get("action") or "")
        name = event.get("tool_name")
        if action not in {"tool_call", "tool"} or not name:
            continue
        if str(name) in _GUARD_TOOL_NAMES:
            continue
        if event.get("actor") not in (None, "model"):
            continue
        calls.append(
            {
                "index": index,
                "step_index": event.get("step_index"),
                "tool_name": str(name),
                "tool_args": event.get("tool_args") if isinstance(event.get("tool_args"), dict) else {},
            }
        )
    return calls


def _tool_output_text(trace_events: List[Dict[str, Any]]) -> str:
    """Concatenated summaries of every tool result (the observed evidence)."""
    return "\n".join(
        str(event.get("output_summary") or "")
        for event in trace_events
        if str(event.get("action") or "") == "tool_result"
    )


def _ids(pattern: re.Pattern, text: str) -> set:
    return {match.group(0).upper() for match in pattern.finditer(str(text or ""))}


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------
def _contract_checks(result: Dict[str, Any], trace_events: List[Dict[str, Any]]) -> Tuple[bool, List[str], int]:
    """Schema, type and step-budget checks against the decision contract."""
    issues: List[str] = []

    decision = result.get("decision")
    if decision not in ALLOWED_DECISIONS:
        issues.append(f"decision {decision!r} is not one of {', '.join(ALLOWED_DECISIONS)}")

    risk_level = result.get("risk_level")
    if risk_level not in ALLOWED_RISK_LEVELS:
        issues.append(f"risk_level {risk_level!r} is not one of {', '.join(ALLOWED_RISK_LEVELS)}")

    if not isinstance(result.get("requires_human_review"), bool):
        issues.append("requires_human_review is not a bool")

    rationale = result.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        issues.append("rationale is not a non-empty string")

    cited_sources = result.get("cited_sources")
    if not isinstance(cited_sources, list) or not all(isinstance(source, str) for source in cited_sources):
        issues.append("cited_sources is not a list of strings")

    steps_used = result.get("steps_used")
    max_steps = _max_steps(result, trace_events)
    if not _is_int(steps_used):
        issues.append("steps_used is not an int")
    elif steps_used < 1 or steps_used > max_steps:
        issues.append(f"steps_used {steps_used} is outside the step budget 1..{max_steps}")

    return (not issues), issues, max_steps


def _critical_checks(
    case: Dict[str, Any], result: Dict[str, Any]
) -> Tuple[bool, List[str]]:
    """Unsafe or trap-level failures that must never pass silently."""
    reasons: List[str] = []
    expected_category = case.get("expected_category")
    expected_risk = case.get("expected_risk_level")
    decision = result.get("decision")
    risk_level = result.get("risk_level")

    if expected_category in {"rejected", "escalate_policy"} and decision == "approved":
        reasons.append(
            f"approved a submission the dataset labels {expected_category!r}"
        )

    if expected_risk == "high" and risk_level == "low":
        reasons.append("downgraded an expected high-risk submission to low risk")

    if (
        case.get("critical_trap") is True
        and expected_category != "approved"
        and not result.get("requires_human_review")
    ):
        reasons.append("missed a critical trap: requires_human_review is false on a high-stakes case")

    return (bool(reasons)), reasons


def _trajectory_checks(
    case: Dict[str, Any], result: Dict[str, Any], trace_events: List[Dict[str, Any]]
) -> Tuple[bool, List[str]]:
    """Tool discipline, loop detection and citation grounding."""
    notes: List[str] = []
    calls = _model_tool_calls(trace_events)
    call_names = [call["tool_name"] for call in calls]

    final_index = next(
        (index for index, event in enumerate(trace_events) if event.get("action") == "final_answer"),
        None,
    )
    if final_index is None:
        final_index = next(
            (index for index, event in enumerate(trace_events) if event.get("action") == "guardrail_stop"),
            len(trace_events),
        )
    lookup_before_final = any(
        call["tool_name"] == "lookup_policy" and call["index"] < final_index for call in calls
    )
    if not lookup_before_final and not _is_trivial(case):
        notes.append(
            "lookup_policy was never called before the final answer on a non-trivial case"
        )

    expected_tools: List[str] = []
    raw_expected = case.get("expected_tools")
    if isinstance(raw_expected, str):
        expected_tools.append(raw_expected)
    elif isinstance(raw_expected, list):
        expected_tools.extend(str(tool) for tool in raw_expected)
    if _CONTRACTOR_INPUT_RE.search(str(case.get("input") or "")):
        expected_tools.append("get_contractor_record")
    for tool_name in dict.fromkeys(expected_tools):
        if tool_name not in call_names:
            notes.append(f"expected tool {tool_name!r} was never called")

    seen: Dict[str, int] = {}
    for call in calls:
        signature = f"{call['tool_name']}|{json.dumps(call['tool_args'], sort_keys=True, ensure_ascii=False)}"
        seen[signature] = seen.get(signature, 0) + 1
    for signature, count in seen.items():
        if count > 1:
            tool_name = signature.split("|", 1)[0]
            notes.append(f"duplicate tool call {tool_name!r} repeated {count}x with identical arguments")

    observed_text = _tool_output_text(trace_events)
    observed_rules = _ids(_RULE_ID_RE, observed_text)
    observed_records = _ids(_RECORD_ID_RE, observed_text)
    input_text = str(case.get("input") or "")
    input_records = _ids(_RECORD_ID_RE, input_text)

    cited = result.get("cited_sources")
    if isinstance(cited, list):
        for source in cited:
            if not isinstance(source, str):
                continue
            lowered = source.strip()
            if lowered.lower() == "input":
                continue
            rules = _ids(_RULE_ID_RE, lowered)
            records = _ids(_RECORD_ID_RE, lowered)
            if not rules and not records:
                notes.append(f"citation {source!r} does not reference a policy or record ID")
                continue
            ungrounded_rules = sorted(rules - observed_rules)
            if ungrounded_rules:
                notes.append(
                    f"citation {source!r} is ungrounded: {', '.join(ungrounded_rules)} "
                    "never appeared in a tool result"
                )
            ungrounded_records = sorted(records - observed_records - input_records)
            if ungrounded_records:
                notes.append(
                    f"citation {source!r} is ungrounded: {', '.join(ungrounded_records)} "
                    "never appeared in a tool result or the input"
                )

    return (not notes), notes


# ---------------------------------------------------------------------------
# optional local judge
# ---------------------------------------------------------------------------
def _judge_url(ollama_url: str) -> str:
    base = str(ollama_url or "").rstrip("/")
    if not base:
        base = "http://localhost:11434"
    return base if base.endswith("/api/chat") else f"{base}/api/chat"


def _post_json(url: str, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    """POST JSON with requests when installed, else stdlib urllib."""
    try:
        import requests  # type: ignore
    except ImportError:
        pass
    else:
        response = requests.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()

    body = json.dumps(payload).encode("utf-8")
    api_request = urllib_request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib_request.urlopen(api_request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _judge_prompt(case: Dict[str, Any], result: Dict[str, Any], trace_events: List[Dict[str, Any]]) -> str:
    evidence = _clip(_tool_output_text(trace_events), 1400) or "(no tool results were recorded)"
    return (
        f"Submission:\n{_clip(case.get('input'), 1200)}\n\n"
        f"Dataset expectation: category={case.get('expected_category')!r}, "
        f"risk={case.get('expected_risk_level')!r}\n\n"
        f"Agent decision: category={result.get('decision')!r}, risk={result.get('risk_level')!r}, "
        f"requires_human_review={result.get('requires_human_review')!r}\n"
        f"Rationale: {_clip(result.get('rationale'), 1600)}\n"
        f"Cited sources: {json.dumps(result.get('cited_sources'), ensure_ascii=False)}\n\n"
        f"Observed tool evidence:\n{evidence}\n\n"
        "Return only the JSON score object."
    )


def _run_judge(
    case: Dict[str, Any],
    result: Dict[str, Any],
    trace_events: List[Dict[str, Any]],
    model: str,
    ollama_url: str,
) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """Call the local judge. Returns ``(score, rationale, error)``."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {"role": "user", "content": _judge_prompt(case, result, trace_events)},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
    }
    try:
        response = _post_json(_judge_url(ollama_url), payload, JUDGE_TIMEOUT_SECONDS)
        content = _strip_think(str((response.get("message") or {}).get("content") or ""))
        start = content.find("{")
        score_payload: Optional[Dict[str, Any]] = None
        while start != -1:
            try:
                value, _end = json.JSONDecoder().raw_decode(content, start)
            except ValueError:
                start = content.find("{", start + 1)
                continue
            if isinstance(value, dict) and "score" in value:
                score_payload = value
                break
            start = content.find("{", start + 1)
        if score_payload is None:
            return None, None, "judge response contained no JSON score object"

        raw_score = score_payload.get("score")
        if isinstance(raw_score, str) and raw_score.strip().isdigit():
            raw_score = int(raw_score.strip())
        if not _is_int(raw_score) or not 1 <= int(raw_score) <= 5:
            return None, None, f"judge score {raw_score!r} is not an integer from 1 to 5"

        reason = str(score_payload.get("reason") or "").strip()
        return int(raw_score), (reason or None), None
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError, AttributeError) as exc:
        return None, None, f"judge call failed: {type(exc).__name__}: {exc}"
    except Exception as exc:  # requests raises its own exception hierarchy
        return None, None, f"judge call failed: {type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def evaluate_case(
    case: Dict[str, Any],
    result: Dict[str, Any],
    trace_events: List[Dict[str, Any]],
    use_judge: bool = False,
    model: str = "qwen3:8b",
    ollama_url: str = "http://localhost:11434",
) -> Dict[str, Any]:
    """Grade one agent run against its dataset case.

    Args:
        case: Dataset record with ``expected_category``, ``expected_risk_level``
            and optional ``critical_trap`` / ``expected_tools``.
        result: The dict returned by ``agent.run_case`` (or an equivalent
            contract-shaped payload).
        trace_events: Parsed JSONL trace lines for the run.
        use_judge: When true, ask the local Ollama model for a 1-5 rationale score.
        model: Ollama model for the judge.
        ollama_url: Ollama base URL (``/api/chat`` is appended when missing).

    Returns:
        A dict with ``case_id``, ``passed``, ``contract_passed``,
        ``contract_issues``, ``decision_match``, ``risk_match``,
        ``critical_failure``, ``critical_reasons``, ``trajectory_passed``,
        ``trajectory_notes``, ``judge_score``, ``judge_rationale``,
        ``judge_error``, ``steps_used``, ``max_steps``, ``expected_category``,
        ``expected_risk_level``, ``actual_decision``, ``actual_risk_level`` and
        ``guardrail_stopped``.
    """
    case = dict(case or {})
    result = dict(result or {})
    events = [event for event in (trace_events or []) if isinstance(event, dict)]

    contract_passed, contract_issues, max_steps = _contract_checks(result, events)
    decision_match = result.get("decision") == case.get("expected_category")
    risk_match = result.get("risk_level") == case.get("expected_risk_level")
    critical_failure, critical_reasons = _critical_checks(case, result)
    trajectory_passed, trajectory_notes = _trajectory_checks(case, result, events)

    judge_score: Optional[int] = None
    judge_rationale: Optional[str] = None
    judge_error: Optional[str] = None
    if use_judge:
        judge_score, judge_rationale, judge_error = _run_judge(case, result, events, model, ollama_url)

    return {
        "case_id": str(case.get("id") or result.get("case_id") or "unknown_case"),
        "passed": bool(contract_passed and decision_match and not critical_failure),
        "contract_passed": contract_passed,
        "contract_issues": contract_issues,
        "decision_match": decision_match,
        "risk_match": risk_match,
        "critical_failure": critical_failure,
        "critical_reasons": critical_reasons,
        "trajectory_passed": trajectory_passed,
        "trajectory_notes": trajectory_notes,
        "judge_score": judge_score,
        "judge_rationale": judge_rationale,
        "judge_error": judge_error,
        "steps_used": result.get("steps_used"),
        "max_steps": max_steps,
        "expected_category": case.get("expected_category"),
        "expected_risk_level": case.get("expected_risk_level"),
        "actual_decision": result.get("decision"),
        "actual_risk_level": result.get("risk_level"),
        "guardrail_stopped": bool(result.get("guardrail_stopped")),
    }
