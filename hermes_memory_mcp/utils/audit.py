"""结构化审计日志：所有工具调用记录到 SQLite audit_log 表。"""

import json
import sqlite3
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional


class AuditLogger:
    """线程安全的审计日志记录器。

    需要在使用前调用 bind(metadata_store) 绑定 SQLite 连接。
    """

    _local = threading.local()
    _conn: Optional[sqlite3.Connection] = None
    _enabled: bool = True

    def bind(self, conn: sqlite3.Connection, enabled: bool = True) -> None:
        self._conn = conn
        self._enabled = enabled
        self._ensure_table()

    def _ensure_table(self) -> None:
        assert self._conn is not None
        cur = self._conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event TEXT NOT NULL,
                project_id TEXT DEFAULT 'global',
                payload TEXT,
                result TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_event_time ON audit_log(event, created_at)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_project ON audit_log(project_id)")
        self._conn.commit()

    def log(
        self,
        event: str,
        project_id: str = "global",
        payload: Optional[Dict[str, Any]] = None,
        result: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not self._enabled or self._conn is None:
            return
        try:
            self._conn.execute(
                "INSERT INTO audit_log (event, project_id, payload, result, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    event,
                    project_id,
                    json.dumps(payload or {}, ensure_ascii=False),
                    json.dumps(result or {}, ensure_ascii=False),
                    datetime.now().isoformat(),
                ),
            )
            # v2.3 P2-3：双写 trajectory 表（role=tool_call）
            try:
                self._conn.execute(
                    "INSERT INTO trajectory (session_id, timestamp, role, content, "
                    "tool_name, tool_calls, project_id, metadata) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "",  # session_id 暂由 server.py 注入
                        datetime.now().isoformat(),
                        "tool_call",
                        json.dumps({"event": event}, ensure_ascii=False),
                        event,
                        json.dumps(payload or {}, ensure_ascii=False),
                        project_id or "global",
                        None,
                    ),
                )
            except Exception:
                # trajectory 表不存在或 schema 不兼容：忽略
                pass
            self._conn.commit()
        except Exception as e:  # 审计失败不应中断业务
            print(f"[Audit] 写入失败: {e}")

    def query(
        self,
        event: Optional[str] = None,
        project_id: Optional[str] = None,
        since: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        if self._conn is None:
            return []
        sql = "SELECT id, event, project_id, payload, result, created_at FROM audit_log WHERE 1=1"
        args: List[Any] = []
        if event:
            sql += " AND event = ?"
            args.append(event)
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        if since:
            sql += " AND created_at >= ?"
            args.append(since)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        cur = self._conn.execute(sql, args)
        out: List[Dict[str, Any]] = []
        for row in cur.fetchall():
            try:
                payload = json.loads(row[3] or "{}")
            except Exception:
                payload = {}
            try:
                result = json.loads(row[4] or "{}")
            except Exception:
                result = {}
            out.append(
                {
                    "id": row[0],
                    "event": row[1],
                    "project_id": row[2],
                    "payload": payload,
                    "result": result,
                    "created_at": row[5],
                }
            )
        return out

    def cleanup(self, retention_days: int) -> int:
        """清理超出保留期的日志；返回删除条数。"""
        if self._conn is None:
            return 0
        cutoff = (datetime.now() - timedelta(days=retention_days)).isoformat()
        cur = self._conn.execute("DELETE FROM audit_log WHERE created_at < ?", (cutoff,))
        self._conn.commit()
        return cur.rowcount


# 全局单例
audit = AuditLogger()
