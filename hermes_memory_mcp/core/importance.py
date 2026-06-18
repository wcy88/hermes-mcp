"""记忆重要性评分 + Ebbinghaus 遗忘曲线动态衰减。"""

import math
from datetime import datetime
from typing import Iterable, List

from ..utils.config import config


class ImportanceScorer:
    """为每条记忆打分，初始分数 + 时间衰减。"""

    def __init__(self):
        cfg = config.get("importance") or {}
        self.decay_rate: float = float(cfg.get("decay_rate", 0.01))
        self.boost_per_access: float = float(cfg.get("boost_per_access", 0.02))
        self.tag_weights: dict = dict(cfg.get("tag_weights") or {})

    def initial_score(
        self,
        content: str,
        tags: Iterable[str],
        memory_type: str,
    ) -> float:
        """计算初始重要性 [0, 1]。

        因素:
        - 记忆类型（permanent 最高）
        - 内容长度（适度加分）
        - 标签权重
        """
        score = 0.5  # 基础
        if memory_type == "permanent":
            score = 0.95
        elif memory_type == "long_term":
            score = 0.8
        elif memory_type == "medium_term":
            score = 0.6
        elif memory_type == "short_term":
            score = 0.4
        else:  # temporary
            score = 0.2

        # 长度因子：> 200 字 +0.05，> 1000 字 +0.1（封顶 1.0）
        if len(content) > 200:
            score += 0.05
        if len(content) > 1000:
            score += 0.1

        # 标签权重
        tag_bonus = 0.0
        for t in tags or []:
            tag_bonus += self.tag_weights.get(t, self.tag_weights.get(t.lower(), 0.0))
        score += min(tag_bonus, 0.3)

        return max(0.0, min(1.0, score))

    def current_score(
        self,
        initial: float,
        created_at: str,
        access_count: int = 0,
        now: datetime = None,
    ) -> float:
        """当前分数：initial × Ebbinghaus 衰减 × 访问加成。"""
        try:
            t0 = datetime.fromisoformat(created_at)
        except Exception:
            return initial
        now = now or datetime.now()
        elapsed_h = max(0.0, (now - t0).total_seconds() / 3600.0)

        decay = math.exp(-self.decay_rate * elapsed_h)
        access_boost = min(0.3, access_count * self.boost_per_access)

        score = initial * decay + access_boost
        return max(0.0, min(1.0, score))
