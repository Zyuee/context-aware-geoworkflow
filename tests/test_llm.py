import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from geoworkflow.intent.llm import DeepSeekGenerator, LLMConfig, LLMError

class LLMTests(unittest.TestCase):
    def setUp(self):
        self.config = LLMConfig("deepseek", "https://api.deepseek.com", "configured-model", "secret-fixture")

    def test_local_config_and_secret_repr(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[llm]\nprovider="deepseek"\nbase_url="https://api.deepseek.com"\nmodel="configured-model"\napi_key="secret-fixture"\n', encoding="utf-8")
            config = LLMConfig.load(path)
            self.assertEqual(config.model, "configured-model")
            self.assertNotIn("secret-fixture", repr(config))

    def test_transport_passes_configured_model_schema_and_original(self):
        result = {"choices": [{"finish_reason": "stop", "message": {"content": '{"id":"result"}'}}],
                  "usage": {"total_tokens": 12}}
        with patch("geoworkflow.intent.llm.urlopen", return_value=BytesIO(json.dumps(result).encode())) as call:
            generator = DeepSeekGenerator(self.config)
            self.assertEqual(generator.generate(instructions="Return JSON", user_text="Task", schema={"type":"object"}), '{"id":"result"}')
            request = call.call_args.args[0]
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "configured-model")
            self.assertEqual(payload["messages"][1]["content"], "Task")
            self.assertIn('Required JSON Schema:', payload["messages"][0]["content"])
            self.assertEqual(generator.last_usage["total_tokens"], 12)

    def test_http_errors_do_not_expose_server_body_or_key(self):
        error = HTTPError("https://api.deepseek.com", 401, "secret-fixture", {}, BytesIO(b"secret-fixture"))
        with patch("geoworkflow.intent.llm.urlopen", side_effect=error):
            with self.assertRaises(LLMError) as caught:
                DeepSeekGenerator(self.config).generate(instructions="", user_text="", schema={})
        self.assertIn("401", str(caught.exception))
        self.assertNotIn("secret-fixture", str(caught.exception))

    def test_truncated_completion_is_rejected(self):
        result = {"choices":[{"finish_reason":"length","message":{"content":"{}"}}]}
        with patch("geoworkflow.intent.llm.urlopen", return_value=BytesIO(json.dumps(result).encode())):
            with self.assertRaises(LLMError):
                DeepSeekGenerator(self.config).generate(instructions="", user_text="", schema={})

if __name__ == "__main__":
    unittest.main()
