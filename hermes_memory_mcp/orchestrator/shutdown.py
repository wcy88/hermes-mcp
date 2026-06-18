"""会话结束总结：长会话结束时自动做章节摘要 + 关键决策抽取。

新 MCP tool: summarize_session
- 纯本地规则引擎（不依赖外部 LLM）
- 抽取：关键决策、用户偏好、Bug 教训、跨会话引用
- 调 reflect_on_content 固化为 permanent 记忆
"""

import json
import re
from typing import Any, Dict, List


DECISION_RE = re.compile(
    r"(我们决定.*?|选用 .*?因为.*?|根本原因是.*?|定下来用.*?|"
    r"切换到.*?|改用.*?方案|敲定.*?|不可逆.*?)",
    re.MULTILINE,
)
PREFERENCE_RE = re.compile(
    r"(我更喜欢.*?|以后都.*?|不要再.*?|我倾向.*?|默认用.*?|"
    r"禁用.*?|统一用.*?|我习惯.*?)",
    re.MULTILINE,
)
BUG_LESSON_RE = re.compile(
    r"(bug.*?修好|教训.*?是|下次.*?应该|注意.*?不要|踩坑.*?了)",
    re.MULTILINE | re.IGNORECASE,
)


def _extract_user_messages(messages: List[Any]) -> List[str]:
    """从 messages 中抽取用户消息文本。

    支持 messages 是：
    - List[str]（纯文本）
    - List[Dict]，其中 {"role": "user"|"assistant", "content": "..."}
    """
    out: List[str] = []
    for m in messages:
        if isinstance(m, str):
            out.append(m)
        elif isinstance(m, dict):
            role = m.get("role", "user")
            if role in ("user", "human"):
                content = m.get("content", "")
                if isinstance(content, str):
                    out.append(content)
    return out


def _extract_decisions(text: str) -> List[str]:
    return [m.group(1).strip() for m in DECISION_RE.finditer(text)]


def _extract_preferences(text: str) -> List[str]:
    return [m.group(1).strip() for m in PREFERENCE_RE.finditer(text)]


def _extract_lessons(text: str) -> List[str]:
    return [m.group(1).strip() for m in BUG_LESSON_RE.finditer(text)]


def summarize_session(
    manager,
    messages: List[Any],
    project_id: str = "default",
    auto_reflect: bool = True,
) -> Dict[str, Any]:
    """会话结束总结。

    Args:
        manager: MemoryManager 实例
        messages: 会话消息列表（str 或 dict）
        project_id: 项目标识
        auto_reflect: 是否自动调用 reflect_on_content 固化

    Returns:
        {
            "summary": "...",
            "decisions": [...],
            "preferences": [...],
            "lessons": [...],
            "reflection_id": str | None,
            "stored": bool,
        }
    """
    from ..utils.audit import audit

    user_messages = _extract_user_messages(messages)
    full_text = "\n".join(user_messages)

    decisions = _extract_decisions(full_text)
    preferences = _extract_preferences(full_text)
    lessons = _extract_lessons(full_text)

    # 章节摘要（取最近 3 轮用户消息 + 关键词）
    chapter_summary = ""
    if user_messages:
        last_msgs = user_messages[-3:]
        chapter_summary = " | ".join(m[:80] for m in last_msgs)

    summary_text = (
        f"[自动会话总结] 项目: {project_id}\n"
        f"消息条数: {len(user_messages)}\n"
        f"关键决策 ({len(decisions)}): {'; '.join(decisions[:5]) or '无'}\n"
        f"用户偏好 ({len(preferences)}): {'; '.join(preferences[:5]) or '无'}\n"
        f"Bug 教训 ({len(lessons)}): {'; '.join(lessons[:5]) or '无'}\n"
        f"最后 3 轮: {chapter_summary}"
    )

    reflection_id = None
    stored = False
    if auto_reflect and (decisions or preferences or lessons):
        result = manager.reflect(
            content=summary_text,
            project_id=project_id,
        )
        reflection_id = result.get("reflection_id")
        stored = True

    audit.log(
        "summarize_session",
        project_id,
        payload={
            "message_count": len(user_messages),
            "decisions": len(decisions),
            "preferences": len(preferences),
            "lessons": len(lessons),
            "auto_reflect": auto_reflect,
        },
        result={"reflection_id": reflection_id, "stored": stored},
    )

    return {
        "summary": summary_text,
        "decisions": decisions,
        "preferences": preferences,
        "lessons": lessons,
        "message_count": len(user_messages),
        "reflection_id": reflection_id,
        "stored": stored,
    }
