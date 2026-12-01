"""Language-model access for the agents: JSON in, validated JSON out.

- ``OpenAICompatibleClient``: Groq (or any OpenAI-compatible API), through M5.
- ``GeminiClient``: the Gemini API (free tier), called **through M5** like every
  other outbound request. M5 holds ``GEMINI_API_KEY`` and applies its allow-list,
  rate limit, cache and sanitiser. The model must return JSON matching a
  Pydantic schema. Invalid output is retried once, then the call fails
  (``LLMError``) and the agent falls back to its rules.
- ``ReplayLLM``: serves recorded responses by prompt hash. Behaviour tests run
  the real agent logic without a model, for free (Guide Section 7).
- ``RecordingLLM``: wraps a real client and records its responses for replay.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import AnyHttpUrl, BaseModel, ValidationError

from schemas.api import FetchMethod, FetchPurpose, FetchRequest
from services.tools.client import ToolClient

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(Exception):
    """The model is unavailable or kept returning invalid output."""


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    value: T
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    cached: bool = False


class LLMClient(Protocol):
    @property
    def model(self) -> str: ...

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        """Raw JSON text, tokens in, tokens out, served from cache."""
        ...


def prompt_key(system: str, prompt: str, schema: type[BaseModel]) -> str:
    return hashlib.sha256(f"{schema.__name__}\x1f{system}\x1f{prompt}".encode()).hexdigest()[:24]


async def ask[T: BaseModel](
    llm: LLMClient, system: str, prompt: str, schema: type[T], retries: int = 1
) -> LLMResult[T]:
    """Ask for JSON matching ``schema``; retry once on invalid output."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        text, tokens_in, tokens_out, cached = await llm.generate(
            system,
            prompt
            if attempt == 0
            else prompt + "\n\nYour previous answer was not valid JSON for the schema. "
            "Reply with JSON only.",
            schema,
        )
        try:
            return LLMResult(
                schema.model_validate_json(text), llm.model, tokens_in, tokens_out, cached
            )
        except ValidationError as exc:
            last = exc
            logger.warning("model returned invalid JSON", extra={"attempt": attempt})
    raise LLMError(f"invalid model output: {last}")


def _gemini_schema(schema: type[BaseModel]) -> dict[str, object]:
    """Gemini accepts an OpenAPI subset: inline $defs, drop unsupported keys."""
    raw = schema.model_json_schema()
    defs = raw.pop("$defs", {})

    def clean(node: object) -> object:
        if isinstance(node, dict):
            if "$ref" in node:
                return clean(defs[str(node["$ref"]).split("/")[-1]])
            out = {}
            for key, value in node.items():
                if key in ("title", "default", "additionalProperties", "examples"):
                    continue
                if key == "anyOf":  # Optional[...] -> the non-null branch, nullable
                    branches = [b for b in value if b.get("type") != "null"]
                    merged = dict(clean(branches[0]))  # type: ignore[call-overload]
                    merged["nullable"] = True
                    return merged
                out[key] = clean(value)
            return out
        if isinstance(node, list):
            return [clean(v) for v in node]
        return node

    cleaned = clean(raw)
    assert isinstance(cleaned, dict)
    return cleaned


class GeminiClient:
    def __init__(
        self, tools: ToolClient, model: str = DEFAULT_GEMINI_MODEL, temperature: float = 0.4
    ) -> None:
        self._tools = tools
        self._model = model
        self._temperature = temperature

    @property
    def model(self) -> str:
        return self._model

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self._temperature,
                "responseMimeType": "application/json",
                "responseSchema": _gemini_schema(schema),
            },
        }
        response = await self._tools.fetch(
            FetchRequest(
                url=AnyHttpUrl(GEMINI_URL.format(model=self._model)),
                purpose=FetchPurpose.MODEL,
                method=FetchMethod.POST,
                json_body=body,
            )
        )
        if not response.ok:
            raise LLMError(f"gemini: {response.blocked_reason or response.error}")
        try:
            data = json.loads(response.text)
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            usage = data.get("usageMetadata", {})
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("gemini: unexpected response shape") from exc
        return (
            str(text),
            int(usage.get("promptTokenCount", 0)),
            int(usage.get("candidatesTokenCount", 0)),
            response.from_cache,
        )


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"


class OpenAICompatibleClient:
    """Any OpenAI-compatible chat API (Groq by default), through M5.

    JSON mode returns a JSON object; the schema is given in the prompt and the
    answer is still validated by ``ask``. M5 holds the key (``GROQ_API_KEY``).
    """

    def __init__(
        self,
        tools: ToolClient,
        model: str = DEFAULT_GROQ_MODEL,
        url: str = GROQ_URL,
        temperature: float = 0.4,
    ) -> None:
        self._tools = tools
        self._model = model
        self._url = url
        self._temperature = temperature

    @property
    def model(self) -> str:
        return self._model

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        shape = json.dumps(_gemini_schema(schema))
        body = {
            "model": self._model,
            "temperature": self._temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": f"{prompt}\n\nReply with one JSON object matching this "
                    f"JSON schema:\n{shape}",
                },
            ],
        }
        response = await self._tools.fetch(
            FetchRequest(
                url=AnyHttpUrl(self._url),
                purpose=FetchPurpose.MODEL,
                method=FetchMethod.POST,
                json_body=body,
            )
        )
        if not response.ok:
            raise LLMError(f"{self._model}: {response.blocked_reason or response.error}")
        try:
            data = json.loads(response.text)
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self._model}: unexpected response shape") from exc
        return (
            str(text),
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
            response.from_cache,
        )


class ReplayLLM:
    """Recorded responses, keyed by ``prompt_key``. Unknown prompts raise LLMError."""

    def __init__(self, recordings: dict[str, str], model: str = "replay") -> None:
        self._recordings = recordings
        self._model = model
        self.misses: list[str] = []

    @classmethod
    def from_file(cls, path: str | Path) -> ReplayLLM:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    @property
    def model(self) -> str:
        return self._model

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        key = prompt_key(system, prompt, schema)
        if key not in self._recordings:
            self.misses.append(key)
            raise LLMError(f"no recorded response for {key}")
        return self._recordings[key], 0, 0, True


class RecordingLLM:
    def __init__(self, inner: LLMClient) -> None:
        self._inner = inner
        self.recordings: dict[str, str] = {}

    @property
    def model(self) -> str:
        return self._inner.model

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        result = await self._inner.generate(system, prompt, schema)
        self.recordings[prompt_key(system, prompt, schema)] = result[0]
        return result

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.recordings, indent=2) + "\n", encoding="utf-8")
