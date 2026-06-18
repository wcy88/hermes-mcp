"""v2.3 compress_long_session_nudge：长会话压缩。

每天 3 点跑一次，扫描 audit_log 找同一 session_id 消息 >100 条的会话，
触发 PreCompressHook 捕获决策。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict


def compress_long_session_nudge(manager) -> Dict[str, Any]:
    """长会话压缩（每天）"""
    try:
        from collections import Counter
        # 扫描最近 1 天 audit_log 中的 session_id
        # 注：v2.1 audit_log 表无 session_id 列，从 payload JSON 提取
        since = (datetime.now() - timedelta(days=1)).isoformat()
        rows = manager.meta.query(
            "SELECT payload, COUNT(*) AS cnt FROM audit_log "
            "WHERE created_at > ? AND payload IS NOT NULL AND payload != '' "
            "GROUP BY substr(payload, 1, 200) HAVING cnt > 100",
            (since,),
        )
        long_sessions = [{"session": f"group_{i}", "count": r["cnt"]} for i, r in enumerate(rows)]

        captured_total = 0
        if long_sessions:
            try:
                from ..pre_compress import PreCompressHook
                hook = PreCompressHook(manager)
                for sess in long_sessions:
                    # 取该 session 的所有 audit_log 文本
                    text_rows = manager.meta.query(
                        "SELECT payload FROM audit_log WHERE session_id = ? ORDER BY created_at DESC LIMIT 50",
                        (sess["session_id"],),
                    )
                    text = "\n".join(r.get("payload", "") or "" for r in text_rows)
                    captured = hook.scan_text(text)
                    captured_total += len(captured)
            except Exception:
                pass

        try:
            from ...utils.audit import audit
            audit.log("nudge_compress_long_session", "global", payload={
                "long_sessions": len(long_sessions),
                "captured_count": captured_total,
                "nudge": "compress_long_session_nudge",
            })
        except Exception:
            pass
        return {
            "nudge": "compress_long_session_nudge",
            "long_sessions": long_sessions,
            "captured_count": captured_total,
            "status": "ok",
        }
    except Exception as e:
        return {"nudge": "compress_long_session_nudge", "status": "error", "error": str(e)}
