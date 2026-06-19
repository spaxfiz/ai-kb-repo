"""Typer CLI for ai-kb."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from ai_kb import __version__
from ai_kb.config import AppConfig, expand_path, load_config
from ai_kb.context import Context, make_context
from ai_kb.models import StageResult
from ai_kb.pipeline import DAILY_STAGES
from ai_kb.pipeline import classify as classify_stage
from ai_kb.pipeline import distill as distill_stage
from ai_kb.pipeline import evolve as evolve_stage
from ai_kb.security.secrets import scan_paths, staged_paths
from ai_kb.sync.git_sync import sync as git_sync

app = typer.Typer(help="AI conversation knowledge-base pipeline.")


ConfigOpt = Annotated[
    Path,
    typer.Option("--config", "-c", help="Path to config.local.toml."),
]
VerboseOpt = Annotated[bool, typer.Option("--verbose", "-v", help="Verbose logging.")]


def build_ctx(config: Path, verbose: bool = False) -> Context:
    return make_context(load_config(config), verbose=verbose)


def run_stage(ctx: Context, name: str) -> StageResult:
    if name in DAILY_STAGES:
        return DAILY_STAGES[name](ctx)
    if name == "distill":
        return distill_stage.run(ctx)
    if name == "classify":
        return classify_stage.run(ctx)
    if name == "sync":
        ok, message = git_sync(ctx.vault_dir, f"chore(ai-kb): sync {ctx.config.host}")
        return StageResult(stage="sync", ok=ok, counts={"synced": 1 if ok else 0}, message=message)
    raise typer.BadParameter(f"Unknown stage: {name}")


def run_with_record(ctx: Context, name: str) -> StageResult:
    run_id = ctx.db.begin_run(name, ctx.config.host)
    try:
        result = run_stage(ctx, name)
        status = "success" if result.ok else "failed"
        ctx.db.finish_run(run_id, status, result.counts, result.message)
        return result
    except Exception as exc:
        ctx.db.finish_run(run_id, "failed", {}, str(exc))
        raise


@app.callback()
def main(
    version: Annotated[bool, typer.Option("--version", help="Show version and exit.")] = False,
) -> None:
    if version:
        typer.echo(__version__)
        raise typer.Exit


@app.command()
def run(
    config: ConfigOpt = Path("config.local.toml"),
    verbose: VerboseOpt = False,
    stage: Annotated[
        str | None,
        typer.Option("--stage", help="Run from a single stage instead of the full daily pipeline."),
    ] = None,
    include_llm: Annotated[
        bool,
        typer.Option("--include-llm", help="Also run distill and classify stages."),
    ] = False,
    include_sync: Annotated[
        bool,
        typer.Option("--include-sync", help="Also commit/pull/push the data repo."),
    ] = False,
) -> None:
    """Run the daily pipeline or one specific stage."""
    ctx = build_ctx(config, verbose)
    try:
        stage_names = [stage] if stage else list(DAILY_STAGES)
        if include_llm and not stage:
            stage_names.extend(["distill", "classify"])
        if include_sync and not stage:
            stage_names.append("sync")
        for stage_name in stage_names:
            result = run_with_record(ctx, stage_name)
            typer.echo(format_result(result))
    finally:
        ctx.db.close()


@app.command()
def collect(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Collect changed source files into local staging."""
    _single(config, verbose, "collect")


@app.command()
def clean(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Clean staged traces and remove thinking blocks."""
    _single(config, verbose, "clean")


@app.command()
def redact(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Redact high-confidence secrets from cleaned conversations."""
    _single(config, verbose, "redact")


@app.command()
def dedupe(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Mark exact duplicate conversations."""
    _single(config, verbose, "dedupe")


@app.command()
def archive(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Write redacted conversations into archive/."""
    _single(config, verbose, "archive")


@app.command("filter")
def filter_cmd(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Select conversations worth distilling."""
    _single(config, verbose, "filter")


@app.command()
def distill(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Distill selected conversations into notes with LiteLLM."""
    _single(config, verbose, "distill")


@app.command()
def classify(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Classify inbox notes into projects with LiteLLM."""
    _single(config, verbose, "classify")


@app.command()
def index(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Generate Obsidian MOC/dashboard files."""
    _single(config, verbose, "index")


@app.command()
def stats(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Generate meta/stats/stats.json."""
    _single(config, verbose, "stats")


@app.command()
def sync(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Commit, pull --rebase, and push the data repo."""
    _single(config, verbose, "sync")


@app.command()
def backfill(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Run the non-LLM backfill pipeline."""
    ctx = build_ctx(config, verbose)
    try:
        for name in [
            "collect",
            "clean",
            "redact",
            "dedupe",
            "archive",
            "filter",
            "index",
            "stats",
        ]:
            result = run_with_record(ctx, name)
            typer.echo(format_result(result))
    finally:
        ctx.db.close()


@app.command()
def evolve(
    config: ConfigOpt = Path("config.local.toml"),
    verbose: VerboseOpt = False,
    apply: Annotated[bool, typer.Option("--apply", help="Apply checked proposals.")] = False,
) -> None:
    """Generate or apply low-frequency note refactor proposals."""
    ctx = build_ctx(config, verbose)
    run_id = ctx.db.begin_run("evolve", ctx.config.host)
    try:
        result = evolve_stage.run(ctx, apply=apply)
        ctx.db.finish_run(run_id, "success", result.counts, result.message)
        typer.echo(format_result(result))
    except Exception as exc:
        ctx.db.finish_run(run_id, "failed", {}, str(exc))
        raise
    finally:
        ctx.db.close()


@app.command()
def probe(config: ConfigOpt = Path("config.local.toml")) -> None:
    """Print configured source paths and whether they exist."""
    cfg = load_config(config)
    typer.echo(json.dumps(probe_config(cfg), indent=2, ensure_ascii=False))


@app.command()
def status(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Show local state summary."""
    ctx = build_ctx(config, verbose)
    try:
        typer.echo(json.dumps(ctx.db.status_summary(), indent=2, ensure_ascii=False))
    finally:
        ctx.db.close()


@app.command("secret-scan")
def secret_scan(
    paths: Annotated[
        list[Path] | None,
        typer.Argument(help="Files or directories to scan. Defaults to current directory."),
    ] = None,
    staged: Annotated[
        bool,
        typer.Option("--staged", help="Scan git staged files in the current repository."),
    ] = False,
) -> None:
    """Fail if high-confidence secrets are found."""
    if staged:
        targets = staged_paths(Path.cwd())
    else:
        raw_targets = paths or [Path.cwd()]
        targets = expand_scan_targets(raw_targets)
    findings = scan_paths(targets)
    if findings:
        for finding in findings:
            typer.echo(
                f"{finding.path}:{finding.line}: {finding.kind} {finding.excerpt}",
                err=True,
            )
        raise typer.Exit(1)
    typer.echo("No high-confidence secrets found.")


def _single(config: Path, verbose: bool, name: str) -> None:
    ctx = build_ctx(config, verbose)
    try:
        result = run_with_record(ctx, name)
        typer.echo(format_result(result))
    finally:
        ctx.db.close()


def format_result(result: StageResult) -> str:
    suffix = f" - {result.message}" if result.message else ""
    return f"{result.stage}: {'ok' if result.ok else 'failed'} {result.counts}{suffix}"


def probe_config(config: AppConfig) -> dict[str, object]:
    file_sources = {
        "claude-code": config.sources.claude_code,
        "claude-cowork": config.sources.claude_cowork,
        "codex": config.sources.codex,
        "codex-desktop": config.sources.codex_desktop,
        "vscode-claude": config.sources.vscode_claude,
    }
    result: dict[str, object] = {
        "host": config.host,
        "data_repo_path": str(config.data_repo_path),
        "local_state_dir": str(config.local_state_dir),
        "sources": {},
    }
    sources: dict[str, object] = {}
    for name, source_cfg in file_sources.items():
        sources[name] = [
            {
                "path": str(expand_path(path)),
                "exists": expand_path(path).exists(),
                "enabled": source_cfg.enabled,
            }
            for path in source_cfg.paths
        ]
    sources["web-export"] = {
        "path": str(expand_path(config.sources.web_export.inbox)),
        "exists": expand_path(config.sources.web_export.inbox).exists(),
        "enabled": config.sources.web_export.enabled,
    }
    result["sources"] = sources
    return result


def expand_scan_targets(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(item for item in path.rglob("*") if item.is_file())
        else:
            files.append(path)
    return files


if __name__ == "__main__":
    app()
