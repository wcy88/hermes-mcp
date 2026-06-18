"""v2.3 clean_expired_nudge：清理过期记忆。

每 6 小时跑一次，删除 memory_lifecycle 中 expiration_date < now 的条目。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict


def clean_expired_nudge(manager) -> Dict[str, Any]:
    """清理过期记忆（每 6 小时）"""
    now = datetime.now().isoformat()
    try:
        # 找出过期
        expired = manager.meta.query(
            "SELECT id, memory_type, expiration_date FROM memory_lifecycle "
            "WHERE expiration_date IS NOT NULL AND expiration_date < ? AND memory_type != 'permanent'",
            (now,),
        )
        count = len(expired)
        if count > 0:
            ids = [r["id"] for r in expired]
            placeholders = ",".join("?" * len(ids))
            manager.meta.execute(
                f"DELETE FROM memory_lifecycle WHERE id IN ({placeholders})",
                tuple(ids),
            )
            # 也从向量库删
            try:
                manager.vec.delete(ids)
            except Exception:
                pass
        try:
            from ...utils.audit import audit
            audit.log("nudge_clean_expired", "global", payload={
                "deleted_count": count,
                "nudge": "clean_expired_nudge",
            })
        except Exception:
            pass
        return {"nudge": "clean_expired_nudge", "deleted_count": count, "status": "ok"}
    except Exception as e:
        return {"nudge": "clean_expired_nudge", "status": "error", "error": str(e)}
