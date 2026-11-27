import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from geoworkflow.contracts.problem import StructuredProblem
from geoworkflow.intent import IntentService


class FixtureGenerator:
    def __init__(self, payload):
        self.payload = payload

    def generate(self, **kwargs):
        return json.dumps(self.payload, ensure_ascii=False)


class IntentTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "examples/intent/problem.json"
        self.data = json.loads(path.read_text(encoding="utf-8"))

    def test_provider_response_becomes_problem_without_invented_resolution(self):
        problem = IntentService(FixtureGenerator(self.data)).understand(self.data["source_text"])
        self.assertEqual(problem.targets[0].id, "slope")
        self.assertEqual(len(problem.targets[0].requirements), 1)
        self.assertIsNone(problem.context.time_scope)

    def test_missing_target_cannot_be_ready(self):
        self.data["targets"] = []
        with self.assertRaises(ValidationError):
            StructuredProblem.model_validate(self.data)

    def test_blocking_question_cannot_be_ready(self):
        self.data["clarifications"] = [{"question": "哪种指标？", "reason": "目标有歧义", "blocking": True}]
        with self.assertRaises(ValidationError):
            StructuredProblem.model_validate(self.data)

    def test_unsupported_user_evidence_is_rejected(self):
        self.data["targets"][0]["requirements"][0]["evidence"] = "分辨率10米"
        with self.assertRaises(ValidationError):
            StructuredProblem.model_validate(self.data)

    def test_modified_source_is_rejected(self):
        with self.assertRaises(ValueError):
            IntentService(FixtureGenerator(self.data)).understand("另一个任务")

    def test_ambiguous_request_can_return_clarification(self):
        data = {"source_text": "帮我分析一下", "status": "needs_clarification",
                "clarifications": [{"question": "希望得到什么结果？", "reason": "未明确目标", "blocking": True}]}
        self.assertEqual(StructuredProblem.model_validate(data).targets, [])


if __name__ == "__main__":
    unittest.main()
