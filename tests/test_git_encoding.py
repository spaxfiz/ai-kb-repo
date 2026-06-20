from __future__ import annotations

from pathlib import Path

from ai_kb.sync.git_sync import run_git


def test_run_git_uses_utf8_encoding(monkeypatch, tmp_path: Path) -> None:
    captured = {}

    class Dummy:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(*args, **kwargs):
        captured.update(kwargs)
        return Dummy()

    monkeypatch.setattr("subprocess.run", fake_run)

    run_git(tmp_path, ["status"])

    assert captured["encoding"] == "utf-8"
    assert captured["errors"] == "replace"
