"""进化引擎：根据指标选择策略，执行并落库。"""

import json
from datetime import datetime
from typing import Any, Dict, Optional

from ..storage.metadata_store import MetadataStore
from ..utils.config import config
from .strategies import STRATEGY_REGISTRY, list_strategies


class EvolutionEngine:
    """多指标进化引擎。"""

    def __init__(self, metadata_store: MetadataStore):
        self.meta = metadata_store
        self._init_strategy_table()

    def _init_strategy_table(self) -> None:
        # 表已在 metadata_store 创建；这里写入默认策略
        defaults = {
            "retrieval_relevance": {
                "retrieval.kg_depth": 2,
                "retrieval.similarity_threshold": 0.5,
            },
            "storage_efficiency": {
                "evolution.lifecycle_multiplier": 1.0,
            },
            "learning_efficiency": {
                "evolution.reflection_interval_hours": 24,
            },
        }
        now = datetime.now().isoformat()
        for name, params in defaults.items():
            existing = self.meta.query_one(
                "SELECT name FROM evolution_strategies WHERE name = ?", (name,)
            )
            if not existing:
                self.meta.execute(
                    "INSERT INTO evolution_strategies (name, params, updated_at) VALUES (?, ?, ?)",
                    (name, json.dumps(params, ensure_ascii=False), now),
                )

    def run(
        self,
        metric: str,
        target: float = 0.8,
        scope: str = "global",
        memory_manager=None,
    ) -> Dict[str, Any]:
        """执行一次进化。"""
        if metric not in STRATEGY_REGISTRY:
            return {
                "metric": metric,
                "status": "error",
                "error": f"未知指标。可用: {list_strategies()}",
            }

        # 加载已保存参数覆盖默认值
        saved = self.get_strategy(metric)
        if saved.get("params"):
            for k, v in saved["params"].items():
                config.set(k, v)

        result = STRATEGY_REGISTRY[metric](metric, target, scope, self.meta, memory_manager)

        # 落库
        self.meta.execute(
            "INSERT INTO evolution_stats (metric_name, metric_value, recorded_at, scope) "
            "VALUES (?, ?, ?, ?)",
            (f"evolution_{metric}", result.get("current_avg", 0.0),
             datetime.now().isoformat(), scope),
        )

        # 持久化策略参数
        if result.get("params"):
            self._persist_strategy_params(metric, result["params"])

        total, avg_use = self._memory_overview(scope)
        return {
            "metric": metric,
            "current_avg": result.get("current_avg", 0.0),
            "target": target,
            "scope": scope,
            "total_memories": total,
            "avg_usage": round(avg_use, 2),
            "optimization_actions": result.get("actions", []),
            "parameter_changes": result.get("params", {}),
            "status": "evolved",
        }

    def update_strategy(self, name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if name not in STRATEGY_REGISTRY:
            return {"status": "error", "error": f"未知策略: {name}"}
        self._persist_strategy_params(name, params)
        return {"name": name, "params": params, "status": "updated"}

    def get_strategy(self, name: str) -> Dict[str, Any]:
        row = self.meta.query_one(
            "SELECT params FROM evolution_strategies WHERE name = ?", (name,)
        )
        if not row:
            return {"name": name, "params": {}}
        try:
            params = json.loads(row.get("params") or "{}")
        except Exception:
            params = {}
        return {"name": name, "params": params}

    def get_strategy_history(self, name: str, limit: int = 20) -> list:
        return self.meta.query(
            "SELECT metric_value, recorded_at, scope FROM evolution_stats "
            "WHERE metric_name = ? ORDER BY id DESC LIMIT ?",
            (f"evolution_{name}", limit),
        )

    # ---------- 内部 ----------
    def _persist_strategy_params(self, name: str, params: Dict[str, Any]) -> None:
        existing = self.get_strategy(name)
        merged = {**(existing.get("params") or {}), **params}
        self.meta.execute(
            "INSERT OR REPLACE INTO evolution_strategies (name, params, updated_at) VALUES (?, ?, ?)",
            (name, json.dumps(merged, ensure_ascii=False), datetime.now().isoformat()),
        )

    def _memory_overview(self, scope: str) -> tuple:
        row = self.meta.query_one(
            "SELECT COUNT(*) as cnt, AVG(access_count) as avg_use "
            "FROM memory_lifecycle WHERE project_id = ?",
            (scope,),
        )
        if not row:
            return 0, 0
        return (row.get("cnt") or 0), (row.get("avg_use") or 0)
