"""Run dataset cases through the agent, grade each with :mod:`rubric`, save results.

Each run writes two files under ``results/``:

* ``<run_name>_<timestamp>.jsonl`` -- one record per case with the case, the raw
  ``run_case`` result, the rubric evaluation and the trace path;
* ``<run_name>_<timestamp>_summary.json`` -- aggregate metrics and per-slice
  breakdown used by comparison and case-study tooling.

Usage::

    python3 compliance_eval_agent/run_tests.py --smoke-only
    python3 compliance_eval_agent/run_tests.py --case-id tc_02 --use-judge
    python3 compliance_eval_agent/run_tests.py --run-name baseline --max-steps 6
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # script mode vs. package mode
    from . import agent as agent_mod, rubric
except ImportError:  # pragma: no cover - executed as a plain script
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import agent as agent_mod  # type: ignore[no-redef]
    import rubric  # type: ignore[no-redef]

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
TRACES_DIR = BASE_DIR / "traces"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def load_trace_events(path: Path | str) -> List[Dict[str, Any]]:
    """Parse one JSONL trace file, raising a line-numbered error on bad JSON."""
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


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 3) if values else None


def _summarise(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate metrics over graded case records."""
    evaluations = [record.get("evaluation") or {} for record in records]
    cases = len(records)
    passed = sum(1 for evaluation in evaluations if evaluation.get("passed"))
    scores = [evaluation["judge_score"] for evaluation in evaluations if isinstance(evaluation.get("judge_score"), int)]

    slices: Dict[str, Dict[str, Any]] = {}
    for record in records:
        evaluation = record.get("evaluation") or {}
        slice_name = str(record.get("slice") or "unlabeled")
        bucket = slices.setdefault(slice_name, {"cases": 0, "passed": 0, "critical_failures": 0})
        bucket["cases"] += 1
        bucket["passed"] += int(bool(evaluation.get("passed")))
        bucket["critical_failures"] += int(bool(evaluation.get("critical_failure")))

    return {
        "cases": cases,
        "passed": passed,
        "pass_rate": round(passed / cases, 3) if cases else 0.0,
        "decision_accuracy": round(
            sum(1 for evaluation in evaluations if evaluation.get("decision_match")) / cases, 3
        )
        if cases
        else 0.0,
        "risk_accuracy": round(
            sum(1 for evaluation in evaluations if evaluation.get("risk_match")) / cases, 3
        )
        if cases
        else 0.0,
        "critical_failures": sum(1 for evaluation in evaluations if evaluation.get("critical_failure")),
        "contract_failures": sum(1 for evaluation in evaluations if not evaluation.get("contract_passed")),
        "trajectory_failures": sum(
            1 for evaluation in evaluations if not evaluation.get("trajectory_passed")
        ),
        "guardrail_stops": sum(
            1 for record in records if (record.get("result") or {}).get("guardrail_stopped")
        ),
        "mean_judge_score": _mean(scores),
        "judge_scores": scores,
        "slices": dict(sorted(slices.items())),
    }


def run_suite(
    cases: List[Dict[str, Any]],
    run_name: str = "eval_run",
    model: str = agent_mod.DEFAULT_MODEL,
    max_steps: int = agent_mod.DEFAULT_MAX_STEPS,
    use_judge: bool = False,
    results_dir: Path | str = RESULTS_DIR,
    ollama_url: str = "http://localhost:11434",
) -> Dict[str, Any]:
    """Run every case, grade it, persist results and return the run payload.

    Returns a dict with ``results_path``, ``summary_path``, ``summary`` and the
    per-case ``records``.
    """
    cases = [dict(case) for case in cases]
    if not cases:
        raise ValueError("no cases supplied to run_suite")

    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    results_path = results_dir / f"{run_name}_{stamp}.jsonl"
    summary_path = results_dir / f"{run_name}_{stamp}_summary.json"

    started_at = _utc_now()
    records: List[Dict[str, Any]] = []
    errors = 0

    with results_path.open("w", encoding="utf-8") as handle:
        for case in cases:
            case_id = str(case.get("id") or "unknown_case")
            trace_path = TRACES_DIR / f"{run_name}_{stamp}_{case_id}.jsonl"
            try:
                result = agent_mod.run_case(
                    case,
                    run_name=run_name,
                    model=model,
                    max_steps=max_steps,
                    trace_path=trace_path,
                )
            except ValueError as exc:
                errors += 1
                print(f"[{case_id}] skipped: {exc}")
                continue

            try:
                events = load_trace_events(result["trace_path"])
            except (OSError, ValueError) as exc:
                events = []
                print(f"[{case_id}] warning: trace could not be read ({exc})")

            # The agent contract does not return its budget, so hand the real
            # max_steps to the rubric explicitly instead of letting it infer one
            # from the last step index.
            evaluation = rubric.evaluate_case(
                case,
                {**result, "max_steps": max_steps},
                events,
                use_judge=use_judge,
                model=model,
                ollama_url=ollama_url,
            )
            record = {
                "case_id": case_id,
                "run_id": result.get("run_id"),
                "run_name": run_name,
                "model": model,
                "slice": case.get("slice"),
                "critical_trap": bool(case.get("critical_trap")),
                "input": case.get("input"),
                "notes": case.get("notes"),
                "expected_category": case.get("expected_category"),
                "expected_risk_level": case.get("expected_risk_level"),
                "result": result,
                "evaluation": evaluation,
                "trace_path": result.get("trace_path"),
            }
            records.append(record)
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()

            judge = f" judge={evaluation['judge_score']}" if use_judge else ""
            print(
                f"[{case_id}] pass={'yes' if evaluation['passed'] else 'NO '} "
                f"dec={evaluation['actual_decision']}/{evaluation['actual_risk_level']} "
                f"exp={evaluation['expected_category']}/{evaluation['expected_risk_level']} "
                f"crit={'yes' if evaluation['critical_failure'] else 'no '} "
                f"traj={'yes' if evaluation['trajectory_passed'] else 'no '} "
                f"steps={evaluation['steps_used']}{judge}"
            )

    summary: Dict[str, Any] = {
        "run_name": run_name,
        "model": model,
        "max_steps": max_steps,
        "use_judge": bool(use_judge),
        "started_at": started_at,
        "finished_at": _utc_now(),
        "errors": errors,
        "results_path": str(results_path),
    }
    summary.update(_summarise(records))
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "results_path": str(results_path),
        "summary_path": str(summary_path),
        "summary": summary,
        "records": records,
    }


def main(argv: Optional[List[str]] = None) -> int:
    """CLI: run the dataset (or a slice) and print a per-case and run summary."""
    parser = argparse.ArgumentParser(description="Run and grade compliance triage cases.")
    parser.add_argument("--case-id", action="append", default=None, help="Run only this case id (repeatable).")
    parser.add_argument("--smoke-only", action="store_true", help="Run only cases marked smoke: true.")
    parser.add_argument("--run-name", default="eval_run", help="Run label (default eval_run).")
    parser.add_argument("--model", default=agent_mod.DEFAULT_MODEL, help="Ollama model.")
    parser.add_argument("--max-steps", type=int, default=agent_mod.DEFAULT_MAX_STEPS, help="Step budget.")
    parser.add_argument("--use-judge", action="store_true", help="Add the local Ollama 1-5 judge score.")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Ollama base URL for the judge.")
    parser.add_argument("--dataset", default=str(agent_mod.DATASET_PATH), help="JSONL dataset path.")
    parser.add_argument("--results-dir", default=str(RESULTS_DIR), help="Directory for result files.")
    args = parser.parse_args(argv)

    try:
        cases = agent_mod.load_cases(Path(args.dataset))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}")
        return 2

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

    started = time.perf_counter()
    payload = run_suite(
        selected,
        run_name=args.run_name,
        model=args.model,
        max_steps=args.max_steps,
        use_judge=args.use_judge,
        results_dir=Path(args.results_dir),
        ollama_url=args.ollama_url,
    )
    elapsed = time.perf_counter() - started

    summary = payload["summary"]
    print(
        "\nsummary: "
        f"passed {summary['passed']}/{summary['cases']} "
        f"(decision acc {summary['decision_accuracy']:.2f}, risk acc {summary['risk_accuracy']:.2f}); "
        f"critical {summary['critical_failures']}, contract {summary['contract_failures']}, "
        f"trajectory {summary['trajectory_failures']}, guardrails {summary['guardrail_stops']}; "
        f"judge mean {summary['mean_judge_score']}; {elapsed:.1f}s"
    )
    print(f"results: {payload['results_path']}")
    print(f"summary: {payload['summary_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
