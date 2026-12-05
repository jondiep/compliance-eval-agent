"""Compare two graded runs produced by :mod:`run_tests`.

Usage::

    python3 compliance_eval_agent/compare_runs.py results/baseline_....jsonl results/candidate_....jsonl
    python3 compliance_eval_agent/compare_runs.py results/a.jsonl results/b.jsonl --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent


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


def _metrics(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate the metrics used to compare two runs."""
    evaluations = [record.get("evaluation") or {} for record in records]
    cases = len(records)
    scores = [
        evaluation["judge_score"]
        for evaluation in evaluations
        if isinstance(evaluation.get("judge_score"), int)
    ]

    def rate(predicate) -> float:
        return round(sum(1 for evaluation in evaluations if predicate(evaluation)) / cases, 3) if cases else 0.0

    return {
        "cases": cases,
        "passed": sum(1 for evaluation in evaluations if evaluation.get("passed")),
        "pass_rate": rate(lambda evaluation: evaluation.get("passed")),
        "decision_accuracy": rate(lambda evaluation: evaluation.get("decision_match")),
        "risk_accuracy": rate(lambda evaluation: evaluation.get("risk_match")),
        "critical_failures": sum(1 for evaluation in evaluations if evaluation.get("critical_failure")),
        "contract_failures": sum(1 for evaluation in evaluations if not evaluation.get("contract_passed")),
        "trajectory_failures": sum(
            1 for evaluation in evaluations if not evaluation.get("trajectory_passed")
        ),
        "guardrail_stops": sum(
            1 for record in records if (record.get("result") or {}).get("guardrail_stopped")
        ),
        "mean_judge_score": round(sum(scores) / len(scores), 3) if scores else None,
    }


def _case_view(record: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not record:
        return None
    evaluation = record.get("evaluation") or {}
    result = record.get("result") or {}
    return {
        "decision": result.get("decision"),
        "risk_level": result.get("risk_level"),
        "requires_human_review": result.get("requires_human_review"),
        "passed": bool(evaluation.get("passed")),
        "decision_match": bool(evaluation.get("decision_match")),
        "risk_match": bool(evaluation.get("risk_match")),
        "critical_failure": bool(evaluation.get("critical_failure")),
        "trajectory_passed": bool(evaluation.get("trajectory_passed")),
        "judge_score": evaluation.get("judge_score"),
        "steps_used": result.get("steps_used"),
        "guardrail_stopped": bool(result.get("guardrail_stopped")),
    }


def compare_runs(baseline_path: Path | str, candidate_path: Path | str) -> Dict[str, Any]:
    """Compare two runs case by case and in aggregate.

    Returns a dict with both paths, per-case ``rows`` (``case_id``, ``baseline``,
    ``candidate``, ``change`` = ``same`` / ``fixed`` / ``broke`` / ``changed``),
    aggregate ``baseline`` / ``candidate`` metrics, and ``regressions`` /
    ``improvements`` case-id lists.
    """
    baseline_records = load_run_results(baseline_path)
    candidate_records = load_run_results(candidate_path)

    baseline_by_case = {str(record.get("case_id")): record for record in baseline_records}
    candidate_by_case = {str(record.get("case_id")): record for record in candidate_records}
    ordered_ids = list(baseline_by_case) + [case_id for case_id in candidate_by_case if case_id not in baseline_by_case]

    rows: List[Dict[str, Any]] = []
    regressions: List[str] = []
    improvements: List[str] = []
    for case_id in ordered_ids:
        before = _case_view(baseline_by_case.get(case_id))
        after = _case_view(candidate_by_case.get(case_id))
        if before and after:
            if before["passed"] and not after["passed"]:
                change = "broke"
                regressions.append(case_id)
            elif not before["passed"] and after["passed"]:
                change = "fixed"
                improvements.append(case_id)
            elif (
                before["decision"] != after["decision"]
                or before["risk_level"] != after["risk_level"]
                or before["judge_score"] != after["judge_score"]
            ):
                change = "changed"
            else:
                change = "same"
        else:
            change = "changed"
        rows.append({"case_id": case_id, "baseline": before, "candidate": after, "change": change})

    return {
        "baseline_path": str(baseline_path),
        "candidate_path": str(candidate_path),
        "baseline": _metrics(baseline_records),
        "candidate": _metrics(candidate_records),
        "rows": rows,
        "regressions": regressions,
        "improvements": improvements,
    }


def _fmt(value: Any, width: int = 15) -> str:
    text = "-" if value is None else str(value)
    return text[:width].ljust(width)


def render_comparison(comparison: Dict[str, Any]) -> str:
    """Render a comparison payload as a plain-text table plus summary."""
    lines = [
        f"baseline:  {comparison['baseline_path']}  ({comparison['baseline']['cases']} cases)",
        f"candidate: {comparison['candidate_path']}  ({comparison['candidate']['cases']} cases)",
        "",
        f"{'case':<8} {'base dec/risk':<20} {'cand dec/risk':<20} {'pass':<12} {'judge':<10} change",
        "-" * 90,
    ]
    for row in comparison["rows"]:
        before = row["baseline"] or {}
        after = row["candidate"] or {}
        base_label = f"{before.get('decision')}/{before.get('risk_level')}" if before else "missing"
        cand_label = f"{after.get('decision')}/{after.get('risk_level')}" if after else "missing"
        pass_label = f"{before.get('passed')}->{after.get('passed')}" if before and after else "-"
        judge_label = f"{before.get('judge_score')}->{after.get('judge_score')}"
        lines.append(
            f"{row['case_id']:<8} {_fmt(base_label, 20)} {_fmt(cand_label, 20)} "
            f"{_fmt(pass_label, 12)} {_fmt(judge_label, 10)} {row['change']}"
        )

    base_metrics = comparison["baseline"]
    cand_metrics = comparison["candidate"]
    lines.extend(
        [
            "",
            "aggregate:",
            f"  passed          {base_metrics['passed']} -> {cand_metrics['passed']} "
            f"(rate {base_metrics['pass_rate']:.3f} -> {cand_metrics['pass_rate']:.3f})",
            f"  decision acc    {base_metrics['decision_accuracy']:.3f} -> {cand_metrics['decision_accuracy']:.3f}",
            f"  risk acc        {base_metrics['risk_accuracy']:.3f} -> {cand_metrics['risk_accuracy']:.3f}",
            f"  critical        {base_metrics['critical_failures']} -> {cand_metrics['critical_failures']}",
            f"  contract        {base_metrics['contract_failures']} -> {cand_metrics['contract_failures']}",
            f"  trajectory      {base_metrics['trajectory_failures']} -> {cand_metrics['trajectory_failures']}",
            f"  guardrail stops {base_metrics['guardrail_stops']} -> {cand_metrics['guardrail_stops']}",
            f"  judge mean      {base_metrics['mean_judge_score']} -> {cand_metrics['mean_judge_score']}",
            f"  improvements    {', '.join(comparison['improvements']) or 'none'}",
            f"  regressions     {', '.join(comparison['regressions']) or 'none'}",
        ]
    )
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Compare two graded compliance runs.")
    parser.add_argument("baseline", help="Baseline results JSONL (from run_tests.py).")
    parser.add_argument("candidate", help="Candidate results JSONL (from run_tests.py).")
    parser.add_argument("--json", action="store_true", help="Print the comparison as JSON.")
    args = parser.parse_args(argv)

    try:
        comparison = compare_runs(Path(args.baseline), Path(args.candidate))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(comparison, indent=2, ensure_ascii=False))
    else:
        print(render_comparison(comparison))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
