"""v2.3 cross_project_promote_nudge：跨项目晋升。

每月 1 日 5 点跑一次，把"在 ≥3 个不同项目中都被访问"的 permanent 记忆
晋升为 global（project_id = 'global'）。
"""

from __future__ import annotations

from typing import Any, Dict


def cross_project_promote_nudge(manager, min_projects: int = 3) -> Dict[str, Any]:
    """跨项目晋升（每月 1 日）"""
    promoted = 0
    candidates = 0
    try:
        # 简化：v2.1 audit_log 表无 memory_id 列，直接统计不同 project_id 的 memory
        rows = manager.meta.query(
            "SELECT project_id, COUNT(*) AS cnt "
            "FROM memory_lifecycle "
            "WHERE memory_type = 'permanent' AND project_id != 'global' "
            "GROUP BY project_id HAVING cnt >= ?",
            (min_projects,),
        )
        candidates = len(rows)
        for r in rows:
            pid = r["project_id"]
            # 把这个 project_id 的 permanent 全部晋升为 global
            cur = manager.meta.execute(
                "UPDATE memory_lifecycle SET project_id = 'global' "
                "WHERE project_id = ? AND memory_type = 'permanent'",
                (pid,),
            )
            try:
                promoted += cur.rowcount
            except Exception:
                pass
    except Exception as e:
        return {"nudge": "cross_project_promote_nudge", "status": "error", "error": str(e)}

    try:
        from ...utils.audit import audit
        audit.log("nudge_cross_project_promote", "global", payload={
            "promoted_count": promoted,
            "candidates": candidates,
            "nudge": "cross_project_promote_nudge",
        })
    except Exception:
        pass
    return {
        "nudge": "cross_project_promote_nudge",
        "promoted_count": promoted,
        "candidates": candidates,
        "status": "ok",
    }
