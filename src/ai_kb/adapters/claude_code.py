"""Claude local trace adapters."""

from ai_kb.adapters.base import JsonConversationAdapter
from ai_kb.models import Source


class ClaudeCodeAdapter(JsonConversationAdapter):
    source = Source.claude_code


class ClaudeCoworkAdapter(JsonConversationAdapter):
    source = Source.claude_cowork
