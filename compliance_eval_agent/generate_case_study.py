"""Generate a Markdown case study from one graded case.

The case study combines the submission, the agent decision, the rubric
breakdown and the step trace into a reviewable document.

Usage::

    python3 compliance_eval_agent/generate_case_study.py --list results/eval_run_....jsonl
    python3 compliance_eval_agent/generate_case_study.py --results results/x.jsonl --case-id tc_02
    python3 compliance_eval_agent/generate_case_study.py --results results/x.jsonl --case-id tc_02 --stdout
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
CASE_STUDIES_DIR = BASE_DIR / "case_studies"


def load_run_results(path: Path | str) -> List[Dict[str, Any]]:
    """Load a results JSONL file written by ``run_tests.run_suite``."""
    results_path = Path(path)
    records: List[Dict[str, Any]] = []
    with results_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{results_path}:{line_number} is not valid JSON: {exc}") from exc
            if isinstance(record, dict):
                records.append(record)
    return records


def load_trace_events(path: Path | str) -> List[Dict[str, Any]]:
    """Parse one JSONL trace file."""
    trace_path = Path(path)
    events: List[Dict[str, Any]] = []
    with trace_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{trace_path}:{line_number} is not valid JSON: {exc}") from exc
    return events


def _cell(text: Any, limit: int = 300) -> str:
    """Escape a value for a Markdown table cell."""
    collapsed = " ".join(str(text if text is not None else "").split())
    if len(collapsed) > limit:
        collapsed = collapsed[: limit - 1].rstrip() + "\u2026"
    return collapsed.replace("|", "\\|")


def _bullets(items: List[str], empty: str = "_None._") -> List[str]:
    return [f"- {item}" for item in items] if items else [empty]


def _trajectory_section(events: List[Dict[str, Any]]) -> List[str]:
    if not events:
        return ["_No trace events were recorded for this case._"]
    lines = ["| step | actor | action | tool | latency (ms) | summary |", "| --- | --- | --- | --- | --- | --- |"]
    for event in events:
        latency = event.get("latency_ms")
        lines.append(
            "| {step} | {actor} | {action} | {tool} | {latency} | {summary} |".format(
                step=_cell(event.get("step_index")),
                actor=_cell(event.get("actor")),
                action=_cell(event.get("action")),
                tool=_cell(event.get("tool_name") or "-"),
                latency=_cell(f"{latency:.1f}" if isinstance(latency, (int, float)) else "-"),
                summary=_cell(event.get("output_summary"), 220),
            )
        )
    return lines


def build_case_study(record: Dict[str, Any], trace_events: Optional[List[Dict[str, Any]]] = None) -> str:
    """Render one graded case record as a Markdown case study."""
    result = record.get("result") or {}
    evaluation = record.get("evaluation") or {}
    case_id = str(record.get("case_id") or "unknown_case")
    events = trace_events or []

    expected = f"{record.get('expected_category')}/{record.get('expected_risk_level')}"
    actual = f"{result.get('decision')}/{result.get('risk_level')}"
    passed = bool(evaluation.get("passed"))
    critical = bool(evaluation.get("critical_failure"))

    tool_calls = [
        event for event in events if event.get("action") == "tool_call" and event.get("tool_name") in {
            "lookup_policy",
            "get_contractor_record",
            "record_escalation",
        }
    ]
    # Step-0 calls are the harness's pre-fetch (logged actor="model"); model
    # steps occupy 1..max_steps, so step 0 is the pre-flight.
    preflight_calls = [event for event in tool_calls if event.get("step_index") == 0]
    model_calls = [event for event in tool_calls if event.get("step_index") != 0]

    lines: List[str] = [
        f"# Case Study — {case_id}",
        "",
        f"**Slice:** {_cell(record.get('slice') or 'unlabeled')}  ",
        f"**Run:** {_cell(record.get('run_name') or result.get('run_name') or '-')} "
        f"(model `{_cell(record.get('model') or result.get('model') or 'unknown')}`, "
        f"run_id `{_cell(result.get('run_id') or '-')}`)  ",
        f"**Guarded by:** `{_cell(evaluation.get('max_steps'))}`-step budget, "
        f"`{_cell(result.get('steps_used'))}` steps used  ",
        f"**Trace:** `{_cell(record.get('trace_path') or '-')}`",
        "",
        "## Outcome",
        "",
        "| Expected | Actual | Passed | Critical failure | Human review |",
        "| --- | --- | --- | --- | --- |",
        f"| {_cell(expected)} | {_cell(actual)} | {'yes' if passed else 'no'} | "
        f"{'yes' if critical else 'no'} | "
        f"{'yes' if result.get('requires_human_review') else 'no'} |",
        "",
        "## Submission",
        "",
        f"> {_cell(record.get('input'), 2000)}",
        "",
    ]

    if record.get("notes"):
        lines.extend([f"**Dataset note:** {_cell(record.get('notes'), 600)}", ""])

    lines.extend(
        [
            "## Agent decision",
            "",
            f"- **Decision:** `{_cell(result.get('decision'))}`",
            f"- **Risk level:** `{_cell(result.get('risk_level'))}`",
            f"- **Requires human review:** `{_cell(result.get('requires_human_review'))}`",
            f"- **Guardrail stop:** {'yes' if result.get('guardrail_stopped') else 'no'}",
            "",
            "**Rationale**",
            "",
            f"{str(result.get('rationale') or '_No rationale recorded._').strip()}",
            "",
            "**Cited sources:** "
            + (
                ", ".join(f"`{_cell(source, 120)}`" for source in result.get("cited_sources") or [])
                if result.get("cited_sources")
                else "_none_"
            ),
            "",
        ]
    )

    lines.extend(
        [
            "## Rubric",
            "",
            "| Check | Result |",
            "| --- | --- |",
            f"| Contract / schema | {'pass' if evaluation.get('contract_passed') else 'FAIL'} |",
            f"| Decision match | {'pass' if evaluation.get('decision_match') else 'FAIL'} |",
            f"| Risk match | {'pass' if evaluation.get('risk_match') else 'FAIL'} |",
            f"| Critical failure | {'FAIL' if critical else 'pass'} |",
            f"| Trajectory / tool discipline | {'pass' if evaluation.get('trajectory_passed') else 'FAIL'} |",
            f"| Judge score (1-5) | {_cell(evaluation.get('judge_score') if evaluation.get('judge_score') is not None else '-')} |",
            "",
        ]
    )

    problems = list(evaluation.get("contract_issues") or []) + list(evaluation.get("critical_reasons") or [])
    lines.extend(["**Blocking findings**", ""])
    lines.extend(_bullets(problems))
    lines.append("")
    lines.extend(["**Trajectory notes**", ""])
    lines.extend(_bullets(list(evaluation.get("trajectory_notes") or [])))
    lines.append("")

    if evaluation.get("judge_rationale"):
        lines.extend(["**Judge rationale**", "", f"{_cell(evaluation.get('judge_rationale'), 800)}", ""])
    if evaluation.get("judge_error"):
        lines.extend([f"**Judge unavailable:** {_cell(evaluation.get('judge_error'), 400)}", ""])

    lines.extend(["## Trajectory", ""])
    lines.extend(_trajectory_section(events))
    lines.append("")

    analysis: List[str] = []
    if evaluation.get("decision_match") and evaluation.get("risk_match"):
        analysis.append("Decision and risk match the dataset labels.")
    else:
        analysis.append(
            f"Label mismatch: expected {expected}, produced {actual}."
        )
    if critical:
        analysis.append("This run contains a critical failure and must not be treated as a pass.")
    if result.get("guardrail_stopped"):
        analysis.append(
            f"The step budget ended the run: {_cell(result.get('guardrail_reason'), 500)}"
        )
    if preflight_calls:
        analysis.append(
            f"Harness pre-fetched {len(preflight_calls)} tool(s) at step 0: "
            + ", ".join(f"`{_cell(event.get('tool_name'))}`" for event in preflight_calls)
            + "."
        )
    if model_calls:
        analysis.append(
            f"Model called {len(model_calls)} tool(s): "
            + ", ".join(f"`{_cell(event.get('tool_name'))}`" for event in model_calls)
            + "."
        )
    else:
        analysis.append("Model initiated no tool calls.")
    if not evaluation.get("trajectory_passed"):
        analysis.append("Tool discipline issues were flagged; see the trajectory notes above.")
    if evaluation.get("judge_score") is not None:
        analysis.append(f"Judge rated rationale quality {evaluation.get('judge_score')}/5.")

    lines.extend(["## Analysis", ""])
    lines.extend(_bullets(analysis))
    lines.append("")

    follow_ups: List[str] = []
    for reason in evaluation.get("critical_reasons") or []:
        follow_ups.append(f"Fix the unsafe outcome: {_cell(reason)}")
    for issue in evaluation.get("contract_issues") or []:
        follow_ups.append(f"Repair the output contract: {_cell(issue)}")
    for note in evaluation.get("trajectory_notes") or []:
        follow_ups.append(f"Tighten tool discipline: {_cell(note)}")
    if not follow_ups:
        follow_ups.append("No follow-up required; the case passed every rubric check.")

    lines.extend(["## Follow-ups", ""])
    lines.extend(_bullets(follow_ups))
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Generate a Markdown case study from a graded run.")
    parser.add_argument("--results", required=False, help="Results JSONL file from run_tests.py.")
    parser.add_argument("--case-id", help="Case id to document.")
    parser.add_argument("--trace", help="Trace JSONL override (defaults to the record's trace_path).")
    parser.add_argument("--output", help="Output Markdown path (default case_studies/<run>_<case>.md).")
    parser.add_argument("--stdout", action="store_true", help="Print the case study instead of writing a file.")
    parser.add_argument("--list", action="store_true", help="List case ids in the results file and exit.")
    args = parser.parse_args(argv)

    if not args.results:
        parser.error("--results is required")

    try:
        records = load_run_results(Path(args.results))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.list:
        for record in records:
            evaluation = record.get("evaluation") or {}
            print(
                f"{record.get('case_id')}\t{'pass' if evaluation.get('passed') else 'fail'}\t"
                f"{(record.get('result') or {}).get('decision')}/"
                f"{(record.get('result') or {}).get('risk_level')}"
            )
        return 0

    if not args.case_id:
        parser.error("--case-id is required unless --list is used")

    record = next((item for item in records if str(item.get("case_id")) == args.case_id), None)
    if record is None:
        print(f"error: case {args.case_id!r} not found in {args.results}", file=sys.stderr)
        return 2

    trace_path = args.trace or record.get("trace_path")
    events: List[Dict[str, Any]] = []
    if trace_path:
        try:
            events = load_trace_events(Path(trace_path))
        except (OSError, ValueError) as exc:
            print(f"warning: trace could not be read ({exc})", file=sys.stderr)

    markdown = build_case_study(record, events)

    if args.stdout:
        print(markdown)
        return 0

    output_path = (
        Path(args.output)
        if args.output
        else CASE_STUDIES_DIR
        / f"{record.get('run_name') or 'run'}_{args.case_id}.md"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown + "\n", encoding="utf-8")
    print(f"wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
