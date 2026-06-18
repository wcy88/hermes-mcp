"""v2.3 reflect_unreflected_nudge：未反思会话扫描。

每 12 小时跑一次，扫描 audit_log 中「有 retain 但无 reflect」的项目。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict


def reflect_unreflected_nudge(manager) -> Dict[str, Any]:
    """未反思会话扫描（每 12 小时）"""
    try:
        since = (datetime.now() - timedelta(days=7)).isoformat()
        # 找有 retain 的 project 但 reflections 表无新条目的
        retain_rows = manager.meta.query(
            "SELECT DISTINCT project_id, COUNT(*) AS cnt FROM audit_log "
            "WHERE event = 'retain' AND created_at > ? GROUP BY project_id",
            (since,),
        )
        unreflected = []
        for r in retain_rows:
            pid = r["project_id"]
            refl = manager.meta.query_one(
                "SELECT COUNT(*) AS c FROM reflections WHERE project_id = ? AND created_at > ?",
                (pid, since),
            )
            refl_count = refl.get("c", 0) if refl else 0
            if r["cnt"] >= 5 and refl_count == 0:
                unreflected.append({
                    "project_id": pid,
                    "retain_count": r["cnt"],
                    "reflection_count": refl_count,
                })

        try:
            from ...utils.audit import audit
            audit.log("nudge_reflect_unreflected", "global", payload={
                "unreflected_count": len(unreflected),
                "nudge": "reflect_unreflected_nudge",
            })
        except Exception:
            pass
        return {
            "nudge": "reflect_unreflected_nudge",
            "unreflected": unreflected,
            "status": "ok",
        }
    except Exception as e:
        return {"nudge": "reflect_unreflected_nudge", "status": "error", "error": str(e)}
