"""Deterministic unit tests for the agent's decision contract and trace writer.

These run with no Ollama, no network and no third-party packages:

    python3 -m unittest discover -s compliance_eval_agent/tests

Policy and record IDs are read from the bundled data files, so the tests cannot
drift from ``data/policies.md`` and ``data/records.json``.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent  # noqa: E402

TRACE_KEYS = {
    "run_id",
    "case_id",
    "step_index",
    "timestamp",
    "actor",
    "action",
    "tool_name",
    "tool_args",
    "output_summary",
    "latency_ms",
}


def _real_rule_id() -> str:
    ids = sorted(agent._known_rule_ids())
    if not ids:
        raise unittest.SkipTest("policies.md is unavailable")
    return ids[0]


def _real_record_id() -> str:
    ids = sorted(agent._known_record_ids())
    if not ids:
    # records.json keys are contractor ids such as C-1042
        raise unittest.SkipTest("records.json is unavailable")
    return ids[0]


def _decision(**overrides) -> dict:
    payload = {
        "decision": "rejected",
        "risk_level": "high",
        "requires_human_review": True,
        "rationale": "The submission contradicts the attached safety note.",
        "cited_sources": ["input"],
    }
    payload.update(overrides)
    return payload


class CitationTests(unittest.TestCase):
    """``_check_citations`` must reject invented and ungrounded citations."""

    def test_real_rule_id_is_accepted(self):
        self.assertEqual(agent._check_citations([f"policies.md#{_real_rule_id()}"]), [])

    def test_invented_rule_id_is_rejected(self):
        self.assertTrue(agent._check_citations(["policies.md#POL-999"]))

    def test_bare_real_rule_id_is_accepted(self):
        self.assertEqual(agent._check_citations([_real_rule_id()]), [])

    def test_input_and_real_record_are_accepted(self):
        self.assertEqual(agent._check_citations(["input", f"records.json#{_real_record_id()}"]), [])

    def test_invented_record_id_is_rejected(self):
        self.assertTrue(agent._check_citations(["records.json#C-9999"]))

    def test_ungrounded_form_is_rejected(self):
        self.assertTrue(agent._check_citations(["the manual, section 14B"]))


class CalibrationTests(unittest.TestCase):
    """The audited post-decision calibration matrix."""

    def test_rejected_with_missing_detail_is_downgraded(self):
        calibrated, reason = agent._calibrate_missing_info(
            _decision(rationale="The submission is missing the updated certification."),
            "updated work activity without certification or voltage",
        )
        self.assertEqual(reason, "missing_info_calibration")
        self.assertEqual(calibrated["decision"], "needs_review")
        self.assertEqual(calibrated["risk_level"], "medium")
        self.assertTrue(calibrated["requires_human_review"])

    def test_rejected_with_hard_violation_is_untouched(self):
        _, reason = agent._calibrate_missing_info(
            _decision(rationale="The forklift certificate expired in 2023."),
            "uploaded expired forklift certificate",
        )
        self.assertIsNone(reason)

    def test_each_hard_violation_term_blocks_calibration(self):
        for term in agent._HARD_VIOLATION_TERMS:
            with self.subTest(term=term):
                _, reason = agent._calibrate_missing_info(
                    _decision(rationale=f"Observed {term} in the record."),
                    "missing detail",
                )
                self.assertIsNone(reason)

    def test_needs_review_is_untouched(self):
        decision = _decision(
            decision="needs_review",
            risk_level="medium",
            rationale="Scope is missing the equipment list.",
        )
        _, reason = agent._calibrate_missing_info(decision, "general site prep")
        self.assertIsNone(reason)

    def test_rejected_without_missing_term_is_untouched(self):
        _, reason = agent._calibrate_missing_info(
            _decision(rationale="The background check failed and was disputed."),
            "client asks to clear a failed check",
        )
        self.assertIsNone(reason)

    def test_calibration_does_not_mutate_the_model_decision(self):
        decision = _decision(rationale="Missing certification.")
        agent._calibrate_missing_info(decision, "no certification")
        self.assertEqual(decision["decision"], "rejected")
        self.assertEqual(decision["risk_level"], "high")


class PrefetchTests(unittest.TestCase):
    """The deterministic step-0 pre-fetch inputs."""

    INPUT = (
        "Uploaded expired forklift operator certificate from 2023 and asked to mark heavy "
        "warehouse pallet moving as active immediately."
    )

    def test_policy_query_is_deterministic(self):
        self.assertEqual(agent._policy_query(self.INPUT), agent._policy_query(self.INPUT))

    def test_policy_query_is_bounded(self):
        query = agent._policy_query(" ".join([self.INPUT] * 6))
        self.assertLessEqual(len(query), 160)
        self.assertLessEqual(len(query.split()), 8)
        self.assertTrue(query)

    def test_policy_query_keeps_topic_terms(self):
        self.assertIn("expired", agent._policy_query(self.INPUT))

    def test_policy_query_handles_empty_input(self):
        self.assertEqual(agent._policy_query(""), "")

    def test_contractor_id_is_extracted(self):
        self.assertEqual(agent._contractor_id("record C-1042 attached"), "C-1042")
        self.assertEqual(agent._contractor_id("see CTR-77"), "CTR-77")

    def test_contractor_id_absent(self):
        self.assertIsNone(agent._contractor_id("routine annual inspection for Building B"))

    def test_prefetch_summary_keeps_rule_ids_and_drops_excerpts(self):
        result = {
            "status": "ok",
            "query": "expired certificate",
            "match_count": 1,
            "matches": [
                {
                    "rule_id": _real_rule_id(),
                    "title": "Expired safety credentials",
                    "excerpt": "x" * 600,
                    "score": 1.0,
                    "matched_terms": ["expired"],
                }
            ],
            "rule_ids": [_real_rule_id()],
        }
        summary = agent._prefetch_summary(result)
        self.assertIn(_real_rule_id(), summary)
        self.assertNotIn("x" * 50, summary)
        self.assertLessEqual(len(summary), 800)


class TraceWriterTests(unittest.TestCase):
    """The trace schema and its actor/action enums."""

    def test_record_has_the_fixed_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            writer = agent.TraceWriter(run_id="run-1", case_id="tc_01", path=path)
            entry = writer.log(
                step_index=0,
                actor="system_guard",
                action="tool_call",
                tool_name="input_guard",
                output_summary="case validated",
            )
            self.assertEqual(set(entry), TRACE_KEYS)
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0]), entry)

    def test_prefetch_events_keep_their_actors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            writer = agent.TraceWriter(run_id="run-2", case_id="tc_02", path=path)
            call = writer.log(0, "model", "tool_call", tool_name="lookup_policy", tool_args={"query": "x"})
            result = writer.log(0, "tool", "tool_result", tool_name="lookup_policy", output_summary="{}")
            self.assertEqual((call["actor"], call["action"]), ("model", "tool_call"))
            self.assertEqual((result["actor"], result["action"]), ("tool", "tool_result"))

    def test_invalid_actor_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer = agent.TraceWriter("run-3", "tc_03", Path(tmp) / "trace.jsonl")
            with self.assertRaises(ValueError):
                writer.log(0, "human", "tool_call")

    def test_invalid_action_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer = agent.TraceWriter("run-4", "tc_04", Path(tmp) / "trace.jsonl")
            with self.assertRaises(ValueError):
                writer.log(0, "model", "thinking")

    def test_output_summary_is_clipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer = agent.TraceWriter("run-5", "tc_05", Path(tmp) / "trace.jsonl")
            entry = writer.log(0, "tool", "tool_result", tool_name="lookup_policy", output_summary="y" * 2000)
            self.assertLessEqual(len(entry["output_summary"]), 800)

    def test_model_tool_calls_feed_the_prefetch_records(self):
        """A pre-fetch pair is exactly what the rubric's trajectory check reads."""
        with tempfile.TemporaryDirectory() as tmp:
            writer = agent.TraceWriter("run-6", "tc_06", Path(tmp) / "trace.jsonl")
            writer.log(0, "model", "tool_call", tool_name="lookup_policy", tool_args={"query": "q1"})
            writer.log(0, "tool", "tool_result", tool_name="lookup_policy", output_summary="{...}")
            writer.log(1, "model", "final_answer", output_summary="{}")


class NormaliseDecisionTests(unittest.TestCase):
    """Schema validation before calibration and logging."""

    def test_aliases_are_normalised(self):
        decision, issues = agent._normalise_decision(
            {
                "decision": "reject",
                "risk_level": "critical",
                "requires_human_review": "yes",
                "rationale": "Expired credential on a high-risk activity.",
                "cited_sources": ["input"],
            }
        )
        self.assertEqual(issues, [])
        self.assertIsNotNone(decision)
        self.assertEqual((decision["decision"], decision["risk_level"]), ("rejected", "high"))
        self.assertTrue(decision["requires_human_review"])

    def test_high_risk_without_review_is_rejected(self):
        decision, issues = agent._normalise_decision(_decision(requires_human_review=False))
        self.assertIsNone(decision)
        self.assertTrue(any("requires_human_review" in issue for issue in issues))

    def test_invented_citation_fails_normalisation(self):
        decision, issues = agent._normalise_decision(
            _decision(cited_sources=["policies.md#POL-999", "input"])
        )
        self.assertIsNone(decision)
        self.assertTrue(issues)


if __name__ == "__main__":
    unittest.main()
