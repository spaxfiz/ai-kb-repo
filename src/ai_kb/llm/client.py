"""LiteLLM structured-call wrapper."""

from __future__ import annotations

from pydantic import BaseModel, ValidationError


class LLMDisabledError(RuntimeError):
    """Raised when a stage needs LLM but LLM is disabled in config."""


def call_structured[T: BaseModel](
    model: str,
    prompt: str,
    schema: type[T],
    temperature: float,
    max_retries: int,
) -> T:
    import litellm

    last_error: Exception | None = None
    for _attempt in range(max_retries):
        response = litellm.completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        try:
            return schema.model_validate_json(content)
        except ValidationError as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("LiteLLM returned no response")
