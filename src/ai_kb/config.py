"""Configuration loading and validation."""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from ai_kb.models import Source


class FileSourceConfig(BaseModel):
    enabled: bool = False
    paths: list[str] = Field(default_factory=list)
    glob: str = "**/*"


class WebExportConfig(BaseModel):
    enabled: bool = False
    inbox: str = "~/ai-kb-inbox"


class SourcesConfig(BaseModel):
    claude_code: FileSourceConfig = Field(default_factory=FileSourceConfig)
    claude_cowork: FileSourceConfig = Field(default_factory=FileSourceConfig)
    codex: FileSourceConfig = Field(default_factory=FileSourceConfig)
    codex_desktop: FileSourceConfig = Field(default_factory=FileSourceConfig)
    vscode_claude: FileSourceConfig = Field(default_factory=FileSourceConfig)
    web_export: WebExportConfig = Field(default_factory=WebExportConfig)


class LLMConfig(BaseModel):
    enabled: bool = False
    api_base: str | None = None  # third-party gateway / router base URL (optional)
    api_key: str | None = None  # credential; lives only in config.local.toml (gitignored)
    filter_model: str = "claude-haiku-4"
    distill_model: str = "claude-sonnet-4"
    classify_model: str = "claude-haiku-4"
    aggregate_model: str | None = None
    evolve_model: str = "claude-sonnet-4"
    temperature: float = 0.2
    thinking_effort: str = "max"
    max_retries: int = 3
    timeout_seconds: int = 60
    max_items_per_run: int = 10


class RedactionConfig(BaseModel):
    mode: str = "high-confidence"
    extra_patterns: list[str] = Field(default_factory=list)


class EvolveConfig(BaseModel):
    split_word_threshold: int = 800
    split_topic_threshold: int = 3
    max_actions_per_run: int = 10


class V2Config(BaseModel):
    domains: list[str] = Field(default_factory=lambda: ["投资", "内容创作"])
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    chunk_chars: int = 1200
    dashboard_port: int = 8377
    signal_llm_review: bool = False

    @field_validator("domains")
    @classmethod
    def _valid_domains(cls, value: list[str]) -> list[str]:
        from ai_kb.v2.layout import validate_domain

        return [validate_domain(domain) for domain in value]


class AppConfig(BaseModel):
    host: str
    data_repo_path: Path
    local_state_dir: Path
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    redaction: RedactionConfig = Field(default_factory=RedactionConfig)
    evolve: EvolveConfig = Field(default_factory=EvolveConfig)
    v2: V2Config = Field(default_factory=V2Config)

    @field_validator("data_repo_path", "local_state_dir", mode="before")
    @classmethod
    def _expand_path(cls, value: str | Path) -> Path:
        return expand_path(value)

    def source_config(self, source: Source) -> FileSourceConfig | None:
        mapping: dict[Source, FileSourceConfig] = {
            Source.claude_code: self.sources.claude_code,
            Source.claude_cowork: self.sources.claude_cowork,
            Source.codex: self.sources.codex,
            Source.codex_desktop: self.sources.codex_desktop,
            Source.vscode_claude: self.sources.vscode_claude,
        }
        return mapping.get(source)


def expand_path(value: str | Path) -> Path:
    raw = os.path.expandvars(str(value))
    raw = raw.replace("%USERPROFILE%", os.environ.get("USERPROFILE", "%USERPROFILE%"))
    raw = raw.replace("%LOCALAPPDATA%", os.environ.get("LOCALAPPDATA", "%LOCALAPPDATA%"))
    raw = raw.replace("%APPDATA%", os.environ.get("APPDATA", "%APPDATA%"))
    return Path(raw).expanduser().resolve()


def load_config(path: str | Path = "config.local.toml") -> AppConfig:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    data = tomllib.loads(config_path.read_text(encoding="utf-8-sig"))
    return AppConfig.model_validate(data)


def set_config_value(path: Path, key: str, value: str, section: str | None = None) -> None:
    """Rewrite a single ``key = "value"`` line in a TOML file in place.

    Used by the cold-start scripts to fill in the vault path and LLM credentials
    without a full TOML writer. ``section`` (e.g. ``"llm"``) scopes the edit to
    lines after that ``[section]`` header so a key like ``enabled`` is unambiguous.
    Validates by reloading afterward; raises if the result no longer parses.
    """
    text = path.read_text(encoding="utf-8-sig")
    escaped = value.replace("\\", "/").replace('"', '\\"')
    replacement = f'{key} = "{escaped}"'
    pattern = re.compile(rf"(?m)^(\s*){re.escape(key)}\s*=.*$")

    if section is None:
        new_text, count = pattern.subn(replacement, text, count=1)
    else:
        new_text, count = _replace_in_section(text, section, key, replacement, pattern)

    if count == 0:
        raise KeyError(f"key '{key}' not found" + (f" in [{section}]" if section else ""))
    path.write_text(new_text, encoding="utf-8")
    tomllib.loads(new_text)  # fail loudly if the edit broke the file


def _replace_in_section(
    text: str, section: str, key: str, replacement: str, pattern: re.Pattern[str]
) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    in_section = False
    section_found = False
    insert_at: int | None = None
    header = re.compile(r"^\s*\[([^\]]+)\]\s*$")
    for i, line in enumerate(lines):
        m = header.match(line)
        if m:
            if m.group(1) == section:
                in_section = True
                section_found = True
                continue
            if in_section:
                insert_at = i
                break
            in_section = False
            continue
        if in_section and pattern.match(line):
            indent = line[: len(line) - len(line.lstrip())]
            lines[i] = f"{indent}{replacement}\n"
            return "".join(lines), 1
    if not section_found:
        return "".join(lines), 0
    if insert_at is None:
        insert_at = len(lines)
    lines.insert(insert_at, f"{replacement}\n")
    return "".join(lines), 1
