"""Source adapter registry."""

from ai_kb.adapters.base import SourceAdapter
from ai_kb.adapters.claude_code import ClaudeCodeAdapter, ClaudeCoworkAdapter
from ai_kb.adapters.codex_cli import CodexCliAdapter, CodexDesktopAdapter
from ai_kb.adapters.vscode import VSCodeAdapter
from ai_kb.adapters.web_export import WebExportAdapter
from ai_kb.models import Source

ADAPTERS: dict[Source, type[SourceAdapter]] = {
    Source.claude_code: ClaudeCodeAdapter,
    Source.claude_cowork: ClaudeCoworkAdapter,
    Source.codex: CodexCliAdapter,
    Source.codex_desktop: CodexDesktopAdapter,
    Source.vscode_claude: VSCodeAdapter,
}

__all__ = ["ADAPTERS", "SourceAdapter", "WebExportAdapter"]
