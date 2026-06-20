from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from ai_kb.cli import _set_llm_enabled, app
from ai_kb.config import load_config, set_config_value

EXAMPLE = Path(__file__).parents[1] / "config.example.toml"


def _fresh(tmp_path: Path) -> Path:
    target = tmp_path / "config.local.toml"
    target.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def _fresh_without_llm_fields(tmp_path: Path) -> Path:
    target = tmp_path / "config.local.toml"
    lines = []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.startswith("api_base = ") or line.startswith("api_key = "):
            continue
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def test_set_data_repo_path_roundtrips(tmp_path: Path) -> None:
    cfg = _fresh(tmp_path)
    set_config_value(cfg, "data_repo_path", "D:/Vaults/ai-kb-vault")
    loaded = load_config(cfg)
    assert loaded.data_repo_path.as_posix().endswith("ai-kb-vault")


def test_set_llm_api_fields_scoped_to_section(tmp_path: Path) -> None:
    cfg = _fresh(tmp_path)
    set_config_value(cfg, "api_base", "https://gw.example.com/v1", section="llm")
    set_config_value(cfg, "api_key", "sk-secret-xyz", section="llm")
    set_config_value(cfg, "distill_model", "claude-sonnet-4", section="llm")
    loaded = load_config(cfg)
    assert loaded.llm.api_base == "https://gw.example.com/v1"
    assert loaded.llm.api_key == "sk-secret-xyz"
    assert loaded.llm.distill_model == "claude-sonnet-4"


def test_set_llm_api_fields_insert_when_missing(tmp_path: Path) -> None:
    cfg = _fresh_without_llm_fields(tmp_path)
    set_config_value(cfg, "api_base", "https://gw.example.com/v1", section="llm")
    set_config_value(cfg, "api_key", "sk-secret-xyz", section="llm")
    loaded = load_config(cfg)
    assert loaded.llm.api_base == "https://gw.example.com/v1"
    assert loaded.llm.api_key == "sk-secret-xyz"


def test_set_llm_enabled_writes_bool_token(tmp_path: Path) -> None:
    cfg = _fresh(tmp_path)
    assert load_config(cfg).llm.enabled is False
    _set_llm_enabled(cfg, True)
    assert load_config(cfg).llm.enabled is True
    _set_llm_enabled(cfg, False)
    assert load_config(cfg).llm.enabled is False


def test_set_config_value_rejects_missing_key(tmp_path: Path) -> None:
    cfg = _fresh(tmp_path)
    try:
        set_config_value(cfg, "no_such_key", "x")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError for missing key")


def test_configure_creates_config_when_missing(tmp_path: Path) -> None:
    cfg = tmp_path / "missing" / "config.local.toml"
    result = CliRunner().invoke(
        app,
        [
            "configure",
            "--config",
            str(cfg),
            "--data-repo-path",
            str(tmp_path / "vault"),
            "--api-base",
            "https://gw.example.com/v1",
            "--llm-enabled",
        ],
    )

    assert result.exit_code == 0, result.output
    assert cfg.exists()
    loaded = load_config(cfg)
    assert loaded.data_repo_path.name == "vault"
    assert loaded.llm.api_base == "https://gw.example.com/v1"
    assert loaded.llm.enabled is True
