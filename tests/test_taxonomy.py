from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.taxonomy import canonical_project, canonical_topic_key, infer_project, note_quality


def test_project_aliases_merge_ai_kb_names() -> None:
    assert canonical_project("ai-kb") == "AI-KB项目"
    assert canonical_project("ai-knowledge-base") == "AI-KB项目"
    assert canonical_project("[[项目:AI对话知识库]]") == "AI-KB项目"


def test_path_like_project_hint_uses_known_project_alias() -> None:
    assert canonical_project("/Users/me/Documents/Project/spaxfiz/ai-kb-repo") == "AI-KB项目"
    assert canonical_project(r"C:\Users\me\Documents\ai-conversation-kb") == "AI-KB项目"


def test_unknown_path_like_project_hint_falls_back_to_unknown() -> None:
    assert canonical_project("/Users/me/Documents/tmp/random-scratch") == "未归类"
    assert canonical_project("投资/交易策略") == "投资/交易策略"
    assert infer_project("/Users/me/Documents/tmp/random-scratch", "AI 对话复盘", "产品策略讨论。", "") == "未归类"


def test_project_can_be_inferred_from_ai_kb_context() -> None:
    assert infer_project("", "Dataview 安装", "Obsidian vault 和 aggregate pipeline", "AI-KB项目") == "AI-KB项目"


def test_generic_ai_conversation_is_not_ai_kb_project() -> None:
    assert infer_project("", "AI 对话复盘", "这是一段通过 AI 对话沉淀出的产品策略讨论。", "") == "未归类"


def test_domain_specific_notes_do_not_fall_into_ai_kb_project() -> None:
    assert (
        infer_project("", "中国短视频消费偏好分析", "搜索和总结中国市场短视频消费偏好，帮助我起号。", "")
        == "内容创作"
    )
    assert (
        infer_project("", "广西深度自驾游规划", "生成一份详实的旅行计划，包含路线、景点和住宿选择。", "")
        == "旅行规划"
    )
    assert (
        infer_project("", "AI代码标注后的兼职机会展望", "分析代码标注见顶后程序员还有哪些兼职机会。", "")
        == "职业与收入"
    )
    assert (
        infer_project("", "AI数据标注harness工作流程", "创建 GitLab 仓库，docker compose 启动并测试 AI 结果。", "")
        == "AI标注与评测"
    )
    assert (
        infer_project("", "光伏ETF网格交易最优间隔算法", "使用 akshare 获取 516290 光伏 ETF 日线数据。", "")
        == "投资策略"
    )


def test_existing_project_field_does_not_lock_wrong_classification() -> None:
    assert (
        infer_project(
            "内容创作",
            "寻求额外收益的投资策略优化",
            "讨论 ETF、期权、covered call、基金组合和市场估值。",
            "寻求额外收益的投资策略优化",
        )
        == "投资策略"
    )
    assert (
        infer_project(
            "AI-KB项目",
            "中国短视频消费偏好分析",
            "搜索和总结中国市场短视频消费偏好，帮助我起号。",
            "中国短视频消费偏好分析",
        )
        == "内容创作"
    )


def test_external_tooling_is_not_ai_kb_project_even_with_old_project_field() -> None:
    assert (
        infer_project(
            "AI-KB项目",
            "插件 (Plugin) 概念与使用",
            "Claude Code 通过 plugin marketplace 安装 claude-mem 插件以获得跨会话记忆。",
            "plugin",
        )
        == "软件开发与工具"
    )
    assert (
        infer_project(
            "AI-KB项目",
            "代码质量门控检查",
            "项目在多次迭代中均通过 ruff、mypy、pytest 检查。",
            "code-quality",
        )
        == "AI-KB项目"
    )


def test_topic_aliases_merge_common_names() -> None:
    assert canonical_topic_key("ai-knowledge-base") == "AI-KB项目"
    assert canonical_topic_key("mac") == "macOS"
    assert canonical_topic_key("cross-platform") == "跨平台支持"


def test_low_context_observation_is_not_user_facing() -> None:
    post = frontmatter.Post(
        "用户指出 mac 端路径还没有处理。未来需要调查路径拼接、配置加载、文件输出等环节。",
        title="macOS 路径处理缺口",
        **{"content-type": "concept"},
    )

    decision = note_quality(post, Path("mac.md"))

    assert not decision.keep_user_facing


def test_structured_long_solution_is_user_facing() -> None:
    body = "\n".join(
        [
            "## 背景",
            "用户需要把会话知识库按主题聚合，避免同一 session 被拆散。",
            "## 方案",
            "先按项目和 topic-key 归一，再把低上下文碎片降级为证据。",
            "## 实施",
            "新增 curate 阶段，在 aggregate 前执行，并把 evidence 目录纳入聚合。",
            "## 验证",
            "通过测试确认别名会合并，低价值碎片不会出现在项目笔记区。",
            *["这是一段补充说明，描述约束、取舍、流程、结果和后续验证。" for _ in range(20)],
        ]
    )
    post = frontmatter.Post(body, title="知识库聚合方案", **{"content-type": "concept"})

    decision = note_quality(post, Path("solution.md"))

    assert decision.keep_user_facing
