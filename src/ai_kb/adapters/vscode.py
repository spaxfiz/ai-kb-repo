"""VSCode extension trace adapter."""

from ai_kb.adapters.base import JsonConversationAdapter
from ai_kb.models import Source


class VSCodeAdapter(JsonConversationAdapter):
    source = Source.vscode_claude
