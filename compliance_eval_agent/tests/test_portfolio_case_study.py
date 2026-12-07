"""Drift guard for the figures README.md, the portfolio study and the demo repeat.

All three restate figures from ``results/*_summary.json`` and the committed
traces; the judge scores, model-call count, gate cost and demo transcript exist
only in those files. This test recomputes them for each document so the numbers
cannot drift apart.

Runtimes are the runner's own timer while summaries store wall-clock
timestamps; they agree to the 0.1 s both are rounded to, except
``full_v3_clean``, whose summary window includes the machine sleep described
in both footnotes. That single 2,139.8 s figure is quoted, not recorded, so
the demo and the study are checked against each other rather than against a file.

The last check is the documents' own size claim: README quotes the number of
deterministic tests four times, so those counts are compared with what
``unittest`` discovery actually finds.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import generate_case_study  # noqa: E402

BASE_DIR = Path(__file__).resolve().parents[1]
README_PATH = BASE_DIR.parent / "README.md"
STUDY_PATH = BASE_DIR / "case_studies" / "GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md"
DEMO_TXT = BASE_DIR / "case_studies" / "demo.txt"
DEMO_SH = BASE_DIR / "case_studies" / "demo.sh"
LINKEDIN_PATH = BASE_DIR / "case_studies" / "LINKEDIN_POST_GUARDRAIL_TRIAGE.md"
# The only committed run whose traces log the gate firing; it has no summary.
V3_ATTEMPT = "full_v3_20261205T164126_364109Z"
RESULTS_DIR = BASE_DIR / "results"
TRACES_DIR = BASE_DIR / "traces"

# The study's benchmark table carries Critical/Contract columns and the pass
# rate in parentheses; the README's carries neither.
BENCHMARK_DOCUMENTS: Tuple[Tuple[Path, bool], ...] = ((STUDY_PATH, True), (README_PATH, False))
REPEATABILITY_DOCUMENTS = (STUDY_PATH, README_PATH)

# full_v3_clean's started_at/finished_at window is 52m25s because the machine
# slept mid-run; both documents quote the runner's 2,139.8 s timer, which no
# committed file records.
RUNTIME_EXEMPT = {"full_v3_clean"}

# README's four phrasings of the suite's size: "52 CI unit tests", "# 52 tests,
# no model needed", "52 deterministic `unittest` cases" and "# 52 tests, ~0.01 s".
TEST_COUNT_CLAIM = re.compile(r"(\d+)\s+(?:CI\s+unit\s+)?tests?\b|(\d+)\s+deterministic\s+`unittest`\s+cases")


def _plain(cell: str) -> str:
    """Strip the emphasis the documents use inside table cells."""
    return cell.replace("**", "").replace("`", "").strip()


def _load_summaries() -> Dict[str, Dict[str, Any]]:
    summaries: Dict[str, Dict[str, Any]] = {}
    for path in sorted(RESULTS_DIR.glob("*_summary.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        summaries[data["run_name"]] = data
    return summaries


def _results_path(summary: Dict[str, Any]) -> Path:
    """Committed summaries record absolute paths from the machine that ran them."""
    return RESULTS_DIR / Path(summary["results_path"]).name


def _discovered_test_count() -> int:
    """What ``python3 -m unittest discover -s compliance_eval_agent/tests`` finds."""
    suite = unittest.TestLoader().discover(str(BASE_DIR / "tests"), pattern="test*.py")
    return suite.countTestCases()


def _wall_seconds(summary: Dict[str, Any]) -> float:
    started = datetime.fromisoformat(summary["started_at"].replace("Z", "+00:00"))
    finished = datetime.fromisoformat(summary["finished_at"].replace("Z", "+00:00"))
    return (finished - started).total_seconds()


def _table(lines: List[str], header_prefix: str) -> Tuple[List[str], List[List[str]]]:
    start = next(index for index, line in enumerate(lines) if line.startswith(header_prefix))
    header = [cell.strip() for cell in lines[start].strip("|").split("|")]
    rows: List[List[str]] = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return header, rows


def _gate_blocks(run_stem: str) -> Dict[str, int]:
    """``required_tool_guard`` events per case in a run's committed traces."""
    blocks: Dict[str, int] = {}
    for path in sorted(TRACES_DIR.glob(f"{run_stem}_tc_*.jsonl")):
        count = sum(
            1
            for event in generate_case_study.load_trace_events(path)
            if event.get("tool_name") == "required_tool_guard"
        )
        if count:
            blocks[f"tc_{path.stem.rsplit('_', 1)[-1]}"] = count
    return blocks


def _trace_figures(summary: Dict[str, Any]) -> Tuple[int, int, float]:
    """Model calls, gate fires and gate latency, counted the way demo.sh counts them."""
    run_stem = _results_path(summary).stem
    calls = fires = 0
    guard_ms = 0.0
    for trace_path in sorted(TRACES_DIR.glob(f"{run_stem}_tc_*.jsonl")):
        for event in generate_case_study.load_trace_events(trace_path):
            fired = event.get("tool_name") == "required_tool_guard"
            fires += fired
            calls += fired or (event.get("actor") == "model" and event.get("latency_ms") is not None)
            if event.get("action") == "guardrail_stop" or fired:
                guard_ms += event.get("latency_ms") or 0
    return calls, fires, guard_ms


class PortfolioTablesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.study_text = STUDY_PATH.read_text(encoding="utf-8")
        cls.readme_text = README_PATH.read_text(encoding="utf-8")
        cls.summaries = _load_summaries()

    def test_benchmark_tables_match_committed_summaries(self) -> None:
        for path, verbose in BENCHMARK_DOCUMENTS:
            header, rows = _table(path.read_text(encoding="utf-8").splitlines(), "| Run | Change | Passed |")
            self.assertEqual(len(rows), 6, path.name)
            for row in rows:
                cells = dict(zip(header, row))
                run = _plain(cells["Run"])
                summary = self.summaries[run]
                with self.subTest(document=path.name, run=run):
                    passed = f"{summary['passed']}/{summary['cases']}"
                    if verbose:
                        passed += f" ({summary['pass_rate']:.3f})"
                    self.assertEqual(_plain(cells["Passed"]), passed)
                    self.assertEqual(_plain(cells["Decision"]), f"{summary['decision_accuracy']:.3f}")
                    self.assertEqual(_plain(cells["Risk"]), f"{summary['risk_accuracy']:.3f}")
                    if verbose:
                        self.assertEqual(_plain(cells["Critical"]), str(summary["critical_failures"]))
                        self.assertEqual(_plain(cells["Contract"]), str(summary["contract_failures"]))
                    # The study's column is "Trajectory", the README's "Trajectory failures".
                    trajectory = cells.get("Trajectory failures") or cells["Trajectory"]
                    self.assertEqual(_plain(trajectory), str(summary["trajectory_failures"]))
                    self.assertEqual(_plain(cells["Guardrail stops"]), str(summary["guardrail_stops"]))
                    if run not in RUNTIME_EXEMPT:
                        quoted = float(_plain(cells["Runtime"]).split()[0].replace(",", ""))
                        self.assertLessEqual(abs(quoted - _wall_seconds(summary)), 0.1, run)

    def test_repeatability_tables_match_committed_summaries(self) -> None:
        for path in REPEATABILITY_DOCUMENTS:
            header, rows = _table(path.read_text(encoding="utf-8").splitlines(), "| Run | Passed | Decision | Risk |")
            self.assertEqual(len(rows), 5, path.name)
            for row in rows:
                cells = dict(zip(header, row))
                run = _plain(cells["Run"])
                summary = self.summaries[run]
                with self.subTest(document=path.name, run=run):
                    self.assertEqual(_plain(cells["Passed"]), f"{summary['passed']}/{summary['cases']}")
                    self.assertEqual(_plain(cells["Decision"]), f"{summary['decision_accuracy']:.3f}")
                    self.assertEqual(_plain(cells["Risk"]), f"{summary['risk_accuracy']:.3f}")
                    self.assertEqual(_plain(cells["Traj. fail"]), str(summary["trajectory_failures"]))
                    self.assertEqual(_plain(cells["Stops"]), str(summary["guardrail_stops"]))
                    judge = summary["mean_judge_score"]
                    self.assertEqual(_plain(cells["Judge mean"]), "not run" if judge is None else f"{judge}")

    def test_judge_gate_and_demo_figures_match_committed_data(self) -> None:
        judged = self.summaries["full_v5_judged"]
        scores = "`" + json.dumps(judged["judge_scores"]) + "`"
        self.assertTrue(scores in self.study_text, f"judge score list drifted: expected {scores}")
        mean = f"mean {judged['mean_judge_score']}"
        self.assertTrue(mean in self.study_text, f"judge mean drifted: expected {mean}")

        clean = self.summaries["full_v3_clean"]
        calls, fires, guard_ms = _trace_figures(clean)
        model_calls_row = f"| Model-side calls | 0 (no answer) | {calls} |"
        self.assertTrue(model_calls_row in self.study_text, f"model-call count drifted: expected {calls}")
        gate_cost = f"cost {guard_ms / 1000:.1f} s of the"
        self.assertTrue(gate_cost in self.study_text, f"gate cost drifted: expected {gate_cost!r}")

        demo_text = DEMO_TXT.read_text(encoding="utf-8")
        demo_script = DEMO_SH.read_text(encoding="utf-8")
        for run in ("full_v5", "full_v3_clean"):
            summary = self.summaries[run]
            run_calls, run_fires, _ = _trace_figures(summary)
            line = (
                f"{run}: passed {summary['passed']}/{summary['cases']}, "
                f"risk {summary['risk_accuracy']:.3f}, model calls {run_calls}, "
                f"gate fired {run_fires}/{summary['cases']} cases"
            )
            self.assertTrue(line in demo_text, f"demo.txt drifted: expected {line!r}")

        # The demo's runtime is quoted from the study (no file records it), so the
        # two documents must agree with each other and with the summary's window.
        header, rows = _table(self.study_text.splitlines(), "| Run | Change | Passed |")
        row = next(row for row in rows if _plain(dict(zip(header, row))["Run"]) == "full_v3_clean")
        runtime = _plain(dict(zip(header, row))["Runtime"]).rstrip("*").strip()
        banner = f"4/4  the gate, measured: v5 -> full_v3_clean ({clean['passed']}/{clean['cases']}, {runtime})"
        self.assertTrue(banner in demo_text, f"demo.txt banner drifted: expected {banner!r}")
        self.assertTrue(banner in demo_script, f"demo.sh banner drifted: expected {banner!r}")

        window_seconds = _wall_seconds(clean)
        window = f"{int(window_seconds // 60)}m{int(window_seconds % 60)}s"
        measured = f"full_v3_clean measured {runtime}; the summary window is {window} because the machine slept"
        self.assertTrue(measured in demo_text, f"demo.txt runtime line drifted: expected {measured!r}")
        self.assertTrue(measured in demo_script, f"demo.sh runtime line drifted: expected {measured!r}")

        # The recorded demo's single model call: README quotes it in ms, the
        # transcript logs it in ms and rounds it to seconds.
        demo_run = self.summaries["demo"]
        self.assertEqual(demo_run["cases"], 1)
        demo_row = next(
            json.loads(line)
            for line in _results_path(demo_run).read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        model_ms = [
            event["latency_ms"]
            for event in generate_case_study.load_trace_events(
                TRACES_DIR / Path(demo_row["trace_path"]).name
            )
            if event.get("actor") == "model" and event.get("latency_ms") is not None
        ]
        self.assertEqual(len(model_ms), 1, "the demo should log exactly one model call")
        latency = model_ms[0]
        claimed_ms = f"{latency:,.0f} ms"
        self.assertTrue(claimed_ms in self.readme_text, f"README latency drifted: expected {claimed_ms}")
        logged_ms = f"{latency:.1f}"
        logged_s = f"{latency / 1000:.1f}s"
        self.assertTrue(logged_ms in demo_text, f"demo.txt latency drifted: expected {logged_ms}")
        self.assertTrue(logged_s in demo_text, f"demo.txt latency drifted: expected {logged_s}")

        # The study and the LinkedIn post quote the only committed run that logs
        # the gate firing; count its graded records and gate events from the files.
        graded = [
            line
            for line in (RESULTS_DIR / f"{V3_ATTEMPT}.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        cases = [
            line
            for line in (BASE_DIR / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        graded_claim = f"graded {len(graded)} of the {len(cases)} cases"
        self.assertTrue(graded_claim in self.study_text, f"study v3-attempt count drifted: expected {graded_claim!r}")
        blocks = _gate_blocks(V3_ATTEMPT)
        block_claim = f"{sum(blocks.values())} required_tool_guard events ({', '.join(sorted(blocks))})"
        post_text = LINKEDIN_PATH.read_text(encoding="utf-8")
        self.assertTrue(block_claim in post_text, f"LinkedIn post gate count drifted: expected {block_claim!r}")
        tc07 = generate_case_study.load_trace_events(TRACES_DIR / f"{V3_ATTEMPT}_tc_07.jsonl")
        self.assertEqual([e["step_index"] for e in tc07 if e.get("tool_name") == "required_tool_guard"], [1])
        self.assertEqual((tc07[-1]["action"], tc07[-1]["step_index"]), ("final_answer", 4))

        # README quotes the suite's size four times; compare it with discovery so
        # adding or dropping a test fails here instead of silently drifting. This
        # lives inside an existing test on purpose: a test of its own would change
        # the number it is checking.
        discovered = _discovered_test_count()
        counts = [int(number or other) for number, other in TEST_COUNT_CLAIM.findall(self.readme_text)]
        self.assertEqual(len(counts), 4, f"README should quote the test count four times, found {counts}")
        self.assertEqual(
            set(counts), {discovered}, f"README test counts drifted: suite discovers {discovered}, README says {counts}"
        )
