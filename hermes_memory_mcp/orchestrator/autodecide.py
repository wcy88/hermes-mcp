"""自动决策模块：根据触发词自动保留重要内容。

新 MCP tool: auto_retain_if_important
- 与 retain_memory 的区别：在 audit_log 中标记 auto=true
- 用于「用户没说'请记住'但模型识别为重要」的场景
- 触发词见 SKILL.md 规则 1/5（决策 / 偏好）
"""

import json
import re
from typing import Any, Dict, List, Optional


# 触发词正则（与 SKILL.md 中保持一致）
DECISION_PATTERNS = [
    r"我们决定.*",
    r"选用 .* 因为.*",
    r"根本原因是.*",
    r"方案 .* 改成 .*",
    r"定下来用.*",
    r"切换到.*",
    r"替代为.*",
    r"改用.* 方案",
    r"不可逆.*",
    r"敲定.*",
]

PREFERENCE_PATTERNS = [
    r"我更喜欢.*",
    r"以后都.*",
    r"不要再.*",
    r"我倾向.*",
    r"默认用.*",
    r"禁用.*",
    r"统一用.*",
    r"习惯.*",
    r"我习惯.*",
    r"以后都改.*",
]


def _match_any(patterns: List[str], text: str) -> Optional[str]:
    """返回第一个命中的正则模式，没有命中则 None。"""
    for p in patterns:
        m = re.search(p, text)
        if m:
            return p
    return None


def is_important(content: str) -> Dict[str, Any]:
    """判断内容是否重要（关键决策 / 用户偏好）。

    Returns:
        {
            "important": bool,
            "category": "decision" | "preference" | None,
            "matched_pattern": str | None,
        }
    """
    p = _match_any(DECISION_PATTERNS, content)
    if p:
        return {"important": True, "category": "decision", "matched_pattern": p}
    p = _match_any(PREFERENCE_PATTERNS, content)
    if p:
        return {"important": True, "category": "preference", "matched_pattern": p}
    return {"important": False, "category": None, "matched_pattern": None}


def auto_retain_if_important(
    manager,
    content: str,
    project_id: str = "default",
    source: str = "assistant",
    tags: Optional[List[str]] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """自动保留重要内容到记忆系统。

    Args:
        manager: MemoryManager 实例
        content: 待保存内容
        project_id: 项目标识
        source: 来源标记（user / assistant / orchestrator）
        tags: 额外标签
        force: 是否强制写入（不进行重要性判断）

    Returns:
        {
            "stored": bool,
            "memory_id": str | None,
            "category": "decision" | "preference" | None,
            "matched_pattern": str | None,
            "reason": str,
        }
    """
    judge = is_important(content)
    if not judge["important"] and not force:
        return {
            "stored": False,
            "memory_id": None,
            "category": None,
            "matched_pattern": None,
            "reason": "未命中重要触发词，未写入",
        }

    # 偏好写入 permanent + 特殊 tag
    final_tags = list(tags or [])
    if judge["category"] == "preference":
        final_tags = list(dict.fromkeys(["user-preference", "auto-learn"] + final_tags))
        memory_type = "permanent"
    elif judge["category"] == "decision":
        final_tags = list(dict.fromkeys(["auto-decision", "decision"] + final_tags))
        memory_type = "long_term"
    else:
        final_tags = list(dict.fromkeys(["auto-captured"] + final_tags))
        memory_type = "long_term"

    # 实际写入
    result = manager.retain(
        content=content,
        tags=final_tags,
        project_id=project_id,
        memory_type=memory_type,
        force_type=True,
        source=source,
    )

    # 在 audit_log 中追加 auto=true 标记
    from ..utils.audit import audit

    audit.log(
        "auto_retain",
        project_id,
        payload={
            "auto": True,
            "category": judge["category"],
            "matched_pattern": judge["matched_pattern"],
            "memory_id": result.get("memory_id"),
            "source": source,
            "tags": final_tags,
        },
        result={"status": result.get("status", "retained")},
    )

    return {
        "stored": True,
        "memory_id": result.get("memory_id"),
        "category": judge["category"],
        "matched_pattern": judge["matched_pattern"],
        "memory_type": memory_type,
        "tags": final_tags,
        "reason": f"自动捕获（{judge['category']}）",
    }
