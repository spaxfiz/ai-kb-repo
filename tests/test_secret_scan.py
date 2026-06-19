from __future__ import annotations

from pathlib import Path

from ai_kb.security.secrets import scan_text


def test_secret_scan_finds_openai_key() -> None:
    findings = scan_text("token=sk-abcdefghijklmnopqrstuvwxyz123456", Path("demo.md"))

    assert len(findings) == 1
    assert findings[0].kind == "OPENAI_KEY"


def test_secret_scan_ignores_redacted_placeholder() -> None:
    findings = scan_text("<REDACTED:OPENAI_KEY:#12345678>", Path("demo.md"))

    assert findings == []
