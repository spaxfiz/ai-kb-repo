"""U3: structural signal filter — default drop, keep only signal-bearing conversations."""

from __future__ import annotations

from pathlib import Path

from ai_kb.models import CleanConversation, Message, Role, Source
from ai_kb.state.db import StateDB
from ai_kb.v2 import signal


def conv(messages: list[Message], conv_id: str = "c1") -> CleanConversation:
    return CleanConversation(
        id=conv_id,
        source=Source.claude_code,
        host="mac",
        messages=messages,
        content_hash="h-" + conv_id,
        message_count=len(messages),
    )


def msg(role: Role, text: str) -> Message:
    return Message(role=role, text=text)


def test_single_turn_dropped() -> None:
    decision = signal.evaluate(conv([msg(Role.user, "什么是期权?" * 30)]))
    assert decision.keep is False
    assert decision.reasons == ["too-small"]


def test_plain_qa_dropped_by_default() -> None:
    messages = [
        msg(Role.user, "帮我解释一下这个概念,大概两百字。" * 3),
        msg(Role.assistant, "好的,这个概念的解释如下。" * 30),
    ]
    decision = signal.evaluate(conv(messages))
    assert decision.keep is False
    assert decision.reasons == ["no-durable-signal"]


def test_user_correction_kept() -> None:
    messages = [
        msg(Role.user, "帮我写一个部署脚本,要求如下。" * 5),
        msg(Role.assistant, "这是脚本内容。" * 100),
        msg(Role.user, "不对,应该用 rsync 而不是 scp"),
        msg(Role.assistant, "已改用 rsync。" * 40),
    ]
    decision = signal.evaluate(conv(messages))
    assert decision.keep is True
    assert "user-correction" in decision.reasons


def test_debug_closure_kept() -> None:
    messages = [msg(Role.user, "跑一下测试,看看为什么失败。" * 3)]
    for _ in range(4):
        messages.append(msg(Role.tool, "Traceback (most recent call last): Error: boom"))
        messages.append(msg(Role.assistant, "再试一个修法。" * 20))
    messages.extend(
        [
            msg(Role.assistant, "修好了,根因是时区解析。" * 10),
            msg(Role.user, "好的,谢谢"),
            msg(Role.assistant, "已提交。" * 10),
        ]
    )
    decision = signal.evaluate(conv(messages))
    assert decision.keep is True
    assert "debug-closure" in decision.reasons


def test_unresolved_errors_not_debug_closure() -> None:
    messages = [msg(Role.user, "看看为什么失败,持续排查。" * 3)]
    for _ in range(6):
        messages.append(msg(Role.tool, "Error: still broken"))
        messages.append(msg(Role.assistant, "还没找到原因。" * 20))
    decision = signal.evaluate(conv(messages))
    assert "debug-closure" not in decision.reasons


def test_high_effort_kept() -> None:
    messages = []
    for _ in range(5):
        messages.append(msg(Role.user, "继续调整这个方案,细节如下。" * 4))
        messages.append(msg(Role.assistant, "调整完成,输出如下。" * 30))
        messages.append(msg(Role.tool, "ok"))
    decision = signal.evaluate(conv(messages))
    assert decision.keep is True
    assert "high-effort" in decision.reasons


def test_cross_session_repeat_via_db(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "state.sqlite3")
    ask_a = "帮我把这批照片按日期整理成目录结构好吗,规则和上次一样,按年月建两级文件夹再移动文件。" * 3
    ask_b = "顺便把重复的照片找出来删掉,用内容哈希判断重复,保留最早的那份,其余移入待删除目录。" * 3
    first = conv([msg(Role.user, ask_a), msg(Role.user, ask_b)], conv_id="old")
    db.add_msg_hashes(first.id, signal.user_msg_hashes(first))
    second = conv([msg(Role.user, ask_a), msg(Role.user, ask_b)], conv_id="new")
    hashes = signal.user_msg_hashes(second)
    assert db.repeat_conv_count("new", hashes) == 1
    decision = signal.evaluate(second, repeat_hits=1)
    assert decision.keep is True
    assert any(r.startswith("cross-session-repeat") for r in decision.reasons)
    db.close()


def test_rules_only_without_llm(tmp_path: Path) -> None:
    """LLM layer off → pure rules run fine (llm_review returns None)."""

    class FakeConfig:
        class v2:  # noqa: N801 - minimal stub
            signal_llm_review = False

        class llm:  # noqa: N801
            enabled = False

    class FakeCtx:
        config = FakeConfig()

    assert signal.llm_review(FakeCtx(), conv([msg(Role.user, "x" * 300)] * 8)) is None
