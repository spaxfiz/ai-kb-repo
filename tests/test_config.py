from __future__ import annotations

from pathlib import Path

from ai_kb.config import load_config


def test_load_config_accepts_utf8_bom(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        '\ufeffhost = "windows"\n'
        f'data_repo_path = "{(tmp_path / "vault").as_posix()}"\n'
        f'local_state_dir = "{(tmp_path / "state").as_posix()}"\n',
        encoding="utf-8",
    )

    loaded = load_config(config)

    assert loaded.host == "windows"
    assert loaded.data_repo_path.name == "vault"
    assert loaded.local_state_dir.name == "state"
    assert loaded.llm.thinking_effort == "max"
