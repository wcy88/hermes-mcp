"""五级记忆生命周期：分类 + 时长计算 + 过期判断。"""

from datetime import datetime, timedelta
from typing import List, Optional

from ..utils.config import config


MEMORY_TYPES: List[str] = ["temporary", "short_term", "medium_term", "long_term", "permanent"]


class Lifecycle:
    """五级记忆生命周期管理。"""

    DEFAULT_HOURS = {
        "temporary": 1,
        "short_term": 24,
        "medium_term": 30 * 24,
        "long_term": 365 * 24,
        "permanent": None,
    }

    CLASSIFY_KEYWORDS = {
        "permanent": ["architecture", "design pattern", "framework", "系统架构",
                      "设计方案", "核心算法", "critical", "permanent", "foundation",
                      "核心", "永久", "架构", "决策", "反思", "reflection"],
        "long_term": [],
        "medium_term": ["task", "procedure", "workflow", "任务流程", "操作步骤", "接口约定"],
    }

    def __init__(self):
        self.hours_map = dict(self.DEFAULT_HOURS)
        user_map = config.get("lifecycle_hours") or {}
        for k, v in user_map.items():
            if k in self.hours_map:
                self.hours_map[k] = v

    def classify(self, content: str, tags: List[str]) -> str:
        """自动分类记忆类型。"""
        tags_lower = [t.lower() for t in (tags or [])]
        for kw in self.CLASSIFY_KEYWORDS["permanent"]:
            if kw.lower() in tags_lower or kw.lower() in content.lower():
                return "permanent"

        content_len = len(content)
        content_lower = content.lower()

        if content_len > 800 or any(k in content_lower for k in self.CLASSIFY_KEYWORDS["permanent"][6:11]):
            return "long_term"
        if content_len > 300 or any(k in content_lower for k in self.CLASSIFY_KEYWORDS["medium_term"]):
            return "medium_term"
        if content_len > 50:
            return "short_term"
        return "temporary"

    def expiration_for(self, memory_type: str, base_time: Optional[datetime] = None) -> Optional[str]:
        """计算到期时间，permanent 返回 None。"""
        base = base_time or datetime.now()
        hours = self.hours_map.get(memory_type)
        if hours is None:
            return None
        return (base + timedelta(hours=hours)).isoformat()

    def is_expired(self, expiration_date: Optional[str]) -> bool:
        if not expiration_date:
            return False
        try:
            return datetime.fromisoformat(expiration_date) < datetime.now()
        except Exception:
            return False
