"""Review dashboard: activity overview, dossier diffs, adjudication, triage.

Security posture for a loopback app (the browser shares the loopback
interface, so binding to 127.0.0.1 is not origin control): every request must
carry an allowed Host header (kills DNS rebinding); mutating POSTs must carry
a same-origin Origin header (kills cross-site forged verdicts). All
corpus-derived text renders autoescaped; a restrictive CSP backstops.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ai_kb.context import Context, RunLock
from ai_kb.sync.git_sync import commit_paths
from ai_kb.v2 import entries as entries_mod
from ai_kb.v2 import search as search_mod
from ai_kb.v2 import stats as stats_mod

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"


@dataclass(frozen=True)
class QueueItem:
    challenger: str
    challenger_title: str
    targets: tuple[tuple[str, str], ...]  # (id, title)
    challenger_path: str
    target_paths: tuple[str, ...]


def create_app(ctx: Context, allowed_hosts: set[str] | None = None) -> FastAPI:
    port = ctx.config.v2.dashboard_port
    hosts = allowed_hosts or {f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"}
    origins = {f"http://{h}" for h in hosts}
    app = FastAPI(openapi_url=None, docs_url=None)
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        host = request.headers.get("host", "")
        if host not in hosts:
            return Response("forbidden host", status_code=403)
        if request.method == "POST":
            origin = request.headers.get("origin", "")
            if origin not in origins:
                return Response("forbidden origin", status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'"
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    def review(
        request: Request,
        start: Annotated[str | None, Query()] = None,
        end: Annotated[str | None, Query()] = None,
    ) -> Response:
        today = datetime.now(UTC).date()
        end_day = end or today.isoformat()
        start_day = start or (today - timedelta(days=30)).isoformat()
        data = build_review(ctx, start_day, end_day)
        return templates.TemplateResponse(
            request, "review.html", {"start": start_day, "end": end_day, **data}
        )

    @app.get("/dossier/{domain}", response_class=HTMLResponse)
    def dossier(request: Request, domain: str) -> Response:
        loaded, _ = entries_mod.load_entries(ctx.vault_dir)
        verdicts, _ = entries_mod.load_verdicts(ctx.vault_dir)
        folded = entries_mod.fold(loaded, verdicts)
        view = entries_mod.dossier_view(loaded, folded, domain)
        paths = {
            e.front.id: _vault_rel(ctx, e.path)
            for e in loaded
            if e.front.domain == domain
        }
        return templates.TemplateResponse(
            request, "dossier.html", {"domain": domain, "view": view, "paths": paths}
        )

    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request, q: Annotated[str, Query()] = "") -> Response:
        hits: list[search_mod.SearchHit] = []
        degraded = False
        if q.strip():
            hits, degraded = search_mod.search(ctx, q.strip())
        return templates.TemplateResponse(
            request, "search.html", {"q": q, "hits": hits, "degraded": degraded}
        )

    @app.post("/verdict")
    def verdict(
        decision: Annotated[str, Form()],
        keep: Annotated[str, Form()] = "",
        supersede: Annotated[str, Form()] = "",
        note: Annotated[str, Form()] = "",
    ) -> Response:
        keep_ids = [x for x in keep.split(",") if x.strip()]
        supersede_ids = [x for x in supersede.split(",") if x.strip()]
        lock = RunLock(ctx.state_dir)
        if lock.held_by_other():
            entries_mod.record_intent(ctx.state_dir, decision, keep_ids, supersede_ids, note)
        else:
            path = entries_mod.write_verdict(
                ctx.vault_dir, ctx.config.host, decision, keep_ids, supersede_ids, note
            )
            commit_paths(ctx.vault_dir, [path], f"v2: verdict {path.stem}")
        return RedirectResponse(url="/", status_code=303)

    return app


def build_review(ctx: Context, start: str, end: str) -> dict[str, object]:
    loaded, load_errors = entries_mod.load_entries(ctx.vault_dir)
    verdicts, _ = entries_mod.load_verdicts(ctx.vault_dir)
    folded = entries_mod.fold(loaded, verdicts)
    titles = {e.front.id: e.front.title for e in loaded}
    paths = {e.front.id: _vault_rel(ctx, e.path) for e in loaded}

    days = stats_mod.period_slice(stats_mod.merged_days(ctx.vault_dir), start, end)
    day_rows = [
        (day, sources, sum(sources.values()))
        for day, sources in sorted(days.items())
    ]
    max_day = max((total for _, _, total in day_rows), default=1)

    new_entries = [
        e for e in loaded if start <= str(e.front.created)[:10] <= end
    ]
    queue = [
        QueueItem(
            challenger=c.challenger,
            challenger_title=titles.get(c.challenger, c.challenger),
            targets=tuple((t, titles.get(t, t)) for t in c.targets),
            challenger_path=paths.get(c.challenger, ""),
            target_paths=tuple(paths.get(t, "") for t in c.targets),
        )
        for c in folded.queue
    ]
    domains = list(ctx.config.v2.domains)
    domain_stats = {
        d: {
            "active": sum(
                1
                for e in loaded
                if e.front.domain == d
                and folded.status.get(e.front.id) == entries_mod.STATUS_ACTIVE
            ),
            "disputed": sum(
                1
                for e in loaded
                if e.front.domain == d
                and folded.status.get(e.front.id) == entries_mod.STATUS_DISPUTED
            ),
        }
        for d in domains
    }
    return {
        "day_rows": day_rows,
        "max_day": max_day,
        "domains": domains,
        "domain_stats": domain_stats,
        "new_entries": new_entries,
        "entry_paths": paths,
        "queue": queue,
        "suspects": search_mod.suspect_conflicts(ctx),
        "triage": _triage_rows(ctx),
        "load_errors": load_errors,
        "host": ctx.config.host,
    }


def _triage_rows(ctx: Context) -> list[dict[str, object]]:
    # Request handlers run on worker threads; SQLite connections are
    # thread-bound, so open a short-lived one instead of sharing ctx.db.
    from ai_kb.state.db import StateDB

    db = StateDB(ctx.state_dir / "state.sqlite3")
    try:
        return [dict(row) for row in db.triage_rows()]
    finally:
        db.close()


def _vault_rel(ctx: Context, path: Path) -> str:
    try:
        return path.resolve().relative_to(ctx.vault_dir.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def serve(ctx: Context) -> None:
    import uvicorn

    uvicorn.run(
        create_app(ctx),
        host="127.0.0.1",
        port=ctx.config.v2.dashboard_port,
        log_level="warning",
    )
