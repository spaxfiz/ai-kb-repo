"""Project, topic, and note-quality rules for the knowledge layer."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import frontmatter

CANONICAL_AI_KB_PROJECT = "AI-KB项目"
CANONICAL_UNKNOWN_PROJECT = "未归类"
CANONICAL_INVESTMENT_PROJECT = "投资策略"
CANONICAL_CONTENT_PROJECT = "内容创作"
CANONICAL_TRAVEL_PROJECT = "旅行规划"
CANONICAL_CAREER_PROJECT = "职业与收入"
CANONICAL_AI_LABELING_PROJECT = "AI标注与评测"
CANONICAL_SOFTWARE_PROJECT = "软件开发与工具"

PROJECT_ALIASES = {
    "ai-kb": CANONICAL_AI_KB_PROJECT,
    "ai-kb-repo": CANONICAL_AI_KB_PROJECT,
    "ai-knowledge-base": CANONICAL_AI_KB_PROJECT,
    "ai-knowledgebase": CANONICAL_AI_KB_PROJECT,
    "ai-conversation-kb": CANONICAL_AI_KB_PROJECT,
    "ai-kb项目": CANONICAL_AI_KB_PROJECT,
    "ai-kb-project": CANONICAL_AI_KB_PROJECT,
    "ai知识库": CANONICAL_AI_KB_PROJECT,
    "ai对话知识库": CANONICAL_AI_KB_PROJECT,
    "ai对话知识库项目": CANONICAL_AI_KB_PROJECT,
    "project/ai-kb": CANONICAL_AI_KB_PROJECT,
    "project/ai-conversation-kb": CANONICAL_AI_KB_PROJECT,
    "项目-ai对话知识库": CANONICAL_AI_KB_PROJECT,
    "项目:ai对话知识库": CANONICAL_AI_KB_PROJECT,
    "项目-ai-kb": CANONICAL_AI_KB_PROJECT,
    "项目:ai-kb": CANONICAL_AI_KB_PROJECT,
    "未归类": CANONICAL_UNKNOWN_PROJECT,
    "项目-未归类": CANONICAL_UNKNOWN_PROJECT,
    "项目:未归类": CANONICAL_UNKNOWN_PROJECT,
    "投资策略": CANONICAL_INVESTMENT_PROJECT,
    "内容创作": CANONICAL_CONTENT_PROJECT,
    "content-creation": CANONICAL_CONTENT_PROJECT,
    "旅行规划": CANONICAL_TRAVEL_PROJECT,
    "travel-planning": CANONICAL_TRAVEL_PROJECT,
    "职业与收入": CANONICAL_CAREER_PROJECT,
    "career-income": CANONICAL_CAREER_PROJECT,
    "ai标注与评测": CANONICAL_AI_LABELING_PROJECT,
    "ai-labeling-evaluation": CANONICAL_AI_LABELING_PROJECT,
    "软件开发与工具": CANONICAL_SOFTWARE_PROJECT,
    "software-tools": CANONICAL_SOFTWARE_PROJECT,
}

TOPIC_ALIASES = {
    "ai-kb": "AI-KB项目",
    "ai-knowledge-base": "AI-KB项目",
    "ai-knowledgebase": "AI-KB项目",
    "cli": "CLI",
    "command-line": "CLI",
    "mac": "macOS",
    "mac-os": "macOS",
    "macos": "macOS",
    "cross-platform": "跨平台支持",
    "platform": "跨平台支持",
    "platform-support": "跨平台支持",
    "跨平台": "跨平台支持",
    "refactoring": "refactor",
    "test": "testing",
    "tests": "testing",
    "scheduled-tasks": "schedule",
    "代码重构": "refactor",
    "架构设计": "architecture",
    "数据格式": "data-pipeline",
    "修复时间戳字符串解析缺失时区导致比较错误": "bugfix",
    "添加secret-scan发现密钥时的桌面通知": "security",
    "调整test_evolve.py中的测试数据以可靠触发笔记拆分": "testing",
    "mac端路径处理尚未实现": "macOS",
    "project/ai-conversation-kb": "AI-KB项目",
}

AI_KB_SIGNALS = {
    "ai-kb",
    "ai_kb",
    "ai-kb项目",
    "ai-kb project",
    "ai-knowledge-base",
    "data_repo_path",
    "local_state_dir",
    "project-registry",
    "distill",
    "classify",
    "curate",
    "aggregate",
    "redact",
    "dedupe",
    "bootstrap",
    "config.local",
    "clean.py",
    "cli.py",
    "ruff",
    "mypy",
    "pytest",
    "evolve",
    "jsonl",
    "sourceadapter",
    "secret-scan",
    "dry_run",
    "redaction_map",
    "test_evolve",
    "note_from_payload",
    "state.sqlite",
    "mark_classified",
    "commit_paths",
    "frontmatter link",
    "claude-code jsonl",
    "claude消息",
    "claude 消息",
    "会话 jsonl",
    "macos 路径",
    "mac 路径",
    "mac端路径",
    "mac 端路径",
    "系统定时任务",
    "桌面通知",
    "知识库笔记",
    "用户入口",
    "简化cli",
}

AI_KB_TOPIC_SIGNALS = {
    "AI-KB项目",
    "CLI",
    "macOS",
    "跨平台支持",
    "bootstrap",
    "configuration",
    "pipeline",
    "security",
    "setup",
    "testing",
    "type-checking",
    "state",
    "schedule",
    "refactor",
    "note-evolution",
    "documentation",
    "code-review",
    "code-quality",
    "data-pipeline",
    "clean-pipeline",
    "Windows",
    "bugfix",
    "cowork",
    "dry-run",
    "feature",
    "git",
    "git-bash",
    "issue",
    "plugin",
    "python",
    "review",
    "scheduled-tasks",
    "zettelkasten",
    "代码重构",
    "架构设计",
    "数据格式",
}

INVESTMENT_SIGNALS = {
    "300ETF",
    "300etf",
    "ETF",
    "etf",
    "基金",
    "指数基金",
    "可转债",
    "股票",
    "持仓",
    "估值",
    "投资建议",
    "投资方向",
    "投资策略",
    "安全垫",
    "网格交易",
    "择时",
    "动量因子",
    "量化",
    "回测",
    "akshare",
    "市场估值",
    "market valuation",
    "valuation model",
    "portfolio",
    "期权",
    "期权策略",
    "Black-Scholes",
    "black-scholes",
    "BS model",
    "delta",
    "net delta",
    "covered call",
    "covered strangle",
    "cash-secured put",
    "bull trend",
    "风控",
}

CONTENT_CREATION_SIGNALS = {
    "短视频",
    "起号",
    "小红书",
    "抖音",
    "tiktok",
    "视频生成",
    "自动化视频",
    "热点新闻",
    "数字人",
    "音画同步",
    "自动发布",
    "剧本",
    "消费偏好",
    "内容创作",
}

TRAVEL_SIGNALS = {
    "旅行",
    "自驾",
    "行程",
    "游览",
    "住宿",
    "景点",
    "轻徒步",
    "深度游",
    "伦敦",
    "英国",
    "广西",
    "南宁",
}

CAREER_SIGNALS = {
    "兼职",
    "招聘",
    "职业",
    "外包",
    "就业",
    "副业",
}

AI_LABELING_SIGNALS = {
    "ai数据标注",
    "数据标注",
    "代码标注",
    "harness",
    "取领题目",
    "创建gitlab仓库",
    "gitlab仓库",
    "测试ai结果",
    "测试报告",
    "返修",
    "docker compose",
    "一键执行测试",
    "打包提交",
}

SOFTWARE_SIGNALS = {
    "gitlab",
    "docker compose",
    "api gateway",
    "代码审查",
    "代码质量",
    "测试报告",
    "自动化工作流",
}

TOOLING_SIGNALS = {
    "插件",
    "plugin",
    "plugin marketplace",
    "/plugin",
    "claude-mem",
    "插件市场",
    "mcp",
    "browser-harness",
}

CONCRETE_SIGNALS = {
    "问题",
    "现象",
    "情况",
    "事件",
    "需求",
    "方案",
    "设计",
    "工作流",
    "解决方案",
    "报错",
    "故障",
    "修复",
    "实现",
    "验证",
    "决策",
    "issue",
    "bug",
    "fix",
    "design",
    "architecture",
    "workflow",
    "solution",
    "decision",
}

CLOSURE_SIGNALS = {
    "原因",
    "结论",
    "方案",
    "步骤",
    "流程",
    "结果",
    "影响",
    "取舍",
    "修复",
    "实现",
    "验证",
    "决策",
    "落地",
    "root cause",
    "conclusion",
    "solution",
    "workflow",
    "result",
    "tradeoff",
    "fix",
    "implemented",
    "verified",
    "decision",
}


@dataclass(frozen=True)
class QualityDecision:
    keep_user_facing: bool
    reason: str


def alias_key(value: str) -> str:
    key = value.replace("[[", "").replace("]]", "")
    key = re.sub(r"^(项目|project)[:：-]\s*", "项目:", key, flags=re.IGNORECASE)
    key = key.casefold().strip()
    key = re.sub(r"[\s_]+", "-", key)
    key = re.sub(r"-+", "-", key)
    return key.strip("-")


def canonical_project(value: str | None) -> str:
    if not value:
        return CANONICAL_UNKNOWN_PROJECT
    clean = value.replace("[[", "").replace("]]", "").strip()
    direct = PROJECT_ALIASES.get(alias_key(clean))
    if direct:
        return direct
    path_segments = project_path_segments(clean)
    if path_segments:
        for segment in reversed(path_segments):
            aliased = PROJECT_ALIASES.get(alias_key(segment))
            if aliased:
                return aliased
        return CANONICAL_UNKNOWN_PROJECT
    return clean or CANONICAL_UNKNOWN_PROJECT


def project_path_segments(value: str) -> list[str]:
    raw = value.strip().strip("'\"")
    raw = re.sub(r"^file://", "", raw, flags=re.IGNORECASE)
    if not re.search(r"[\\/]", raw) and not re.match(r"^[A-Za-z]:", raw):
        return []
    parts = [part for part in re.split(r"[\\/]+", raw.rstrip("\\/")) if part]
    segments = [part for part in parts if not re.fullmatch(r"[A-Za-z]:", part)]
    if any(PROJECT_ALIASES.get(alias_key(segment)) for segment in segments):
        return segments
    if (
        raw.startswith(("/", "\\", "~"))
        or re.match(r"^[A-Za-z]:", raw)
        or raw.startswith(("./", "../", ".\\", "..\\"))
        or len(segments) >= 3
    ):
        return segments
    return []


def canonical_topic_key(value: str | None) -> str:
    if not value:
        return ""
    clean = value.replace("[[", "").replace("]]", "")
    clean = re.sub(r"^(项目|project)[:：-]\s*", "", clean, flags=re.IGNORECASE).strip()
    clean = re.sub(r"\s+", " ", clean)
    clean = clean.strip(" -_#")
    return TOPIC_ALIASES.get(alias_key(clean), clean[:80])


def infer_project(project: str | None, title: str, body: str, topic_key: str | None = None) -> str:
    canonical = canonical_project(project)
    text = f"{title}\n{topic_key or ''}\n{body}".casefold()
    focus_text = f"{title}\n{topic_key or ''}".casefold()
    topic = canonical_topic_key(topic_key or title)
    if _contains_any(text, TRAVEL_SIGNALS):
        return CANONICAL_TRAVEL_PROJECT
    if _contains_any(focus_text, CAREER_SIGNALS):
        return CANONICAL_CAREER_PROJECT
    if _contains_any(text, AI_LABELING_SIGNALS):
        return CANONICAL_AI_LABELING_PROJECT
    if _contains_any(text, INVESTMENT_SIGNALS):
        return CANONICAL_INVESTMENT_PROJECT
    if _contains_any(text, CONTENT_CREATION_SIGNALS):
        return CANONICAL_CONTENT_PROJECT
    if _contains_any(text, CAREER_SIGNALS):
        return CANONICAL_CAREER_PROJECT
    if _contains_any(text, TOOLING_SIGNALS):
        return CANONICAL_SOFTWARE_PROJECT
    if _contains_any(text, AI_KB_SIGNALS):
        return CANONICAL_AI_KB_PROJECT
    if canonical == CANONICAL_AI_KB_PROJECT and topic in AI_KB_TOPIC_SIGNALS:
        return CANONICAL_AI_KB_PROJECT
    if _contains_any(text, SOFTWARE_SIGNALS):
        return CANONICAL_SOFTWARE_PROJECT
    if canonical != CANONICAL_UNKNOWN_PROJECT:
        return canonical
    return canonical


def note_quality(post: frontmatter.Post, path: Path | None = None) -> QualityDecision:
    content_type = str(post.get("content-type") or "concept")
    title = str(post.get("title") or (path.stem if path else ""))
    body = post.content.strip()
    words = word_count(body)
    headings = len(re.findall(r"(?m)^#{2,6}\s+", body))
    if content_type == "topic":
        evidence = post.get("evidence-notes") or []
        evidence_count = len(evidence) if isinstance(evidence, list) else 1
        has_topic_sections = any(section in body for section in ("## 结论", "## 背景", "## 关键证据", "## 证据"))
        if evidence_count >= 2 and (has_topic_sections or words >= 220):
            return QualityDecision(True, "integrated topic with evidence")
        return QualityDecision(False, "topic lacks evidence closure")
    if words >= 500:
        return QualityDecision(True, "long standalone note")
    if headings >= 3 and words >= 220:
        return QualityDecision(True, "structured standalone note")
    text = f"{title}\n{body}".casefold()
    if (
        words >= 260
        and _contains_any(text, CONCRETE_SIGNALS)
        and _contains_any(text, CLOSURE_SIGNALS)
    ):
        return QualityDecision(True, "concrete discussion with closure")
    return QualityDecision(False, "atomic or low-context evidence")


def _contains_any(text: str, signals: set[str]) -> bool:
    return any(signal.casefold() in text for signal in signals)


def word_count(text: str) -> int:
    ascii_words = re.findall(r"[A-Za-z0-9_]+", text)
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", text)
    return len(ascii_words) + len(cjk_chars)


def list_value(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]
