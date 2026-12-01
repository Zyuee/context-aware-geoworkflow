import json
import tempfile
import unittest
from pathlib import Path
from pydantic import ValidationError
from geoworkflow.contracts.problem import DataRequirement
from geoworkflow.contracts.files import load_requirement, save_requirement
from geoworkflow.intent import IntentService
from geoworkflow.intent.knowledge import KnowledgeContext, KnowledgeRecord
from geoworkflow.intent.service import prompt_bundle

ROOT = Path(__file__).resolve().parents[1]

class FixtureGenerator:
    def __init__(self, data):
        self.data = data
        self.request = None
    def generate(self, **kwargs):
        self.request = kwargs
        return json.dumps(self.data)

class IntentTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/intent/problem.json").read_text(encoding="utf-8"))

    def test_extract_and_preserve_unknowns(self):
        result = IntentService(FixtureGenerator(self.data)).understand(self.data["source"]["original_text"])
        self.assertTrue(result.ready_for_reasoning)
        self.assertIsNone(result.geographic_environment)
        self.assertIsNone(result.temporal_extent.start)
        self.assertEqual(result.available_resources.dataset_ids, [])

    def test_modified_original_rejected(self):
        with self.assertRaises(ValueError):
            IntentService(FixtureGenerator(self.data)).understand("A different request")

    def test_blank_input_rejected(self):
        with self.assertRaises(ValueError):
            IntentService(FixtureGenerator(self.data)).understand(" ")

    def test_unclear_target_requires_blocker(self):
        self.data["semantics"]["description"] = None
        with self.assertRaises(ValidationError):
            DataRequirement.model_validate(self.data)
        self.data["additional_information"]["unresolved"].append(
            {"description": "Clarify the desired result.", "blocking": True})
        self.assertFalse(DataRequirement.model_validate(self.data).ready_for_reasoning)

    def test_blocker_prevents_readiness(self):
        self.data["additional_information"]["unresolved"][0]["blocking"] = True
        self.assertFalse(DataRequirement.model_validate(self.data).ready_for_reasoning)

    def test_model_input_provenance(self):
        self.data["source"] = {"kind": "model_input"}
        with self.assertRaises(ValidationError):
            DataRequirement.model_validate(self.data)
        self.data["source"].update(parent_requirement_id="parent",
            model={"id": "model_001", "input_role": "slope"})
        self.assertTrue(DataRequirement.model_validate(self.data).ready_for_reasoning)
        self.data["source"]["parent_requirement_id"] = "slope"
        with self.assertRaises(ValidationError):
            DataRequirement.model_validate(self.data)

    def test_constraints_preferences_and_free_text_survive_roundtrip(self):
        self.data["requirements"] = "Use degrees.\nPreserve the requested representation."
        self.data["additional_information"].update(
            constraints=["Use the specified algorithm family."],
            preferences=["Prioritize computational speed."])
        original = DataRequirement.model_validate(self.data)
        with tempfile.TemporaryDirectory() as directory:
            for suffix in (".yaml", ".json"):
                path = Path(directory) / ("requirement" + suffix)
                save_requirement(original, path)
                self.assertEqual(load_requirement(path), original)

    def test_template_is_valid_but_not_ready(self):
        result = load_requirement(ROOT / "config/structures/data_requirement.yaml")
        self.assertFalse(result.ready_for_reasoning)

    def test_yaml_duplicate_keys_and_object_tags_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.yaml"
            path.write_text("id: first\nid: second\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_requirement(path)
            path.write_text("!!python/object:builtins.object {}", encoding="utf-8")
            import yaml
            with self.assertRaises(yaml.YAMLError):
                load_requirement(path)

    def test_task_specific_knowledge_reaches_generator(self):
        class Provider:
            def get_context(provider, *, user_text):
                provider.seen = user_text
                return KnowledgeContext(environment_guidance=[
                    KnowledgeRecord(reference="guide:soil", content="Investigate relevant soil variability.")])
        provider = Provider()
        generator = FixtureGenerator(self.data)
        IntentService(generator, provider).understand(self.data["source"]["original_text"])
        self.assertEqual(provider.seen, self.data["source"]["original_text"])
        self.assertIn("guide:soil", generator.request["instructions"])
        self.assertIn("Investigate relevant soil variability.", generator.request["instructions"])

    def test_empty_knowledge_and_current_schema(self):
        request = json.loads(prompt_bundle("Prepare slope data."))
        self.assertIn('"study_area_evidence": []', request["instructions"])
        self.assertIn("semantics", request["schema"]["properties"])
        self.assertNotIn("targets", request["schema"]["properties"])

    def test_old_payload_and_unknown_fields_rejected(self):
        with self.assertRaises(ValidationError):
            DataRequirement.model_validate({"schema_version": "0.1", "targets": []})
        self.data["invocation_id"] = "unused"
        with self.assertRaises(ValidationError):
            DataRequirement.model_validate(self.data)

if __name__ == "__main__":
    unittest.main()
