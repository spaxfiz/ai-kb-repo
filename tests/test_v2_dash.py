"""U9: dashboard — review page, security guards, verdict/intent writes, stats."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_kb.context import Context, RunLock
from ai_kb.v2 import chunkindex, entries, layout, search, stats
from ai_kb.v2.dash.app import create_app
from tests.test_v2_index import make_ctx, stub_vector, write_conv

ORIGIN = "http://testserver"


def make_client(ctx: Context) -> TestClient:
    app = create_app(ctx, allowed_hosts={"testserver"})
    return TestClient(app)


def seed(ctx: Context) -> tuple[str, str]:
    old = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "溢价率超40%不参与", "正文", ["conv-1"]
    )
    new = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "放宽到50%", "正文", ["conv-2"],
        relation="contradicts", targets=[old.stem],
    )
    ctx.db.record_triage("conv-travel", "旅行内容,无启用域")
    stats.run(ctx)
    return old.stem, new.stem


def test_review_page_shows_all_sections(tmp_path: Path) -> None:
    """AE3: one screen — activity, dossiers, changes, queue, triage."""
    ctx = make_ctx(tmp_path)
    write_conv(ctx.vault_dir, "conv-1", "归档的一段对话,用于活动统计的数据源。")
    seed(ctx)
    client = make_client(ctx)

    page = client.get("/", params={"start": "2020-01-01", "end": "2030-01-01"})

    assert page.status_code == 200
    body = page.text
    assert "AI 活动概览" in body
    assert "投资" in body and "内容创作" in body
    assert "待裁决" in body and "溢价率超40%不参与" in body
    assert "conv-travel" in body  # triage (R22)
    assert "v2/entries/投资/" in body  # source path discoverability (R23)


def test_period_switch_changes_aggregation(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    stats_payload = {
        "host": "mac",
        "days": {"2026-06-01": {"claude-code": 3}, "2026-07-01": {"codex": 2}},
        "totals": {"conversations": 5, "messages": 10},
        "generated_at": "now",
    }
    path = layout.stats_path(ctx.vault_dir, "mac")
    layout.atomic_write(path, json.dumps(stats_payload))
    client = make_client(ctx)

    june = client.get("/", params={"start": "2026-06-01", "end": "2026-06-30"}).text
    july = client.get("/", params={"start": "2026-07-01", "end": "2026-07-31"}).text

    assert "2026-06-01" in june and "2026-07-01" not in june
    assert "2026-07-01" in july and "2026-06-01" not in july


def test_forged_host_rejected(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    app = create_app(ctx)  # default allowlist: 127.0.0.1/localhost only
    client = TestClient(app)  # sends Host: testserver
    assert client.get("/").status_code == 403


def test_cross_origin_verdict_post_rejected_same_origin_ok(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    old, new = seed(ctx)
    client = make_client(ctx)

    forged = client.post(
        "/verdict",
        data={"decision": "supersede", "keep": new, "supersede": old},
        headers={"Origin": "http://evil.example"},
    )
    assert forged.status_code == 403
    verdicts, _ = entries.load_verdicts(ctx.vault_dir)
    assert verdicts == []

    ok = client.post(
        "/verdict",
        data={"decision": "supersede", "keep": new, "supersede": old},
        headers={"Origin": ORIGIN},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    verdicts, _ = entries.load_verdicts(ctx.vault_dir)
    assert len(verdicts) == 1
    assert verdicts[0].front.keep == [new]


def test_verdict_during_lock_becomes_intent_then_applies(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    old, new = seed(ctx)
    client = make_client(ctx)

    import os
    import time

    other = RunLock(ctx.state_dir)
    other.path.parent.mkdir(parents=True, exist_ok=True)
    # A live pid (this test process) stands in for a concurrently running pipeline.
    other.path.write_text(
        json.dumps({"pid": os.getpid(), "started_at": time.time()}), encoding="utf-8"
    )
    try:
        client.post(
            "/verdict",
            data={"decision": "supersede", "keep": new, "supersede": old},
            headers={"Origin": ORIGIN},
            follow_redirects=False,
        )
    finally:
        other.path.unlink()

    verdicts, _ = entries.load_verdicts(ctx.vault_dir)
    assert verdicts == []
    intents = list((ctx.state_dir / "verdict-intents").glob("*.json"))
    assert len(intents) == 1

    applied = entries.apply_intents(ctx.vault_dir, ctx.state_dir, ctx.config.host)
    assert applied == 1
    verdicts, _ = entries.load_verdicts(ctx.vault_dir)
    assert len(verdicts) == 1


def test_search_box_returns_hits(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    write_conv(ctx.vault_dir, "conv-bond", "可转债溢价率讨论,结论是超过百分之四十不参与。")
    chunkindex.run(ctx)
    client = make_client(ctx)

    fragment = client.get("/search", params={"q": "转债溢价 结论"}).text
    assert "conv-bond" in fragment or "溢价率" in fragment


def test_static_htmx_served_locally(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    client = make_client(ctx)
    asset = client.get("/static/htmx.min.js")
    assert asset.status_code == 200
    assert "htmx" in asset.text[:200]
    page = client.get("/").text
    assert "unpkg.com" not in page and "cdn" not in page.lower()


def test_suspect_conflicts_from_similar_vectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = make_ctx(tmp_path, llm_enabled=True)
    monkeypatch.setattr(
        chunkindex, "embed_texts", lambda _ctx, texts: [stub_vector(t[:10]) for t in texts]
    )
    entries.write_entry(ctx.vault_dir, "mac", "投资", "decision", "结论甲", "同样的正文开头相同", ["c1"])
    entries.write_entry(ctx.vault_dir, "mac", "投资", "decision", "结论乙", "同样的正文开头相同", ["c2"])
    chunkindex.run(ctx)

    pairs = search.suspect_conflicts(ctx)
    assert len(pairs) == 1
    assert {pairs[0].title_a, pairs[0].title_b} == {"结论甲", "结论乙"}


def test_stats_deterministic_recompute(tmp_path: Path) -> None:
    """R2: delete the stats file, recompute, identical aggregate."""
    ctx = make_ctx(tmp_path)
    write_conv(ctx.vault_dir, "c1", "第一段对话内容,足够长以进入统计。")
    write_conv(ctx.vault_dir, "c2", "第二段对话内容,来自另一天也无所谓。")
    stats.run(ctx)
    path = layout.stats_path(ctx.vault_dir, "mac")
    first = json.loads(path.read_text(encoding="utf-8"))
    path.unlink()
    stats.run(ctx)
    second = json.loads(path.read_text(encoding="utf-8"))
    assert first["days"] == second["days"]
    assert first["totals"] == second["totals"]
