from __future__ import annotations

from pathlib import Path

from ai_kb.adapters.base import load_records
from ai_kb.models import RawConversation, Source
from ai_kb.pipeline.clean import clean_conversation

FIXTURES = Path(__file__).parent / "fixtures"


def test_clean_conversation_removes_thinking_blocks() -> None:
    raw = RawConversation(
        id="demo",
        source=Source.claude_code,
        host="windows",
        raw_messages=[
            {"role": "user", "content": "hello"},
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "text": "private reasoning"},
                    {"type": "text", "text": "visible answer"},
                ],
            },
        ],
        source_path="demo.jsonl",
    )

    clean = clean_conversation(raw)

    assert clean.message_count == 2
    assert "private reasoning" not in clean.model_dump_json()
    assert clean.messages[1].text == "visible answer"


def test_clean_real_claude_envelope_strips_thinking_and_keeps_body() -> None:
    """Real Claude Code/Cowork rows wrap the turn under a ``message`` key.
    The cleaner must unwrap it, drop thinking, and never dump the raw record."""
    records = load_records(FIXTURES / "claude_code_real.jsonl")
    raw = RawConversation(
        id="real-session-001",
        source=Source.claude_code,
        host="macos",
        raw_messages=records,
        source_path="claude_code_real.jsonl",
    )

    clean = clean_conversation(raw)
    dumped = clean.model_dump_json()

    # Thinking blocks must not survive anywhere in the cleaned output.
    assert "SECRET_REASONING_DO_NOT_ARCHIVE" not in dumped
    assert "ANOTHER_HIDDEN_THOUGHT" not in dumped
    # Visible answers must survive.
    assert any("pgvector" in m.text for m in clean.messages)
    assert any("HNSW" in m.text for m in clean.messages)
    # The non-conversation queue-operation row must be dropped, leaving 4 turns.
    assert clean.message_count == 4
    # Roles must resolve from the envelope, not collapse to assistant.
    assert [m.role.value for m in clean.messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    # No message body may be a raw JSON dump of the record (the old leak).
    for message in clean.messages:
        assert not message.text.lstrip().startswith("{"), message.text[:80]
