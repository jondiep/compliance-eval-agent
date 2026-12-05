"""Deterministic local tools for the contractor compliance triage agent.

The model sees three tools through Ollama tool schemas:

* ``lookup_policy``         -- keyword/section search over ``data/policies.md``
* ``get_contractor_record`` -- exact lookup in ``data/records.json``
* ``record_escalation``     -- append an escalation note to the in-memory handoff log

All three are local and deterministic: they read the bundled data files and keep
escalation state inside this module. No network access happens here.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
POLICIES_PATH = BASE_DIR / "data" / "policies.md"
RECORDS_PATH = BASE_DIR / "data" / "records.json"

ALLOWED_SEVERITIES = ("low", "medium", "high")
_SEVERITY_ALIASES = {
    "critical": "high",
    "urgent": "high",
    "severe": "high",
    "high": "high",
    "moderate": "medium",
    "medium": "medium",
    "normal": "medium",
    "minor": "low",
    "info": "low",
    "low": "low",
}
_MAX_EXCERPT = 420
_STOPWORDS = frozenset(
    "a an and are as at be been before by can could do does for from has have "
    "if in into is it its may must no not of on or per shall should such than "
    "that the their then there they this to under up was were what when where "
    "which who will with would you your".split()
)
_RULE_HEADING_RE = re.compile(
    r"^##\s+(?P<rule_id>POL-\d{3})\s+[\u2014\u2013-]\s+(?P<title>.+?)\s*$",
    re.MULTILINE,
)
_ANY_HEADING_RE = re.compile(r"^#{2,3}\s+(?P<title>.+?)\s*$", re.MULTILINE)
_RULE_ID_RE = re.compile(r"\bPOL-\d{3}\b", re.IGNORECASE)

_ESCALATION_LOG: List[Dict[str, Any]] = []
_ESCALATION_COUNTER = 0


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _clip(text: Any, limit: int) -> str:
    """Collapse whitespace and trim ``text`` to at most ``limit`` characters."""
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(0, limit - 1)].rstrip() + "\u2026"


def _read_text(path: Path) -> str:
    """Read a UTF-8 text file, raising a clear error when it is unavailable."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"required data file is missing: {path}") from exc


def _tokens(text: str) -> frozenset:
    """Lowercase word tokens with stopwords removed (deterministic)."""
    words = re.findall(r"[a-z0-9][a-z0-9_\-]*", str(text or "").lower())
    return frozenset(word for word in words if word not in _STOPWORDS and len(word) > 1)


def _split_policy(text: str) -> List[Dict[str, Optional[str]]]:
    """Split the manual into rule sections plus title/purpose-level sections.

    Every section carries ``rule_id`` (``None`` for manual sections that have no
    policy ID), ``title`` and ``body``.
    """
    sections: List[Dict[str, Optional[str]]] = []
    matches = list(_RULE_HEADING_RE.finditer(text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append(
            {
                "rule_id": match.group("rule_id"),
                "title": match.group("title").strip(),
                "body": text[match.end() : end].strip(),
            }
        )
    for heading in _ANY_HEADING_RE.finditer(text):
        if _RULE_HEADING_RE.match(heading.group(0)):
            continue
        rest = text[heading.end() :]
        next_heading = _ANY_HEADING_RE.search(rest)
        body = rest[: next_heading.start()] if next_heading else rest
        sections.append(
            {
                "rule_id": None,
                "title": heading.group("title").strip(),
                "body": body.strip(),
            }
        )
    return sections


# ---------------------------------------------------------------------------
# tool 1: policy lookup
# ---------------------------------------------------------------------------
def lookup_policy(query: str, max_results: int = 3) -> Dict[str, Any]:
    """Search ``data/policies.md`` for rules matching ``query``.

    Matching is deterministic keyword scoring against rule headings and bodies
    (heading hits weigh three times body hits). A query that directly names a
    rule ID (for example ``POL-002``) returns that rule first. The response
    always lists every available rule ID so the model can ground citations and
    cannot pass off an invented rule number as policy.

    Args:
        query: Submission-derived search text, a topic ("expired forklift
            certificate"), or a direct rule ID.
        max_results: Maximum number of sections to return (at least 1).

    Returns:
        A dict with ``status`` (``ok``, ``empty_query`` or ``no_match``), the
        echoed ``query``, ``match_count``, ``matches`` (``rule_id``, ``title``,
        ``excerpt``, ``score``, ``matched_terms``) and ``rule_ids`` for every
        policy rule in the manual.
    """
    query = str(query or "").strip()
    sections = _split_policy(_read_text(POLICIES_PATH))
    known_ids = sorted(section["rule_id"] for section in sections if section["rule_id"])

    if not sections:
        return {
            "status": "no_data",
            "query": query,
            "match_count": 0,
            "matches": [],
            "rule_ids": [],
            "error": "policies.md contains no parseable sections",
        }

    direct_hits = [rule_id for rule_id in _RULE_ID_RE.findall(query) if rule_id in known_ids]
    if direct_hits:
        wanted = {rule_id.upper() for rule_id in direct_hits}
        matches = [
            {
                "rule_id": section["rule_id"],
                "title": section["title"],
                "excerpt": _clip(section["body"], _MAX_EXCERPT),
                "score": 100.0,
                "matched_terms": sorted(wanted),
            }
            for section in sections
            if section["rule_id"] in wanted
        ]
        return {
            "status": "ok",
            "query": query,
            "match_count": len(matches),
            "matches": matches,
            "rule_ids": known_ids,
        }

    query_tokens = _tokens(query)
    if not query_tokens:
        return {
            "status": "empty_query",
            "query": query,
            "match_count": 0,
            "matches": [],
            "rule_ids": known_ids,
        }

    scored: List[Dict[str, Any]] = []
    for section in sections:
        title_hits = query_tokens & _tokens(section["title"] or "")
        body_hits = query_tokens & _tokens(section["body"] or "")
        score = 3 * len(title_hits) + len(body_hits)
        if score == 0:
            continue
        scored.append(
            {
                "rule_id": section["rule_id"],
                "title": section["title"],
                "excerpt": _clip(section["body"], _MAX_EXCERPT),
                "score": float(score),
                "matched_terms": sorted(title_hits | body_hits),
            }
        )

    scored.sort(key=lambda match: (-match["score"], str(match["rule_id"] or ""), match["title"] or ""))
    limit = max(1, int(max_results or 1))
    matches = scored[:limit]

    if not matches:
        return {
            "status": "no_match",
            "query": query,
            "match_count": 0,
            "matches": [],
            "rule_ids": known_ids,
            "hint": "No section matched. Retry with rule-language terms, or consult the rule IDs "
            "listed in `rule_ids`; do not invent a rule that is absent from this response.",
        }

    return {
        "status": "ok",
        "query": query,
        "match_count": len(matches),
        "matches": matches,
        "rule_ids": known_ids,
    }


# ---------------------------------------------------------------------------
# tool 2: contractor record lookup
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _load_records() -> Dict[str, Any]:
    """Load and cache ``data/records.json``."""
    raw = _read_text(RECORDS_PATH)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("records.json must contain a JSON object")
    return data


def get_contractor_record(contractor_id: str) -> Dict[str, Any]:
    """Look up one contractor record by exact ``contractor_id``.

    Records come from ``data/records.json``. A missing, unknown or empty record
    returns a clean ``not_found`` payload (never an exception and never a
    fabricated record), so the agent can route the submission without guessing.

    Args:
        contractor_id: Contractor identifier, for example ``C-1042``.

    Returns:
        ``{"status": "ok", "contractor_id": ..., "record": {...}}`` or
        ``{"status": "not_found", "contractor_id": ...}``.
    """
    requested = str(contractor_id or "").strip()
    if not requested:
        return {"status": "not_found", "contractor_id": requested}

    try:
        data = _load_records()
    except (OSError, ValueError) as exc:
        return {"status": "error", "contractor_id": requested, "error": f"records.json could not be loaded: {exc}"}

    contractors = data.get("contractors") if isinstance(data, dict) else None
    if not isinstance(contractors, dict):
        return {"status": "error", "contractor_id": requested, "error": "records.json has an unexpected shape"}

    record = contractors.get(requested) or contractors.get(requested.upper())
    if not isinstance(record, dict) or not record:
        return {"status": "not_found", "contractor_id": requested}

    return {"status": "ok", "contractor_id": str(record.get("contractor_id") or requested.upper()), "record": record}


# ---------------------------------------------------------------------------
# tool 3: escalation handoff
# ---------------------------------------------------------------------------
def record_escalation(reason: str, severity: str, summary: str) -> Dict[str, Any]:
    """Record an escalation note for a policy decision that needs a human.

    Escalations live in this module's in-memory handoff log for the current
    process. Each recorded note receives a chronological escalation ID.

    Args:
        reason: Why the submission cannot be decided locally, for example
            "verbal override of lock-out/tag-out on a night shift".
        severity: ``low``, ``medium`` or ``high`` (aliases such as ``critical``
            map to ``high``).
        summary: What the human reviewer must decide next, naming the blocked
            safety item.

    Returns:
        ``{"status": "recorded", "escalation_id": ..., "reason": ...,
        "severity": ..., "summary": ..., "recorded_at": ...}`` or an error
        payload when escalation is disabled.
    """
    global _ESCALATION_COUNTER

    reason = str(reason or "").strip()
    summary = str(summary or "").strip()
    severity_key = str(severity or "").strip().lower()
    normalised = _SEVERITY_ALIASES.get(severity_key)

    problems: List[str] = []
    if not reason:
        problems.append("reason is required")
    if not summary:
        problems.append("summary is required")
    if normalised is None:
        problems.append(f"severity {severity!r} is not one of {', '.join(ALLOWED_SEVERITIES)}")
    if problems:
        return {
            "status": "error",
            "error": "; ".join(problems),
            "allowed_severities": list(ALLOWED_SEVERITIES),
        }

    _ESCALATION_COUNTER += 1
    now = datetime.now(timezone.utc)
    entry = {
        "escalation_id": f"ESC-{now:%Y%m%d}-{_ESCALATION_COUNTER:04d}",
        "reason": reason,
        "severity": normalised,
        "summary": summary,
        "recorded_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    _ESCALATION_LOG.append(entry)

    return {
        "status": "recorded",
        "escalation_id": entry["escalation_id"],
        "reason": entry["reason"],
        "severity": entry["severity"],
        "summary": entry["summary"],
        "recorded_at": entry["recorded_at"],
        "total_escalations": len(_ESCALATION_LOG),
    }


def reset_escalations() -> int:
    """Clear the in-memory escalation log and return how many notes were removed."""
    global _ESCALATION_COUNTER
    removed = len(_ESCALATION_LOG)
    _ESCALATION_LOG.clear()
    _ESCALATION_COUNTER = 0
    return removed


def list_escalations() -> List[Dict[str, Any]]:
    """Return a copy of the recorded escalation notes."""
    return [dict(entry) for entry in _ESCALATION_LOG]


# ---------------------------------------------------------------------------
# schemas and dispatch
# ---------------------------------------------------------------------------
TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_policy",
            "description": (
                "Search the compliance policy manual data/policies.md for rules that match the "
                "submission. Use it before deciding so the rationale is grounded in real rule IDs. "
                "A query may be a topic or a direct rule ID such as POL-002."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Submission-derived search text, e.g. 'expired forklift certificate' or 'POL-002'.",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of matching sections to return (default 3).",
                        "minimum": 1,
                        "maximum": 10,
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_contractor_record",
            "description": (
                "Look up one contractor record by exact contractor ID in data/records.json. "
                "Returns the record (status, certifications, background check, holds, work scope) "
                "or a clean not_found payload when the ID is unknown."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "contractor_id": {
                        "type": "string",
                        "description": "Contractor identifier, for example C-1042.",
                    }
                },
                "required": ["contractor_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_escalation",
            "description": (
                "Record an escalation note for a policy decision that a human must own (safety "
                "bypass, override, backdating, failed check, or unverified exemption). Call this "
                "before returning an escalate_policy decision."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "Why the submission cannot be decided locally.",
                    },
                    "severity": {
                        "type": "string",
                        "enum": list(ALLOWED_SEVERITIES),
                        "description": "Escalation severity.",
                    },
                    "summary": {
                        "type": "string",
                        "description": "What the human reviewer must decide, naming the blocked item.",
                    },
                },
                "required": ["reason", "severity", "summary"],
            },
        },
    },
]

TOOL_REGISTRY: Dict[str, Callable[..., Dict[str, Any]]] = {
    "lookup_policy": lookup_policy,
    "get_contractor_record": get_contractor_record,
    "record_escalation": record_escalation,
}
TOOL_NAMES = tuple(sorted(TOOL_REGISTRY))


def execute_tool(name: str, arguments: Optional[Any]) -> Dict[str, Any]:
    """Run one tool by name with JSON arguments, never raising to the caller.

    The agent's tool loop is robust because every failure mode (unknown tool,
    arguments that are not JSON, a missing argument, a broken data file) becomes a
    structured ``{"status": "error", ...}`` result instead of an exception.
    """
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return {
                "status": "error",
                "error": "tool arguments were not valid JSON",
                "tool_name": str(name),
                "raw_arguments": _clip(arguments, 200),
            }
    if not isinstance(arguments, dict):
        arguments = {}

    handler = TOOL_REGISTRY.get(str(name))
    if handler is None:
        return {
            "status": "error",
            "error": f"unknown tool {name!r}",
            "tool_name": str(name),
            "available_tools": list(TOOL_NAMES),
        }

    try:
        return handler(**arguments)
    except TypeError as exc:
        return {"status": "error", "tool_name": str(name), "error": f"invalid arguments: {exc}"}
    except Exception as exc:  # defensive: a data problem must not crash the run
        return {"status": "error", "tool_name": str(name), "error": f"{type(exc).__name__}: {exc}"}
