from __future__ import annotations

from ai_kb.llm.client import litellm_model_name, normalize_api_base, stream_completion_content


def test_custom_api_base_uses_openai_provider_for_bare_model() -> None:
    assert (
        litellm_model_name("deepseek-v4-pro", "https://gateway.example.com")
        == "openai/deepseek-v4-pro"
    )


def test_existing_provider_prefix_is_preserved() -> None:
    assert litellm_model_name("openai/gpt-4o-mini", "https://gateway.example.com") == "openai/gpt-4o-mini"
    assert litellm_model_name("deepseek/deepseek-chat", None) == "deepseek/deepseek-chat"


def test_api_base_root_is_normalized_to_v1() -> None:
    assert normalize_api_base("https://www.packyapi.com") == "https://www.packyapi.com/v1"
    assert normalize_api_base("https://www.packyapi.com/") == "https://www.packyapi.com/v1"
    assert normalize_api_base("https://www.packyapi.com/v1") == "https://www.packyapi.com/v1"
    assert normalize_api_base(None) is None


def test_stream_completion_passes_max_reasoning_effort_by_default() -> None:
    calls: list[dict[str, object]] = []

    class FakeDelta:
        content = '{"value": "ok"}'
        reasoning_content = ""

    class FakeChunk:
        choices = [type("Choice", (), {"delta": FakeDelta()})()]

    class FakeLiteLLM:
        @staticmethod
        def completion(**kwargs: object):
            calls.append(kwargs)
            return iter([FakeChunk()])

    content = stream_completion_content(
        FakeLiteLLM,
        model="openai/test-model",
        prompt="return JSON",
        temperature=0.2,
        timeout_seconds=10,
        progress=None,
        extra={},
    )

    assert content == '{"value": "ok"}'
    assert calls[0]["reasoning_effort"] == "max"
