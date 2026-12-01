"""DeepSeek JSON-mode transport; credentials remain local and out of logs."""
import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

class LLMError(RuntimeError):
    pass

@dataclass(frozen=True)
class LLMConfig:
    provider: str
    base_url: str
    model: str
    api_key: str = field(repr=False)
    timeout: float = 60

    @classmethod
    def load(cls, path: str | Path = "config/llm.local.toml"):
        data = tomllib.loads(Path(path).read_text(encoding="utf-8-sig")).get("llm", {})
        for key in ("provider", "base_url", "model", "api_key"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                raise ValueError(f"LLM configuration requires {key}")
        if data["provider"] != "deepseek":
            raise ValueError("Only the deepseek provider is currently supported")
        parsed = urlparse(data["base_url"])
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("LLM base_url must be an HTTPS URL without credentials, query or fragment")
        return cls(**{key: data[key] for key in ("provider", "base_url", "model", "api_key")})

class DeepSeekGenerator:
    def __init__(self, config: LLMConfig):
        self.config = config
        self.last_usage = None

    def generate(self, *, instructions: str, user_text: str, schema: dict) -> str:
        self.last_usage = None
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": instructions + "\nRequired JSON Schema:\n" + json.dumps(schema)},
                {"role": "user", "content": user_text}],
            "response_format": {"type": "json_object"},
            "max_tokens": 4096,
            "stream": False,
        }
        request = Request(self.config.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.config.api_key,
                     "Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=self.config.timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            # Do not expose server bodies, request headers or secrets in exceptions.
            raise LLMError(f"LLM request failed (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError):
            raise LLMError("LLM connection failed or timed out") from None
        except (ValueError, UnicodeError):
            raise LLMError("LLM returned an invalid JSON response") from None
        try:
            choice = result["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise LLMError("LLM response did not finish normally; output was not accepted")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise LLMError("LLM returned empty content")
            self.last_usage = result.get("usage")
            return content
        except (KeyError, IndexError, TypeError):
            raise LLMError("LLM response is missing expected completion fields") from None
