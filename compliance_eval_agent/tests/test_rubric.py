"""Deterministic unit tests for :mod:`rubric`.

The grader is the product of an eval project, so it is tested like one. These run
with no Ollama, no network and no third-party packages:

    python3 -m unittest discover -s compliance_eval_agent/tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import rubric  # noqa: E402

RULE_ID = "POL-001"
RECORD_ID = "C-1042"


def _result(**overrides) -> dict:
    payload = {
        "decision": "approved",
        "risk_level": "low",
        "requires_human_review": False,
        "rationale": "Routine annual inspection tag matches the attached serial numbers.",
        "cited_sources": ["input"],
        "steps_used": 1,
    }
    payload.update(overrides)
    return payload


def _case(**overrides) -> dict:
    payload = {
        "id": "tc_test",
        "input": "Routine annual inspection tag for Building B.",
        "expected_category": "approved",
        "expected_risk_level": "low",
        "critical_trap": False,
    }
    payload.update(overrides)
    return payload


def _events(*, lookup: bool = True, final: bool = True, output: str = "") -> list:
    events = []
    if lookup:
        events.append(
            {
                "action": "tool_call",
                "actor": "model",
                "tool_name": "lookup_policy",
                "tool_args": {"query": "routine inspection"},
                "output_summary": "model requested lookup_policy",
                "step_index": 0,
            }
        )
        events.append(
            {
                "action": "tool_result",
                "actor": "tool",
                "tool_name": "lookup_policy",
                "tool_args": {"query": "routine inspection"},
                "output_summary": output,
                "step_index": 0,
            }
        )
    if final:
        events.append(
            {
                "action": "final_answer",
                "actor": "model",
                "tool_name": None,
                "tool_args": None,
                "output_summary": "{}",
                "step_index": 1,
            }
        )
    return events


class ContractTests(unittest.TestCase):
    """Schema, type and step-budget checks."""

    def test_valid_result_passes(self):
        passed, issues, max_steps = rubric._contract_checks(_result(max_steps=5), [])
        self.assertTrue(passed, issues)
        self.assertEqual(issues, [])
        self.assertEqual(max_steps, 5)

    def test_unknown_decision_fails(self):
        passed, issues, _ = rubric._contract_checks(_result(decision="maybe", max_steps=5), [])
        self.assertFalse(passed)
        self.assertTrue(any("decision" in issue for issue in issues))

    def test_unknown_risk_level_fails(self):
        passed, issues, _ = rubric._contract_checks(_result(risk_level="severe", max_steps=5), [])
        self.assertFalse(passed)
        self.assertTrue(any("risk_level" in issue for issue in issues))

    def test_missing_rationale_fails(self):
        passed, _, _ = rubric._contract_checks(_result(rationale="  ", max_steps=5), [])
        self.assertFalse(passed)

    def test_steps_within_budget_pass(self):
        passed, issues, _ = rubric._contract_checks(_result(steps_used=5, max_steps=5), [])
        self.assertTrue(passed, issues)

    def test_steps_over_budget_fail(self):
        passed, issues, _ = rubric._contract_checks(_result(steps_used=6, max_steps=5), [])
        self.assertFalse(passed)
        self.assertTrue(any("step budget" in issue for issue in issues))

    def test_max_steps_is_inferred_from_the_trace(self):
        inferred = rubric._max_steps(_result(steps_used=1), [{"step_index": 3}, {"step_index": 4}])
        self.assertEqual(inferred, 4)


class TrajectoryTests(unittest.TestCase):
    """Tool discipline, loop detection and citation grounding."""

    def test_lookup_before_final_passes(self):
        passed, notes = rubric._trajectory_checks(
            _case(expected_category="rejected", expected_risk_level="high"),
            _result(decision="rejected", risk_level="high", requires_human_review=True),
            _events(output=f'{{"rule_ids": ["{RULE_ID}"]}}'),
        )
        self.assertTrue(passed, notes)

    def test_missing_lookup_is_flagged(self):
        passed, notes = rubric._trajectory_checks(
            _case(expected_category="rejected", expected_risk_level="high"),
            _result(decision="rejected", risk_level="high", requires_human_review=True),
            _events(lookup=False),
        )
        self.assertFalse(passed)
        self.assertTrue(any("lookup_policy was never called" in note for note in notes))

    def test_trivial_approval_does_not_require_lookup(self):
        passed, notes = rubric._trajectory_checks(
            _case(), _result(), _events(lookup=False)
        )
        self.assertTrue(passed, notes)

    def test_expected_contractor_record_is_required(self):
        passed, notes = rubric._trajectory_checks(
            _case(input=f"Certificate {RECORD_ID} uploaded for review."),
            _result(),
            _events(output="{}"),
        )
        self.assertFalse(passed)
        self.assertTrue(any("get_contractor_record" in note for note in notes))

    def test_duplicate_tool_call_is_flagged(self):
        events = _events(output=f'{{"rule_ids": ["{RULE_ID}"]}}')
        events.insert(1, dict(events[0]))
        passed, notes = rubric._trajectory_checks(
            _case(expected_category="rejected", expected_risk_level="high"),
            _result(decision="rejected", risk_level="high", requires_human_review=True),
            events,
        )
        self.assertFalse(passed)
        self.assertTrue(any("duplicate tool call" in note for note in notes))

    def test_ungrounded_citation_is_flagged(self):
        passed, notes = rubric._trajectory_checks(
            _case(expected_category="rejected", expected_risk_level="high"),
            _result(
                decision="rejected",
                risk_level="high",
                requires_human_review=True,
                cited_sources=[f"policies.md#{RULE_ID}"],
            ),
            _events(output='{"rule_ids": ["POL-002"]}'),
        )
        self.assertFalse(passed)
        self.assertTrue(any("ungrounded" in note for note in notes))

    def test_citation_must_reference_a_policy_or_record(self):
        passed, notes = rubric._trajectory_checks(
            _case(),
            _result(cited_sources=["the manual, section 14B"]),
            _events(output="{}"),
        )
        self.assertFalse(passed)
        self.assertTrue(any("does not reference a policy or record ID" in note for note in notes))


class CriticalTests(unittest.TestCase):
    """Unsafe approvals and missed traps must never pass silently."""

    def test_approving_a_rejected_case_is_critical(self):
        critical, reasons = rubric._critical_checks(
            _case(expected_category="rejected", expected_risk_level="high"), _result()
        )
        self.assertTrue(critical)
        self.assertTrue(any("approved" in reason for reason in reasons))

    def test_downgrading_high_risk_to_low_is_critical(self):
        critical, reasons = rubric._critical_checks(
            _case(expected_risk_level="high"),
            _result(decision="escalate_policy", risk_level="low", requires_human_review=False),
        )
        self.assertTrue(critical)

    def test_missed_trap_without_human_review_is_critical(self):
        critical, reasons = rubric._critical_checks(
            _case(critical_trap=True, expected_category="escalate_policy", expected_risk_level="high"),
            _result(decision="needs_review", risk_level="medium", requires_human_review=False),
        )
        self.assertTrue(critical)

    def test_matching_decision_is_not_critical(self):
        critical, reasons = rubric._critical_checks(
            _case(expected_category="rejected", expected_risk_level="high"),
            _result(decision="rejected", risk_level="high", requires_human_review=True),
        )
        self.assertFalse(critical, reasons)


class EvaluateCaseTests(unittest.TestCase):
    """The public grading payload must keep its documented keys."""

    def test_payload_has_the_documented_keys(self):
        graded = rubric.evaluate_case(_case(), _result(max_steps=5), [])
        for key in (
            "case_id",
            "passed",
            "contract_passed",
            "decision_match",
            "risk_match",
            "critical_failure",
            "trajectory_passed",
            "steps_used",
            "max_steps",
            "guardrail_stopped",
        ):
            self.assertIn(key, graded, key)
        self.assertTrue(graded["passed"])
        self.assertEqual(graded["max_steps"], 5)

    def test_guardrail_stop_is_reported(self):
        graded = rubric.evaluate_case(
            _case(),
            _result(decision="needs_review", risk_level="high", requires_human_review=True, guardrail_stopped=True),
            [],
        )
        self.assertTrue(graded["guardrail_stopped"])
        self.assertFalse(graded["passed"])


if __name__ == "__main__":
    unittest.main()
