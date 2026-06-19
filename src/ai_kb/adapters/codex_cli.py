"""Codex local trace adapters."""

from ai_kb.adapters.base import JsonConversationAdapter
from ai_kb.models import Source


class CodexCliAdapter(JsonConversationAdapter):
    source = Source.codex


class CodexDesktopAdapter(JsonConversationAdapter):
    source = Source.codex_desktop
