from __future__ import annotations

from ai_kb.models import RawConversation, Source
from ai_kb.pipeline.clean import clean_conversation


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
