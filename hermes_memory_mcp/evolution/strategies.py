"""进化策略：3 个内置 + 注册表。"""

from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional


# 策略签名: (metric, target, scope, metadata_store, memory_manager) -> Dict


def _recent_avg(meta, metric: str, scope: str, days: int = 7) -> float:
    rows = meta.query(
        "SELECT metric_value FROM evolution_stats "
        "WHERE metric_name = ? AND scope = ? AND recorded_at > ? "
        "ORDER BY recorded_at DESC LIMIT 20",
        (metric, scope, (datetime.now() - timedelta(days=days)).isoformat()),
    )
    if not rows:
        return 0.5
    return sum(r["metric_value"] for r in rows) / len(rows)


def _memory_overview(meta, scope: str) -> tuple:
    row = meta.query_one(
        "SELECT COUNT(*) as cnt, AVG(access_count) as avg_use "
        "FROM memory_lifecycle WHERE project_id = ?",
        (scope,),
    )
    return (row.get("cnt") or 0) if row else 0, (row.get("avg_use") or 0) if row else 0


def strategy_retrieval_relevance(metric: str, target: float, scope: str, meta, mgr) -> Dict[str, Any]:
    current = _recent_avg(meta, "retrieval_relevance", scope)
    actions: List[str] = []
    params: Dict[str, Any] = {}
    if current < target:
        actions.append("检索精度不足，提升知识图谱关联深度与 embedding 阈值")
        params["retrieval.kg_depth"] = 3
        params["retrieval.similarity_threshold"] = 0.6
    else:
        actions.append("检索精度达标，保持当前策略")
        params["retrieval.kg_depth"] = 2
        params["retrieval.similarity_threshold"] = 0.5
    return {
        "metric": metric,
        "current_avg": round(current, 4),
        "target": target,
        "actions": actions,
        "params": params,
    }


def strategy_storage_efficiency(metric: str, target: float, scope: str, meta, mgr) -> Dict[str, Any]:
    total, avg_use = _memory_overview(meta, scope)
    low = meta.query_one(
        "SELECT COUNT(*) as cnt FROM memory_lifecycle "
        "WHERE memory_type IN ('temporary', 'short_term') "
        "AND access_count < 2 AND created_at < ? AND project_id = ?",
        ((datetime.now() - timedelta(days=7)).isoformat(), scope),
    )
    low_cnt = (low.get("cnt") or 0) if low else 0
    actions: List[str] = []
    params: Dict[str, Any] = {}
    if low_cnt > max(1, (total or 1)) * 0.3:
        cleaned = mgr.clean_expired(scope) if mgr else 0
        actions.append(f"存储效率低，已清理 {cleaned} 条低价值记忆")
        params["evolution.lifecycle_multiplier"] = 0.8
    else:
        actions.append("存储效率良好")
        params["evolution.lifecycle_multiplier"] = 1.0
    return {
        "metric": metric,
        "current_avg": round(low_cnt / max(1, (total or 1)), 4),
        "target": target,
        "total_memories": total or 0,
        "low_usage_count": low_cnt,
        "actions": actions,
        "params": params,
    }


def strategy_learning_efficiency(metric: str, target: float, scope: str, meta, mgr) -> Dict[str, Any]:
    row = meta.query_one(
        "SELECT COUNT(*) as cnt FROM reflections "
        "WHERE project_id = ? AND created_at > ?",
        (scope, (datetime.now() - timedelta(days=30)).isoformat()),
    )
    cnt = (row.get("cnt") or 0) if row else 0
    actions: List[str] = []
    params: Dict[str, Any] = {}
    if cnt < 5:
        actions.append("反思频率低，缩短反思触发间隔以加速知识沉淀")
        params["evolution.reflection_interval_hours"] = 12
    else:
        actions.append("学习闭环运转正常，知识沉淀速度良好")
        params["evolution.reflection_interval_hours"] = 24
    return {
        "metric": metric,
        "current_avg": round(min(cnt / 10.0, 1.0), 4),
        "target": target,
        "reflection_count_30d": cnt,
        "actions": actions,
        "params": params,
    }


# 策略注册表
STRATEGY_REGISTRY: Dict[str, Callable] = {
    "retrieval_relevance": strategy_retrieval_relevance,
    "storage_efficiency": strategy_storage_efficiency,
    "learning_efficiency": strategy_learning_efficiency,
}


def list_strategies() -> List[str]:
    return list(STRATEGY_REGISTRY.keys())
