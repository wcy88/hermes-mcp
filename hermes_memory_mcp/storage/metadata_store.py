"""SQLite 元数据存储：lifecycle / reflections / evolution_stats / evolution_strategies / audit_log。"""

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional


class MetadataStore:
    """线程安全的 SQLite 封装。"""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        # 1. 记忆生命周期
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_lifecycle (
                id TEXT PRIMARY KEY,
                content_hash TEXT,
                memory_type TEXT,
                created_at TEXT,
                last_accessed TEXT,
                access_count INTEGER DEFAULT 0,
                decay_rate REAL DEFAULT 0.01,
                expiration_date TEXT,
                project_id TEXT DEFAULT 'global',
                tags TEXT,
                entities TEXT,
                keywords TEXT,
                summary TEXT,
                headline TEXT,
                importance_score REAL DEFAULT 0.5,
                source TEXT
            )
            """
        )
        # v2.2 P1-4：Linked Memory —— 加 related_memory_ids 列（兼容 v2.1 老数据）
        self._ensure_column("memory_lifecycle", "related_memory_ids", "TEXT DEFAULT '[]'")
        # 2. 知识图谱关系
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_graph (
                source TEXT,
                target TEXT,
                relation TEXT,
                weight REAL DEFAULT 1.0,
                memory_id TEXT,
                created_at TEXT,
                PRIMARY KEY(source, target, relation, memory_id)
            )
            """
        )
        # 3. 反思
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS reflections (
                id TEXT PRIMARY KEY,
                content TEXT,
                source_memory_ids TEXT,
                patterns TEXT,
                lessons TEXT,
                created_at TEXT,
                project_id TEXT
            )
            """
        )
        # 4. 进化统计
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS evolution_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric_name TEXT,
                metric_value REAL,
                recorded_at TEXT,
                scope TEXT DEFAULT 'global'
            )
            """
        )
        # 5. 进化策略（可热更新）
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS evolution_strategies (
                name TEXT PRIMARY KEY,
                params TEXT,
                updated_at TEXT
            )
            """
        )
        # 6. 审计日志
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
        # 7. v2.3 trajectory 表 —— 自动捕获所有 MCP Tool 调用的 (input, output)
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS trajectory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                timestamp TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT,
                tool_name TEXT,
                tool_calls TEXT,
                tool_results TEXT,
                reward REAL,
                exported INTEGER DEFAULT 0,
                project_id TEXT DEFAULT 'global',
                metadata TEXT
            )
            """
        )
        # 8. v2.3 nudge_executions 表 —— nudge 运行历史
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS nudge_executions (
                nudge_name TEXT PRIMARY KEY,
                last_run TEXT,
                last_result TEXT,
                next_run TEXT,
                cron TEXT,
                updated_at TEXT
            )
            """
        )
        # 索引
        cur.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_project ON memory_lifecycle(project_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_type ON memory_lifecycle(memory_type)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_expiration ON memory_lifecycle(expiration_date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_hash ON memory_lifecycle(content_hash)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_kg_memory ON knowledge_graph(memory_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_reflections_project ON reflections(project_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_stats_metric ON evolution_stats(metric_name, recorded_at)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_event_time ON audit_log(event, created_at)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_project ON audit_log(project_id)")
        # v2.3 trajectory 索引
        cur.execute("CREATE INDEX IF NOT EXISTS idx_trajectory_session ON trajectory(session_id, timestamp)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_trajectory_exported ON trajectory(exported, timestamp)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_trajectory_project ON trajectory(project_id)")
        self._conn.commit()

    def _ensure_column(self, table: str, column: str, col_def: str) -> None:
        """v2.2 兼容迁移：列不存在则 ALTER TABLE 添加。

        SQLite 限制：ADD COLUMN 不支持 NOT NULL（除非有 DEFAULT）。
        """
        with self._lock:
            cur = self._conn.execute(f"PRAGMA table_info({table})")
            cols = {row[1] for row in cur.fetchall()}
            if column not in cols:
                try:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")
                    self._conn.commit()
                except Exception as e:
                    # 列已存在或语法错误：忽略
                    print(f"[MetadataStore] ensure_column {table}.{column} 失败: {e}")

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    @contextmanager
    def transaction(self):
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur

    def executemany(self, sql: str, seq: Iterable[Iterable[Any]]) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.executemany(sql, [tuple(p) for p in seq])
            self._conn.commit()
            return cur

    def query(self, sql: str, params: Iterable[Any] = ()) -> List[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            row = cur.fetchone()
            return dict(row) if row else None

    def like_search(
        self,
        query: str,
        project_id: str = "global",
        memory_type: Optional[str] = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """v2.2 P1-5 self-healing fallback 用：SQLite LIKE 关键词检索。

        用于 VectorStore.query() 抛异常时的回退（不依赖向量库）。
        搜索字段：summary / headline / tags / keywords / entities。
        """
        q = (query or "").strip()
        if not q:
            return []
        like = f"%{q}%"
        sql = (
            "SELECT id, memory_type, project_id, tags, entities, keywords, summary, headline, "
            "importance_score, source, created_at "
            "FROM memory_lifecycle WHERE 1=1"
        )
        args: List[Any] = []
        if project_id and project_id != "global":
            sql += " AND project_id = ?"
            args.append(project_id)
        if memory_type:
            sql += " AND memory_type = ?"
            args.append(memory_type)
        sql += (
            " AND (summary LIKE ? OR headline LIKE ? OR tags LIKE ? "
            "OR keywords LIKE ? OR entities LIKE ?)"
        )
        args.extend([like, like, like, like, like])
        sql += " ORDER BY importance_score DESC LIMIT ?"
        args.append(limit)
        return self.query(sql, args)

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
