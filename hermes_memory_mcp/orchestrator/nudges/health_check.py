"""v2.3 health_check_nudge：向量库健康检查。

每小时跑一次，调用 vector_health_check，异常时写 audit_log 告警。
"""

from __future__ import annotations

from typing import Any, Dict


def health_check_nudge(manager) -> Dict[str, Any]:
    """健康检查（每小时）"""
    try:
        health = manager.vec.health_check(meta_store=manager.meta)
        chroma_ok = health.get("chroma") == "ok"
        sqlite_ok = health.get("sqlite") == "ok"

        alert = None
        if not chroma_ok:
            alert = "chroma_down"
        elif not sqlite_ok:
            alert = "sqlite_down"

        try:
            from ...utils.audit import audit
            audit.log("nudge_health_check", "global", payload={
                "chroma": health.get("chroma"),
                "sqlite": health.get("sqlite"),
                "mode": health.get("mode"),
                "alert": alert,
                "nudge": "health_check_nudge",
            })
        except Exception:
            pass
        return {
            "nudge": "health_check_nudge",
            "chroma": health.get("chroma"),
            "sqlite": health.get("sqlite"),
            "mode": health.get("mode"),
            "alert": alert,
            "status": "ok",
        }
    except Exception as e:
        return {"nudge": "health_check_nudge", "status": "error", "error": str(e)}
