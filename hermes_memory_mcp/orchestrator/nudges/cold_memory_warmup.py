"""v2.3 cold_memory_warmup_nudge：预热 long_term 记忆。

每周日 4 点跑一次，扫描 long_term 记忆（按 importance_score 排序），
把前 N 条加入 startup_recall 的预热缓存。
"""

from __future__ import annotations

from typing import Any, Dict


def cold_memory_warmup_nudge(manager, top_n: int = 20) -> Dict[str, Any]:
    """冷记忆预热（每周日）"""
    try:
        rows = manager.meta.query(
            "SELECT id, memory_type, summary, headline, importance_score "
            "FROM memory_lifecycle WHERE memory_type = 'long_term' "
            "ORDER BY importance_score DESC LIMIT ?",
            (top_n,),
        )
        preheated = [dict(r) for r in rows]

        # 写到 system_prompt_snapshots 表（warmup 标记）
        try:
            from datetime import datetime
            manager.meta.execute(
                "INSERT OR REPLACE INTO system_prompt_snapshots "
                "(session_id, stable_hash, stable_content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    "warmup_cache",
                    f"warmup_{len(preheated)}",
                    "[warmup] " + " | ".join(r.get("headline") or r.get("summary", "")[:30] for r in preheated[:5]),
                    datetime.now().isoformat(),
                    datetime.now().isoformat(),
                ),
            )
        except Exception:
            pass

        try:
            from ...utils.audit import audit
            audit.log("nudge_cold_memory_warmup", "global", payload={
                "preheated_count": len(preheated),
                "nudge": "cold_memory_warmup_nudge",
            })
        except Exception:
            pass
        return {
            "nudge": "cold_memory_warmup_nudge",
            "preheated_count": len(preheated),
            "status": "ok",
        }
    except Exception as e:
        return {"nudge": "cold_memory_warmup_nudge", "status": "error", "error": str(e)}
