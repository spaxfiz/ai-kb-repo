from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from ai_kb.cli import app
from ai_kb.models import StageResult


def _write_config(path: Path, vault_dir: Path, state_dir: Path) -> None:
    path.write_text(
        f'''
host = "windows"
data_repo_path = "{vault_dir.as_posix()}"
local_state_dir = "{state_dir.as_posix()}"

[sources.web_export]
enabled = false
inbox = "{(state_dir / "inbox").as_posix()}"

[llm]
enabled = true
api_base = "https://example.com/v1"
api_key = "sk-test"
filter_model = "mock"
distill_model = "mock"
classify_model = "mock"
evolve_model = "mock"
aggregate_model = "mock"
temperature = 0.2
max_retries = 1
timeout_seconds = 1
''',
        encoding="utf-8",
    )


def test_run_llm_processes_all_classify_items(tmp_path: Path, monkeypatch) -> None:
    vault_dir = tmp_path / "vault"
    state_dir = tmp_path / "state"
    config = tmp_path / "config.toml"
    _write_config(config, vault_dir, state_dir)

    inbox = vault_dir / "notes" / "_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for idx in range(3):
        (inbox / f"note-{idx}.md").write_text(
            f"---\ntitle: note {idx}\ncontent-type: concept\n---\n\nbody {idx}\n",
            encoding="utf-8",
        )

    from ai_kb.pipeline import classify as classify_stage

    class DummyDecision:
        project = "Demo"
        parent = ""
        topics: list[str] = []
        confidence = "high"

    monkeypatch.setattr(classify_stage, "call_structured", lambda *args, **kwargs: DummyDecision())
    from ai_kb.pipeline import aggregate as aggregate_stage

    monkeypatch.setattr(
        aggregate_stage,
        "run",
        lambda ctx: StageResult(stage="aggregate", counts={"skipped": 0}),
    )

    # v2: legacy organization stages left the default chain; they stay
    # reachable one-by-one via --only during the transition.
    runner = CliRunner()
    for stage in ("classify", "curate"):
        result = runner.invoke(app, ["run", "--only", stage, "--config", str(config)])
        assert result.exit_code == 0, result.output
    assert not list(inbox.glob("*.md"))
    assert len(list((vault_dir / "notes" / "_evidence").rglob("*.md"))) == 3
