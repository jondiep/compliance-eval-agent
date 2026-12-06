"""Drift guard for the two committed generated case studies.

They are rendered by ``generate_case_study.py`` from the committed full_v5
results; this test re-renders them and fails if the Markdown has gone stale.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import generate_case_study  # noqa: E402

BASE_DIR = Path(__file__).resolve().parents[1]
RESULTS_PATH = BASE_DIR / "results" / "full_v5_20261205T173311_331571Z.jsonl"
TRACES_DIR = BASE_DIR / "traces"
CASE_STUDIES_DIR = BASE_DIR / "case_studies"
GENERATED = ("tc_04", "tc_06")


class GeneratedCaseStudyTest(unittest.TestCase):
    def test_committed_case_studies_match_the_generator(self) -> None:
        records = {
            record["case_id"]: record
            for record in generate_case_study.load_run_results(RESULTS_PATH)
        }
        for case_id in GENERATED:
            with self.subTest(case_id=case_id):
                record = records[case_id]
                # Results store an absolute trace_path from the recording
                # machine; resolve the file by name so the test is portable.
                events = generate_case_study.load_trace_events(
                    TRACES_DIR / Path(record["trace_path"]).name
                )
                rendered = generate_case_study.build_case_study(record, events) + "\n"
                committed_path = CASE_STUDIES_DIR / f"full_v5_{case_id}.md"
                self.assertEqual(
                    committed_path.read_text(encoding="utf-8"),
                    rendered,
                    f"{committed_path.name} is stale: regenerate it with "
                    f"generate_case_study.py --results {RESULTS_PATH.name} --case-id {case_id}",
                )
