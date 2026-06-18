"""v2.2 P0-3 on_pre_compress 钩子。

借鉴：Letta `summarize_messages_inplace`（letta/agent.py:1107-1187）+ Hermes MEMORY_GUIDANCE。

触发条件：上下文 token 数 ≥ max_tokens × threshold（默认 0.8）。
捕获内容：扫描待压缩文本中的「关键决策」+「根本原因」+「教训」+「决定」
调 `auto_retain_if_important` 写入 permanent 记忆。

另含 7-day rule（借鉴 Hermes MEMORY_GUIDANCE）：
- "今天/明天/本周/刚才/最近" 等时效性关键词
- 命中则降级为 medium_term（避免永久记忆被过期信息污染）
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


# on_pre_compress 关键信息捕获正则
DECISION_RE = re.compile(
    r"(我们决定.*?[。.!?]|选用 .*?因为.*?[。.!?]|根本原因是.*?[。.!?]|"
    r"定下来用.*?[。.!?]|切换到.*?[。.!?]|敲定.*?[。.!?]|"
    r"不可逆.*?[。.!?])",
    re.MULTILINE,
)
ROOT_CAUSE_RE = re.compile(
    r"(根本原因|症结所在|底层原因|核心问题|根因是)",
    re.MULTILINE,
)
LESSON_RE = re.compile(
    r"(教训.*?[。.!?]|注意.*?不要|踩坑.*?了|下次.*?应该)",
    re.MULTILINE | re.IGNORECASE,
)


# 7-day rule 时效性关键词
STALE_KEYWORDS_ZH = [
    "今天", "明天", "后天", "昨晚", "今早", "今晚", "今晨",
    "刚才", "刚刚", "现在", "此刻", "此时",
    "本周", "这周", "本周内", "本周晚些时候",
    "本月", "这个月",
    "下周", "下个月", "下季度",
    "上次", "上一次",
    "PR #", "issue #", "commit ",
    "会议刚", "刚结束", "刚开完",
]
STALE_KEYWORDS_EN = [
    "today", "tomorrow", "yesterday",
    "just now", "right now", "currently",
    "this week", "this month", "this quarter",
    "next week", "next month", "next quarter",
    "last time", "last week", "last month",
    "phase \\d+ done", "milestone \\d+",
]
STALE_RE = re.compile(
    "|".join(re.escape(k) for k in STALE_KEYWORDS_ZH) + "|" +
    "|".join(STALE_KEYWORDS_EN),
    re.IGNORECASE,
)


def should_trigger_pre_compress(
    current_tokens: int,
    max_tokens: int,
    threshold: float = 0.8,
) -> Tuple[bool, float]:
    """检查是否应触发 pre_compress。

    Args:
        current_tokens: 当前上下文 token 数
        max_tokens: 上下文窗口上限
        threshold: 触发阈值（默认 0.8）

    Returns:
        (should, usage_ratio)
    """
    if max_tokens <= 0:
        return False, 0.0
    ratio = current_tokens / max_tokens
    return ratio >= threshold, ratio


def apply_seven_day_rule(content: str, requested_type: str = "permanent") -> Dict[str, Any]:
    """7-day rule 过滤：时效性内容降级到 medium_term。

    Args:
        content: 待写入内容
        requested_type: 调用方请求的记忆类型

    Returns:
        {
            "downgraded": bool,
            "memory_type": str,
            "matched_keyword": str | None,
            "reason": str,
        }
    """
    m = STALE_RE.search(content)
    if m:
        return {
            "downgraded": True,
            "memory_type": "medium_term",
            "matched_keyword": m.group(0),
            "reason": f"7-day rule 命中时效性关键词「{m.group(0)}」，"
                      "降级为 medium_term 避免过期信息污染 permanent",
        }
    return {
        "downgraded": False,
        "memory_type": requested_type,
        "matched_keyword": None,
        "reason": "无时效性关键词",
    }


class PreCompressHook:
    """上下文压缩前自动捕获关键信息。

    用法：
        hook = PreCompressHook(memory_manager)
        should, ratio = should_trigger_pre_compress(8000, 10000, 0.8)
        if should:
            captured = hook.scan_text(long_text)
            for c in captured:
                manager.auto_retain_if_important(content=c, ...)
    """

    # 决策/原因/教训等模式（与 hermes-auto-orchestrator/SKILL.md 规则 1/5 保持一致）
    KEY_PATTERNS = [
        re.compile(r"我们决定.*?[。.!?]"),
        re.compile(r"选用 .*?因为.*?[。.!?]"),
        re.compile(r"根本原因.*?[。.!?]?"),
        re.compile(r"定下来用.*?[。.!?]"),
        re.compile(r"切换到.*?[。.!?]"),
        re.compile(r"敲定.*?[。.!?]"),
        re.compile(r"不可逆.*?[。.!?]"),
        re.compile(r"教训.*?[。.!?]"),
        re.compile(r"注意.*?不要.*?[。.!?]"),
        re.compile(r"踩坑.*?[。.!?]"),
        re.compile(r"下次.*?应该.*?[。.!?]"),
    ]

    def __init__(self, memory_manager=None) -> None:
        self.mgr = memory_manager

    def scan_text(self, text: str, max_captures: int = 5) -> List[str]:
        """扫描长文本，捕获关键决策/原因/教训片段。

        Args:
            text: 待扫描文本（通常是要被压缩的对话历史）
            max_captures: 最多捕获条数

        Returns:
            关键信息片段列表
        """
        if not text:
            return []

        captured: List[str] = []
        seen: set = set()
        for pattern in self.KEY_PATTERNS:
            for m in pattern.finditer(text):
                snippet = m.group(0).strip()
                if snippet and snippet not in seen and len(snippet) <= 300:
                    seen.add(snippet)
                    captured.append(snippet)
                    if len(captured) >= max_captures:
                        return captured
        return captured

    def trigger(
        self,
        context_text: str,
        current_tokens: int,
        max_tokens: int,
        threshold: float = 0.8,
        project_id: str = "default",
        auto_retain: bool = True,
    ) -> Dict[str, Any]:
        """统一入口：检查 + 扫描 + 自动 retain。

        Args:
            context_text: 待压缩的上下文文本
            current_tokens: 当前 token 数
            max_tokens: 窗口上限
            threshold: 触发阈值
            project_id: 项目 id
            auto_retain: 是否自动调 auto_retain_if_important

        Returns:
            {
                "triggered": bool,
                "usage_ratio": float,
                "captured": [str, ...],
                "retained_count": int,
            }
        """
        should, ratio = should_trigger_pre_compress(current_tokens, max_tokens, threshold)
        if not should:
            return {
                "triggered": False,
                "usage_ratio": round(ratio, 4),
                "captured": [],
                "retained_count": 0,
            }

        captured = self.scan_text(context_text)
        retained = 0
        if auto_retain and captured and self.mgr is not None:
            try:
                from .autodecide import auto_retain_if_important

                for snippet in captured:
                    result = auto_retain_if_important(
                        manager=self.mgr,
                        content=snippet,
                        project_id=project_id,
                        source="pre_compress_hook",
                        tags=["pre-compress", "auto-captured"],
                        force=False,
                    )
                    if result.get("stored"):
                        retained += 1
            except Exception:
                # 失败不应阻塞
                pass

        # 审计
        try:
            from ..utils.audit import audit

            audit.log(
                "pre_compress_triggered",
                project_id,
                payload={
                    "usage_ratio": round(ratio, 4),
                    "captured_count": len(captured),
                    "retained_count": retained,
                },
            )
        except Exception:
            pass

        return {
            "triggered": True,
            "usage_ratio": round(ratio, 4),
            "captured": captured,
            "retained_count": retained,
        }
