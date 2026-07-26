"""Typer CLI for ai-kb.

The user-facing surface is intentionally small: five commands cover the whole
workflow. Individual pipeline stages are still runnable for debugging via
``run --only`` / ``run --from`` rather than as separate top-level commands.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Annotated

import typer

from ai_kb import __version__
from ai_kb.config import AppConfig, expand_path, load_config, set_config_value
from ai_kb.context import Context, make_context
from ai_kb.models import StageResult
from ai_kb.notify import notify
from ai_kb.pipeline import DAILY_STAGES
from ai_kb.pipeline import aggregate as aggregate_stage
from ai_kb.pipeline import classify as classify_stage
from ai_kb.pipeline import curate as curate_stage
from ai_kb.pipeline import distill as distill_stage
from ai_kb.pipeline import evolve as evolve_stage
from ai_kb.pipeline import reframe as reframe_stage
from ai_kb.schedule import install_daily
from ai_kb.security.secrets import scan_paths, staged_paths
from ai_kb.sync.git_sync import sync as git_sync

app = typer.Typer(
    help="AI conversation knowledge-base pipeline.",
    no_args_is_help=True,
)

# The v2 daily flow, in order; sync is appended unless --no-sync.
# LEGACY_LLM_STAGES are the retired v1 organization layer — out of the default
# chain, reachable only via `run --only <stage>` during the transition.
BASE_ORDER: list[str] = list(DAILY_STAGES)
LEGACY_LLM_STAGES: list[str] = ["distill", "classify", "curate", "aggregate", "reframe"]
ALL_STAGES: list[str] = [*BASE_ORDER, *LEGACY_LLM_STAGES, "sync"]


ConfigOpt = Annotated[Path, typer.Option("--config", "-c", help="Path to config.local.toml.")]
VerboseOpt = Annotated[bool, typer.Option("--verbose", "-v", help="Verbose logging.")]


def build_ctx(config: Path, verbose: bool = False, dry_run: bool = False) -> Context:
    return make_context(load_config(config), verbose=verbose, dry_run=dry_run)


def run_stage(ctx: Context, name: str) -> StageResult:
    if name in DAILY_STAGES:
        return DAILY_STAGES[name](ctx)
    if name == "distill":
        return distill_stage.run(ctx)
    if name == "classify":
        return classify_stage.run(ctx)
    if name == "curate":
        return curate_stage.run(ctx)
    if name == "aggregate":
        return aggregate_stage.run(ctx)
    if name == "reframe":
        return reframe_stage.run(ctx, apply=True)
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


def plan_stages(only: str | None, from_stage: str | None, llm: bool, no_sync: bool) -> list[str]:
    """Resolve the ordered stage list for a run from the flags.

    --llm no longer splices the retired v1 organization stages: signal/ingest
    are already in the daily chain and gate themselves on [llm].enabled.
    """
    del llm  # kept for CLI compatibility; semantics moved to signal review
    full = [*BASE_ORDER]
    if not no_sync:
        full.append("sync")

    if only:
        _require_stage(only)
        return [only]
    if from_stage:
        _require_stage(from_stage)
        return full[full.index(from_stage) :]
    return full


def _require_stage(name: str) -> None:
    if name not in ALL_STAGES:
        raise typer.BadParameter(f"Unknown stage '{name}'. Valid: {', '.join(ALL_STAGES)}")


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
    llm: Annotated[
        bool,
        typer.Option("--llm", help="Enable the LLM second opinion in signal review (needs [llm].enabled)."),
    ] = False,
    no_sync: Annotated[
        bool,
        typer.Option("--no-sync", help="Do not commit/pull/push the data repo."),
    ] = False,
    only: Annotated[
        str | None,
        typer.Option("--only", help="Run only this one stage (for debugging)."),
    ] = None,
    from_stage: Annotated[
        str | None,
        typer.Option("--from", help="Run from this stage to the end of the plan."),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Preview the plan and discovered files; write nothing."),
    ] = False,
) -> None:
    """Run the pipeline end to end. Pushes to Git by default; use --no-sync to hold back."""
    cfg = load_config(config)
    stages = plan_stages(only, from_stage, llm, no_sync)
    if dry_run:
        typer.echo(json.dumps(dry_run_preview(cfg, stages), indent=2, ensure_ascii=False))
        return
    ctx = make_context(cfg, verbose=verbose)
    if llm:
        ctx.config.v2.signal_llm_review = True
    from ai_kb.context import RunLock
    from ai_kb.v2.entries import apply_intents

    lock = RunLock(ctx.state_dir)
    if not lock.acquire():
        typer.echo("another ai-kb run holds the lock; exiting")
        ctx.db.close()
        raise typer.Exit(1)
    failed_stages: list[str] = []
    try:
        applied = apply_intents(ctx.vault_dir, ctx.state_dir, cfg.host)
        if applied:
            typer.echo(f"applied {applied} queued verdict intent(s)")
        for stage_name in stages:
            result = run_with_record(ctx, stage_name)
            typer.echo(format_result(result))
            if not result.ok:
                failed_stages.append(result.stage)
        if failed_stages:
            raise typer.Exit(1)
    finally:
        lock.release()
        ctx.db.close()


@app.command()
def ask(
    query: Annotated[str, typer.Argument(help="自然语言问题,支持模糊中文/英文查询。")],
    config: ConfigOpt = Path("config.local.toml"),
    limit: Annotated[int, typer.Option("--limit", "-n", help="返回条数。")] = 8,
    no_llm: Annotated[bool, typer.Option("--no-llm", help="仅检索,不做 LLM 合成回答。")] = False,
    verbose: VerboseOpt = False,
) -> None:
    """语义检索全部归档与领域档案,返回带出处的结果。"""
    from ai_kb.v2 import search as v2_search

    ctx = build_ctx(config, verbose=verbose)
    hits, degraded = v2_search.search(ctx, query, limit=limit)
    if degraded:
        typer.echo("⚠ 向量检索不可用,已降级为关键词检索。")
    if not hits:
        typer.echo("未找到相关内容。可尝试换一种说法,或先运行 run 更新索引。")
        return
    if not no_llm:
        answer = v2_search.synthesize(ctx, query, hits)
        if answer:
            typer.echo(answer)
            typer.echo("")
    for i, hit in enumerate(hits, 1):
        flag = " [有争议]" if hit.disputed else ""
        label = hit.title if hit.kind == "entry" else hit.ref_id
        typer.echo(f"[{i}]{flag} ({hit.kind}) {label}")
        typer.echo(f"    {hit.snippet[:120].replace(chr(10), ' ')}")
        typer.echo(f"    来源: {hit.source}")


@app.command()
def review(
    config: ConfigOpt = Path("config.local.toml"),
    verbose: VerboseOpt = False,
) -> None:
    """启动本地回顾 dashboard(仅绑定 127.0.0.1)。"""
    from ai_kb.v2.dash.app import serve

    ctx = build_ctx(config, verbose=verbose)
    typer.echo(f"dashboard: http://127.0.0.1:{ctx.config.v2.dashboard_port}/  (Ctrl+C 退出)")
    serve(ctx)


@app.command()
def rebuild(
    domain: Annotated[str, typer.Argument(help="要重建的领域名(config [v2].domains 之一)。")],
    config: ConfigOpt = Path("config.local.toml"),
    verbose: VerboseOpt = False,
) -> None:
    """仅凭条目引用的源对话重建整个领域档案;dangling 引用会中止且不改动 vault。"""
    from ai_kb.v2 import rebuild as v2_rebuild

    ctx = build_ctx(config, verbose=verbose)
    result = v2_rebuild.run(ctx, domain)
    typer.echo(format_result(result))
    if not result.ok:
        raise typer.Exit(1)


@app.command()
def setup(
    config: Annotated[
        Path,
        typer.Option("--config", "-c", help="Target config path to create."),
    ] = Path("config.local.toml"),
) -> None:
    """Create config.local.toml for this OS, then probe source paths."""
    if config.exists():
        typer.echo(f"{config} already exists; leaving it untouched.")
    else:
        template = example_config_for_platform()
        if not template.exists():
            raise typer.BadParameter(f"Example config not found: {template}")
        shutil.copyfile(template, config)
        typer.echo(f"Created {config} from {template.name}. Edit paths, then re-run setup to probe.")
    cfg = load_config(config)
    typer.echo(json.dumps(probe_config(cfg), indent=2, ensure_ascii=False))


@app.command()
def configure(
    config: ConfigOpt = Path("config.local.toml"),
    data_repo_path: Annotated[str | None, typer.Option(help="Set data_repo_path (vault).")] = None,
    host: Annotated[str | None, typer.Option(help="Set host name.")] = None,
    llm_enabled: Annotated[bool | None, typer.Option("--llm-enabled/--llm-disabled")] = None,
    api_base: Annotated[str | None, typer.Option(help="Set [llm].api_base.")] = None,
    api_key: Annotated[str | None, typer.Option(help="Set [llm].api_key.")] = None,
    model: Annotated[
        str | None,
        typer.Option(help="Set the distill model (the primary model)."),
    ] = None,
    llm_timeout: Annotated[
        int | None,
        typer.Option("--llm-timeout", help="Set [llm].timeout_seconds."),
    ] = None,
) -> None:
    """Write specific config values into config.local.toml (used by bootstrap)."""
    ensure_config_exists(config)
    if data_repo_path is not None:
        set_config_value(config, "data_repo_path", data_repo_path)
    if host is not None:
        set_config_value(config, "host", host)
    if api_base is not None:
        set_config_value(config, "api_base", api_base, section="llm")
    if api_key is not None:
        set_config_value(config, "api_key", api_key, section="llm")
    if model is not None:
        set_config_value(config, "distill_model", model, section="llm")
    if llm_timeout is not None:
        _set_llm_int(config, "timeout_seconds", llm_timeout)
    if llm_enabled is not None:
        # bool is not a string value; write the literal token directly.
        _set_llm_enabled(config, llm_enabled)
    typer.echo("configure: updated config.local.toml")


@app.command()
def status(config: ConfigOpt = Path("config.local.toml"), verbose: VerboseOpt = False) -> None:
    """Show local state: counts per source, recent runs, and health backlog."""
    ctx = build_ctx(config, verbose)
    try:
        summary = ctx.db.status_summary()
        summary["host"] = ctx.config.host
        summary["aggregate"] = aggregate_stage.status(ctx.vault_dir)
        typer.echo(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        ctx.db.close()


@app.command(hidden=True)
def evolve(
    config: ConfigOpt = Path("config.local.toml"),
    verbose: VerboseOpt = False,
    apply: Annotated[bool, typer.Option("--apply", help="Let the LLM decide and apply refactors.")] = False,
) -> None:
    """Evolve notes. Writes an audit log; with --apply and [llm].enabled, the LLM
    decides split/merge/reorg per candidate and applies confident ones directly."""
    ctx = build_ctx(config, verbose)
    run_id = ctx.db.begin_run("evolve", ctx.config.host)
    try:
        result = evolve_stage.run(ctx, apply=apply)
        ctx.db.finish_run(run_id, "success" if result.ok else "failed", result.counts, result.message)
        typer.echo(format_result(result))
    except Exception as exc:
        ctx.db.finish_run(run_id, "failed", {}, str(exc))
        raise
    finally:
        ctx.db.close()


@app.command(hidden=True)
def reframe(
    config: ConfigOpt = Path("config.local.toml"),
    verbose: VerboseOpt = False,
    apply: Annotated[bool, typer.Option("--apply", help="Write derived metadata and knowledge views.")] = False,
    min_cluster_notes: Annotated[
        int,
        typer.Option("--min-cluster-notes", min=2, help="Minimum notes for a cross-context subject page."),
    ] = 12,
) -> None:
    """Build project-independent knowledge views from existing notes."""
    ctx = build_ctx(config, verbose)
    run_id = ctx.db.begin_run("reframe", ctx.config.host)
    try:
        result = reframe_stage.run(ctx, apply=apply, min_cluster_notes=min_cluster_notes)
        ctx.db.finish_run(run_id, "success" if result.ok else "failed", result.counts, result.message)
        typer.echo(format_result(result))
    except Exception as exc:
        ctx.db.finish_run(run_id, "failed", {}, str(exc))
        raise
    finally:
        ctx.db.close()


@app.command()
def schedule(
    config: ConfigOpt = Path("config.local.toml"),
    hour: Annotated[int, typer.Option("--hour", help="Daily run hour, 0-23 (local time).")] = 21,
    minute: Annotated[int, typer.Option("--minute", help="Daily run minute, 0-59.")] = 0,
    llm: Annotated[
        bool,
        typer.Option("--llm/--no-llm", help="Include distill+classify+aggregate in the daily task (default: on)."),
    ] = True,
) -> None:
    """Install a daily system task that runs `run --llm` (idempotent; skips if present)."""
    python = Path(sys.executable)
    project_dir = Path(__file__).parents[2]
    config_abs = config.resolve()
    result = install_daily(python, project_dir, config_abs, hour=hour, minute=minute, llm=llm)
    state = "already installed" if result.already_existed else ("installed" if result.ok else "failed")
    typer.echo(f"schedule: {state} - {result.message}")
    if not result.ok:
        raise typer.Exit(1)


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
    """Fail if high-confidence secrets are found. Used by the pre-commit hook."""
    if staged:
        targets = staged_paths(Path.cwd())
    else:
        raw_targets = paths or [Path.cwd()]
        targets = expand_scan_targets(raw_targets)
    findings = scan_paths(targets)
    if findings:
        for finding in findings:
            typer.echo(f"{finding.path}:{finding.line}: {finding.kind} {finding.excerpt}", err=True)
        kinds = sorted({f.kind for f in findings})
        notify(
            "ai-kb: 疑似密钥未脱敏",
            f"扫描命中 {len(findings)} 处（{', '.join(kinds)}），提交/推送已拦下。",
        )
        raise typer.Exit(1)
    typer.echo("No high-confidence secrets found.")


def _set_llm_enabled(config: Path, enabled: bool) -> None:
    """Write the unquoted boolean `enabled = true/false` inside [llm]."""
    text = config.read_text(encoding="utf-8-sig")
    lines = text.splitlines(keepends=True)
    in_llm = False
    token = "true" if enabled else "false"
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_llm = stripped == "[llm]"
            continue
        if in_llm and stripped.split("=")[0].strip() == "enabled":
            lines[i] = f"enabled = {token}\n"
            break
    config.write_text("".join(lines), encoding="utf-8")


def _set_llm_int(config: Path, key: str, value: int) -> None:
    if value <= 0:
        raise typer.BadParameter(f"{key} must be positive")
    _set_llm_literal(config, key, str(value))


def _set_llm_literal(config: Path, key: str, value: str) -> None:
    """Write an unquoted TOML literal inside [llm], inserting if missing."""
    text = config.read_text(encoding="utf-8-sig")
    lines = text.splitlines(keepends=True)
    in_llm = False
    insert_at: int | None = None
    replaced = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_llm and insert_at is None:
                insert_at = i
                break
            in_llm = stripped == "[llm]"
            continue
        if in_llm and stripped.split("=")[0].strip() == key:
            lines[i] = f"{key} = {value}\n"
            replaced = True
            break
    if not replaced:
        if not in_llm:
            raise typer.BadParameter("[llm] section not found")
        insert_at = len(lines) if insert_at is None else insert_at
        lines.insert(insert_at, f"{key} = {value}\n")
    config.write_text("".join(lines), encoding="utf-8")


def ensure_config_exists(config: Path) -> None:
    """Create a local config from the platform template when missing."""
    if config.exists():
        return
    template = example_config_for_platform()
    if not template.exists():
        raise typer.BadParameter(f"Example config not found: {template}")
    config.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template, config)
    typer.echo(f"Created {config} from {template.name}.")


def format_result(result: StageResult) -> str:
    suffix = f" - {result.message}" if result.message else ""
    return f"{result.stage}: {'ok' if result.ok else 'failed'} {result.counts}{suffix}"


def example_config_for_platform() -> Path:
    root = Path(__file__).parents[2]
    if sys.platform == "darwin":
        return root / "config.example.macos.toml"
    return root / "config.example.toml"


def dry_run_preview(config: AppConfig, stages: list[str]) -> dict[str, object]:
    from ai_kb.adapters import ADAPTERS, WebExportAdapter

    discovered: dict[str, int] = {}
    for source, adapter_cls in ADAPTERS.items():
        source_cfg = config.source_config(source)
        if source_cfg is None or not source_cfg.enabled:
            continue
        adapter = adapter_cls(source_cfg, config.host)
        discovered[source.value] = sum(1 for _ in adapter.discover(None))
    if config.sources.web_export.enabled:
        web = WebExportAdapter(config.sources.web_export, config.host)
        discovered["web-export"] = sum(1 for _ in web.discover(None))
    return {
        "host": config.host,
        "plan": stages,
        "data_repo_path": str(config.data_repo_path),
        "discovered_files": discovered,
        "sources": probe_config(config)["sources"],
    }


def probe_config(config: AppConfig) -> dict[str, object]:
    file_sources = {
        "claude-code": config.sources.claude_code,
        "claude-cowork": config.sources.claude_cowork,
        "codex": config.sources.codex,
        "codex-desktop": config.sources.codex_desktop,
        "vscode-claude": config.sources.vscode_claude,
    }
    sources: dict[str, object] = {}
    for name, source_cfg in file_sources.items():
        sources[name] = [
            {
                "path": str(expand_path(path)),
                "exists": expand_path(path).exists(),
                "enabled": source_cfg.enabled,
                "unresolved": "%" in str(expand_path(path)),
            }
            for path in source_cfg.paths
        ]
    inbox = expand_path(config.sources.web_export.inbox)
    sources["web-export"] = {
        "path": str(inbox),
        "exists": inbox.exists(),
        "enabled": config.sources.web_export.enabled,
        "unresolved": "%" in str(inbox),
    }
    return {
        "host": config.host,
        "data_repo_path": str(config.data_repo_path),
        "local_state_dir": str(config.local_state_dir),
        "sources": sources,
    }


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
