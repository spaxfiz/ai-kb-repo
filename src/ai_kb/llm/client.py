"""LiteLLM structured-call wrapper."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class LLMDisabledError(RuntimeError):
    """Raised when a stage needs LLM but LLM is disabled in config."""


class LLMCallError(RuntimeError):
    """Raised with a short, operator-safe message when an LLM call fails."""


PROVIDER_PREFIXES = {
    "ai21",
    "anthropic",
    "azure",
    "bedrock",
    "cohere",
    "deepseek",
    "gemini",
    "github",
    "huggingface",
    "mistral",
    "ollama",
    "openai",
    "openrouter",
    "perplexity",
    "together_ai",
    "vertex_ai",
}


def litellm_model_name(model: str, api_base: str | None = None) -> str:
    """Return a LiteLLM model name with a provider prefix when needed.

    Third-party OpenAI-compatible gateways often expose custom model names like
    ``deepseek-v4-pro``. LiteLLM cannot infer the provider from that bare name,
    so use the OpenAI adapter whenever a custom ``api_base`` is configured.
    """
    if "/" in model:
        prefix = model.split("/", 1)[0]
        if prefix in PROVIDER_PREFIXES:
            return model
    if api_base:
        return f"openai/{model}"
    return model


def normalize_api_base(api_base: str | None) -> str | None:
    """Normalize common OpenAI-compatible gateway roots to their API base URL."""
    if not api_base:
        return None
    base = api_base.rstrip("/")
    if base.endswith(("/v1", "/v1beta", "/v1beta/openai")):
        return base
    return f"{base}/v1"


def call_structured[T: BaseModel](
    model: str,
    prompt: str,
    schema: type[T],
    temperature: float,
    max_retries: int,
    thinking_effort: str = "max",
    api_key: str | None = None,
    api_base: str | None = None,
    timeout_seconds: int = 60,
    progress: Callable[[str], None] | None = None,
) -> T:
    import litellm

    normalized_api_base = normalize_api_base(api_base)
    extra: dict[str, str] = {}
    if api_key:
        extra["api_key"] = api_key
    if normalized_api_base:
        extra["api_base"] = normalized_api_base

    last_error: Exception | None = None
    for _attempt in range(max_retries):
        try:
            content = stream_completion_content(
                litellm,
                model=litellm_model_name(model, normalized_api_base),
                prompt=prompt,
                temperature=temperature,
                thinking_effort=thinking_effort,
                timeout_seconds=timeout_seconds,
                progress=progress,
                extra=extra,
            )
            return schema.model_validate_json(content)
        except Exception as exc:
            last_error = exc
    if last_error:
        raise LLMCallError(summarize_llm_error(last_error)) from last_error
    raise RuntimeError("LiteLLM returned no response")


def stream_completion_content(
    litellm_module: Any,
    *,
    model: str,
    prompt: str,
    temperature: float,
    timeout_seconds: int,
    progress: Callable[[str], None] | None,
    extra: dict[str, str],
    thinking_effort: str = "max",
) -> str:
    start = time.monotonic()
    chunks = 0
    content_chars = 0
    reasoning_chars = 0
    last_progress_content_chars = 0
    parts: list[str] = []
    stream = litellm_module.completion(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        reasoning_effort=thinking_effort,
        response_format={"type": "json_object"},
        timeout=timeout_seconds,
        stream=True,
        **extra,
    )
    for chunk in stream:
        chunks += 1
        delta = chunk.choices[0].delta
        piece = getattr(delta, "content", None) or ""
        reasoning = getattr(delta, "reasoning_content", None) or ""
        if piece:
            parts.append(piece)
            content_chars += len(piece)
        if reasoning:
            reasoning_chars += len(reasoning)
        should_report = chunks == 1 or chunks % 100 == 0
        if piece and content_chars - last_progress_content_chars >= 200:
            should_report = True
        if progress and should_report:
            elapsed = int(time.monotonic() - start)
            progress(
                f"stream chunks={chunks} content_chars={content_chars} "
                f"reasoning_chars={reasoning_chars} elapsed={elapsed}s"
            )
            last_progress_content_chars = content_chars
    content = "".join(parts).strip()
    if not content:
        raise LLMCallError(
            f"LLM stream ended without JSON content "
            f"(chunks={chunks}, reasoning_chars={reasoning_chars})"
        )
    return content


def stderr_progress(prefix: str, log_path: Path | None = None) -> Callable[[str], None]:
    def emit(message: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {prefix}: {message}"
        print(line, file=sys.stderr, flush=True)
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    return emit


def summarize_llm_error(exc: Exception, limit: int = 500) -> str:
    text = str(exc)
    if "<!doctype html" in text.lower() or "<html" in text.lower():
        return (
            "LLM endpoint returned HTML instead of JSON. Check [llm].api_base; "
            "OpenAI-compatible gateways usually need a /v1 suffix."
        )
    text = " ".join(text.split())
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text
