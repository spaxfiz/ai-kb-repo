from __future__ import annotations

from ai_kb.pipeline.redact import redact_text


def test_redact_text_replaces_openai_key() -> None:
    text, hits = redact_text(
        "token=sk-abcdefghijklmnopqrstuvwxyz123456",
        "demo",
    )

    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in text
    assert "<REDACTED:OPENAI_KEY:" in text
    assert hits[0].secret_value == "sk-abcdefghijklmnopqrstuvwxyz123456"


def test_redact_text_replaces_contextual_high_entropy_secret() -> None:
    text, hits = redact_text(
        "password=abcdefghijklmnopqrstuvwxyz1234567890",
        "demo",
    )

    assert "abcdefghijklmnopqrstuvwxyz1234567890" not in text
    assert hits[0].kind == "HIGH_ENTROPY_SECRET"
