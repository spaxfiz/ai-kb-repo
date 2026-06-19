"""Configuration loading and validation."""

from __future__ import annotations

import os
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
    filter_model: str = "claude-haiku-4"
    distill_model: str = "claude-sonnet-4"
    classify_model: str = "claude-haiku-4"
    evolve_model: str = "claude-sonnet-4"
    temperature: float = 0.2
    max_retries: int = 3


class RedactionConfig(BaseModel):
    mode: str = "high-confidence"
    extra_patterns: list[str] = Field(default_factory=list)


class EvolveConfig(BaseModel):
    split_word_threshold: int = 800
    split_topic_threshold: int = 3
    max_actions_per_run: int = 10


class AppConfig(BaseModel):
    host: str
    data_repo_path: Path
    local_state_dir: Path
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    redaction: RedactionConfig = Field(default_factory=RedactionConfig)
    evolve: EvolveConfig = Field(default_factory=EvolveConfig)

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
