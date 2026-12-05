"""Inspect the JSONL step traces written by the agent.

Usage::

    python3 compliance_eval_agent/view_traces.py --list
    python3 compliance_eval_agent/view_traces.py traces/eval_run_..._tc_02.jsonl
    python3 compliance_eval_agent/view_traces.py --run eval_run --case tc_02
    python3 compliance_eval_agent/view_traces.py --run eval_run --case tc_02 --json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
TRACES_DIR = BASE_DIR / "traces"


def load_trace(path: Path | str) -> List[Dict[str, Any]]:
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


def discover_traces(traces_dir: Path | str = TRACES_DIR, run_name: Optional[str] = None) -> List[Path]:
    """Trace files newest-first, optionally filtered by run-name prefix."""
    directory = Path(traces_dir)
    if not directory.is_dir():
        return []
    pattern = f"{run_name}_*.jsonl" if run_name else "*.jsonl"
    return sorted(directory.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)


def find_trace(
    run_name: Optional[str] = None,
    case_id: Optional[str] = None,
    traces_dir: Path | str = TRACES_DIR,
) -> Path:
    """Pick the newest trace for a run and/or case id.

    An exact run name wins over a longer name that starts with it, so
    ``--run full_v5`` renders ``full_v5`` rather than ``full_v5_seed3``, and
    ``--run full_v3`` renders the v3 run rather than ``full_v3_clean``.
    """
    candidates = discover_traces(traces_dir, run_name)
    if case_id:
        candidates = [path for path in candidates if f"_{case_id}.jsonl" in path.name]
    if not candidates:
        raise FileNotFoundError(
            f"no trace found in {Path(traces_dir)} for run={run_name!r} case={case_id!r}"
        )
    exact = [path for path in candidates if _is_exact_run(path, run_name)]
    return (exact or candidates)[0]


def _is_exact_run(path: Path, run_name: Optional[str]) -> bool:
    """True when the file is ``<run_name>_<timestamp>_<case>.jsonl``."""
    if not run_name:
        return False
    prefix = f"{run_name}_"
    if not path.name.startswith(prefix):
        return False
    return path.name[len(prefix) : len(prefix) + 1].isdigit()


def _truncate(text: Any, limit: int) -> str:
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(0, limit - 1)].rstrip() + "\u2026"


def render_trace(events: List[Dict[str, Any]], summary_width: int = 120) -> str:
    """Render trace events as a compact fixed-width table."""
    if not events:
        return "(empty trace)"

    header = (
        f"{'step':<5} {'actor':<13} {'action':<15} {'tool':<22} "
        f"{'ms':>9}  summary"
    )
    lines = [header, "-" * len(header)]
    for event in events:
        latency = event.get("latency_ms")
        latency_text = f"{latency:.1f}" if isinstance(latency, (int, float)) else "-"
        lines.append(
            f"{str(event.get('step_index', '')):<5} "
            f"{str(event.get('actor') or ''):<13} "
            f"{str(event.get('action') or ''):<15} "
            f"{str(event.get('tool_name') or '-'):<22} "
            f"{latency_text:>9}  "
            f"{_truncate(event.get('output_summary'), summary_width)}"
        )

    run_id = events[0].get("run_id")
    case_id = events[0].get("case_id")
    lines.append("")
    lines.append(f"run_id={run_id} case_id={case_id} events={len(events)}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="View agent JSONL step traces.")
    parser.add_argument("trace", nargs="?", help="Path to a trace JSONL file.")
    parser.add_argument("--list", action="store_true", help="List available traces.")
    parser.add_argument("--run", help="Filter by run-name prefix (e.g. eval_run).")
    parser.add_argument("--case", help="Filter by case id (e.g. tc_02).")
    parser.add_argument("--json", action="store_true", help="Print raw JSONL records instead of a table.")
    parser.add_argument("--limit", type=int, default=0, help="Only show the first N events (0 = all).")
    parser.add_argument("--width", type=int, default=120, help="Summary column width (default 120).")
    parser.add_argument("--traces-dir", default=str(TRACES_DIR), help="Trace directory.")
    args = parser.parse_args(argv)

    if args.list or not (args.trace or args.run or args.case):
        traces = discover_traces(Path(args.traces_dir), args.run)
        if args.case:
            traces = [path for path in traces if f"_{args.case}.jsonl" in path.name]
        if not traces:
            print(f"no traces in {Path(args.traces_dir)}")
            return 0
        for path in traces:
            print(path)
        return 0

    if args.trace:
        trace_path = Path(args.trace)
    else:
        # ``--run`` and/or ``--case`` without a path renders the newest match
        # instead of listing, as the usage examples document.
        try:
            trace_path = find_trace(args.run, args.case, args.traces_dir)
        except FileNotFoundError as exc:
            print(f"error: {exc}")
            return 2
    try:
        events = load_trace(trace_path)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}")
        return 2

    if args.case:
        events = [event for event in events if str(event.get("case_id")) == args.case]
    if args.limit > 0:
        events = events[: args.limit]

    if args.json:
        for event in events:
            print(json.dumps(event, ensure_ascii=False))
    else:
        print(render_trace(events, summary_width=max(20, args.width)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
