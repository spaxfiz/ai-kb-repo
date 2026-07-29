"""U6: entry/verdict contracts and the deterministic fold (state machine edges)."""

from __future__ import annotations

from pathlib import Path

from ai_kb.v2 import entries as E


def make_entry(vault: Path, title: str, relation: str = "new", targets: list[str] | None = None) -> str:
    path = E.write_entry(
        vault,
        host="mac",
        domain="投资",
        kind="decision",
        title=title,
        body=f"结论:{title}\n\n> 原文锚点",
        cites=["conv-1"],
        relation=relation,
        targets=targets,
    )
    return path.stem


def load_and_fold(vault: Path) -> tuple[list[E.Entry], E.Fold]:
    loaded, errors = E.load_entries(vault)
    assert errors == []
    verdicts, verrors = E.load_verdicts(vault)
    assert verrors == []
    return loaded, E.fold(loaded, verdicts)


def test_new_entry_is_active(tmp_path: Path) -> None:
    eid = make_entry(tmp_path, "转债溢价率超40%不参与")
    _, folded = load_and_fold(tmp_path)
    assert folded.status[eid] == E.STATUS_ACTIVE
    assert folded.queue == []


def test_contradiction_puts_both_sides_in_dispute_and_queue(tmp_path: Path) -> None:
    old = make_entry(tmp_path, "结论X")
    new = make_entry(tmp_path, "结论Y与X矛盾", relation="contradicts", targets=[old])
    _, folded = load_and_fold(tmp_path)
    assert folded.status[old] == E.STATUS_DISPUTED
    assert folded.status[new] == E.STATUS_DISPUTED
    assert len(folded.queue) == 1
    assert folded.queue[0].challenger == new


def test_verdict_supersede_settles_queue(tmp_path: Path) -> None:
    old = make_entry(tmp_path, "结论X")
    new = make_entry(tmp_path, "结论Y", relation="contradicts", targets=[old])
    E.write_verdict(tmp_path, host="mac", decision="supersede", keep=[new], supersede=[old])
    _, folded = load_and_fold(tmp_path)
    assert folded.status[new] == E.STATUS_ACTIVE
    assert folded.status[old] == E.STATUS_SUPERSEDED
    assert folded.queue == []


def test_missing_target_invalidates_dispute(tmp_path: Path) -> None:
    new = make_entry(tmp_path, "挑战一个不存在的条目", relation="contradicts", targets=["ghost-01"])
    _, folded = load_and_fold(tmp_path)
    assert folded.status[new] == E.STATUS_ACTIVE
    assert folded.queue == []
    assert len(folded.invalidated) == 1


def test_entry_without_cites_rejected(tmp_path: Path) -> None:
    path = E.layout.entries_dir(tmp_path, "投资") / "mac-BADENTRY.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\nid: mac-BADENTRY\nhost: mac\ndomain: 投资\nkind: fact\n"
        "cites: []\ncreated: '2026-07-26'\ntitle: 无出处\n---\n\n正文",
        encoding="utf-8",
    )
    loaded, errors = E.load_entries(tmp_path)
    assert loaded == []
    assert len(errors) == 1
    assert "mac-BADENTRY" in errors[0]


def test_fold_is_deterministic(tmp_path: Path) -> None:
    old = make_entry(tmp_path, "X")
    make_entry(tmp_path, "Y", relation="contradicts", targets=[old])
    loaded, errors = E.load_entries(tmp_path)
    assert errors == []
    verdicts, _ = E.load_verdicts(tmp_path)
    first = E.fold(loaded, verdicts)
    second = E.fold(list(reversed(loaded)), verdicts)
    assert first.status == second.status
    assert first.queue == second.queue


def test_manual_status_override_wins(tmp_path: Path) -> None:
    eid = make_entry(tmp_path, "手工降级的结论")
    path = next((E.layout.entries_dir(tmp_path, "投资")).glob(f"{eid}.md"))
    text = path.read_text(encoding="utf-8").replace("title:", "status: superseded\ntitle:")
    path.write_text(text, encoding="utf-8")
    _, folded = load_and_fold(tmp_path)
    assert folded.status[eid] == E.STATUS_SUPERSEDED


def test_dossier_view_groups_active_and_disputed(tmp_path: Path) -> None:
    keep_id = make_entry(tmp_path, "保留的结论")
    old = make_entry(tmp_path, "被挑战的结论")
    make_entry(tmp_path, "挑战者", relation="contradicts", targets=[old])
    loaded, folded = load_and_fold(tmp_path)
    view = E.dossier_view(loaded, folded, "投资")
    assert "保留的结论" in view
    assert "有争议(待裁决)" in view
    assert "被挑战的结论" in view
    assert keep_id in view
