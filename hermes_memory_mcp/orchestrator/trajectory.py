"""v2.3 Trajectory 训练管道。

设计：
- trajectory 表：自动捕获所有 MCP Tool 调用的 (input, output)
- 用户打 reward（mark_reward）用于 RLHF/DPO
- export 导出 JSONL 用于微调
- get_stats 训练数据统计

依赖 audit.py 的 log() 触发 record()；server.py 中可在每个 tool 入口处手动调 record()。
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional


# JSONL 输出目录
def _trajectory_dir() -> Path:
    base = Path(os.path.expanduser("~/.trae/hermes_memory"))
    out = base / "trajectory"
    out.mkdir(parents=True, exist_ok=True)
    return out


class TrajectoryRecorder:
    """v2.3 trajectory 记录器 + 导出器。"""

    def __init__(self, meta_store=None) -> None:
        self._meta = meta_store

    # ------------------- 记录 -------------------
    def record(
        self,
        role: str = "tool_call",
        content: Any = None,
        tool_name: str = "",
        tool_calls: Any = None,
        tool_results: Any = None,
        session_id: str = "",
        project_id: str = "global",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[int]:
        """记录一条 trajectory。Returns 插入的 id。"""
        if self._meta is None:
            return None
        try:
            cur = self._meta.execute(
                "INSERT INTO trajectory (session_id, timestamp, role, content, "
                "tool_name, tool_calls, tool_results, project_id, metadata) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id or "",
                    datetime.now().isoformat(),
                    role,
                    json.dumps(content, ensure_ascii=False) if content is not None else None,
                    tool_name or None,
                    json.dumps(tool_calls, ensure_ascii=False) if tool_calls is not None else None,
                    json.dumps(tool_results, ensure_ascii=False) if tool_results is not None else None,
                    project_id or "global",
                    json.dumps(metadata, ensure_ascii=False) if metadata else None,
                ),
            )
            return cur.lastrowid
        except Exception:
            return None

    # ------------------- 打标 -------------------
    def mark_reward(self, trajectory_id: int, reward: float) -> Dict[str, Any]:
        """对某条 trajectory 打 reward。"""
        if self._meta is None:
            return {"status": "error", "error": "no meta_store"}
        try:
            self._meta.execute(
                "UPDATE trajectory SET reward = ? WHERE id = ?",
                (float(reward), int(trajectory_id)),
            )
            return {"status": "ok", "trajectory_id": trajectory_id, "reward": reward}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    # ------------------- 列表 -------------------
    def list_recent(
        self,
        project_id: Optional[str] = None,
        since_days: int = 7,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """列出最近 trajectory。"""
        if self._meta is None:
            return []
        since = (datetime.now() - timedelta(days=since_days)).isoformat()
        sql = (
            "SELECT id, session_id, timestamp, role, content, tool_name, "
            "tool_calls, tool_results, reward, exported, project_id "
            "FROM trajectory WHERE timestamp > ?"
        )
        args: List[Any] = [since]
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        rows = self._meta.query(sql, args)
        # 解 JSON 字段
        for r in rows:
            for jk in ("content", "tool_calls", "tool_results"):
                if r.get(jk):
                    try:
                        r[jk] = json.loads(r[jk])
                    except Exception:
                        pass
        return rows

    # ------------------- 导出 -------------------
    def export(
        self,
        fmt: str = "jsonl",
        since_days: int = 7,
        project_id: Optional[str] = None,
        output_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """导出 trajectory 为 JSONL。

        Args:
            fmt: "jsonl"（目前唯一支持）
            since_days: 最近 N 天
            project_id: 项目过滤
            output_path: 自定义输出路径

        Returns:
            {
                "status": "ok",
                "file_path": str,
                "count": int,
                "size_bytes": int,
            }
        """
        if self._meta is None:
            return {"status": "error", "error": "no meta_store"}

        since = (datetime.now() - timedelta(days=since_days)).isoformat()
        sql = (
            "SELECT id, session_id, timestamp, role, content, tool_name, "
            "tool_calls, tool_results, reward, project_id "
            "FROM trajectory WHERE timestamp > ?"
        )
        args: List[Any] = [since]
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        sql += " ORDER BY id ASC"
        rows = self._meta.query(sql, args)
        if not rows:
            return {"status": "ok", "file_path": "", "count": 0, "size_bytes": 0}

        if output_path is None:
            ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            proj_tag = f"_{project_id}" if project_id else ""
            output_path = _trajectory_dir() / f"{ts}{proj_tag}_trajectory.jsonl"

        # 按 session_id 聚合：每条样本 = {user, assistant, tool_calls, tool_results, reward}
        sessions: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            sid = r.get("session_id") or "default"
            sessions.setdefault(sid, []).append(r)
        samples: List[Dict[str, Any]] = []
        for sid, items in sessions.items():
            user_msg = None
            assistant_msg = None
            tool_calls_list: List[Any] = []
            tool_results_list: List[Any] = []
            reward = None
            for it in items:
                role = it.get("role", "")
                if role == "user":
                    user_msg = it.get("content")
                elif role == "assistant":
                    assistant_msg = it.get("content")
                elif role == "tool_call":
                    try:
                        tc = it.get("tool_calls")
                        if isinstance(tc, str):
                            tc = json.loads(tc)
                        if tc:
                            tool_calls_list.append(tc)
                    except Exception:
                        pass
                elif role == "tool_result":
                    try:
                        tr = it.get("tool_results")
                        if isinstance(tr, str):
                            tr = json.loads(tr)
                        if tr:
                            tool_results_list.append(tr)
                    except Exception:
                        pass
                if it.get("reward") is not None:
                    try:
                        reward = float(it["reward"])
                    except Exception:
                        pass
            samples.append({
                "session_id": sid,
                "user": user_msg,
                "assistant": assistant_msg,
                "tool_calls": tool_calls_list,
                "tool_results": tool_results_list,
                "reward": reward,
                "timestamp": items[-1].get("timestamp"),
            })

        # 写 JSONL
        with open(output_path, "w", encoding="utf-8") as f:
            for s in samples:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")

        # 标记已导出
        try:
            ids = [r["id"] for r in rows]
            placeholders = ",".join("?" * len(ids))
            self._meta.execute(
                f"UPDATE trajectory SET exported = 1 WHERE id IN ({placeholders})",
                tuple(ids),
            )
        except Exception:
            pass

        try:
            from ..utils.audit import audit
            audit.log("trajectory_exported", "global", payload={
                "count": len(samples),
                "file_path": str(output_path),
                "size_bytes": output_path.stat().st_size,
            })
        except Exception:
            pass

        return {
            "status": "ok",
            "file_path": str(output_path),
            "count": len(samples),
            "size_bytes": output_path.stat().st_size,
        }

    # ------------------- 统计 -------------------
    def get_stats(
        self,
        project_id: Optional[str] = None,
        since_days: int = 30,
    ) -> Dict[str, Any]:
        """训练数据统计。"""
        if self._meta is None:
            return {"status": "error", "error": "no meta_store"}

        since = (datetime.now() - timedelta(days=since_days)).isoformat()
        sql_base = "FROM trajectory WHERE timestamp > ?"
        args_base: List[Any] = [since]
        if project_id:
            sql_base += " AND project_id = ?"
            args_base.append(project_id)

        total_row = self._meta.query_one(
            f"SELECT COUNT(*) AS c, AVG(reward) AS avg_r, "
            f"SUM(CASE WHEN reward IS NOT NULL THEN 1 ELSE 0 END) AS labeled {sql_base}",
            tuple(args_base),
        )

        # tool 分布
        tool_rows = self._meta.query(
            f"SELECT tool_name, COUNT(*) AS cnt {sql_base} "
            f"AND tool_name IS NOT NULL AND tool_name != '' GROUP BY tool_name ORDER BY cnt DESC LIMIT 20",
            tuple(args_base),
        )
        tool_distribution = {r["tool_name"] or "unknown": r["cnt"] for r in tool_rows}

        # 每日条数
        daily_rows = self._meta.query(
            f"SELECT DATE(timestamp) AS d, COUNT(*) AS cnt {sql_base} "
            f"GROUP BY DATE(timestamp) ORDER BY d ASC",
            tuple(args_base),
        )
        daily_counts = [{"date": r["d"], "count": r["cnt"]} for r in daily_rows]

        # role 分布
        role_rows = self._meta.query(
            f"SELECT role, COUNT(*) AS cnt {sql_base} GROUP BY role",
            tuple(args_base),
        )
        role_distribution = {r["role"] or "unknown": r["cnt"] for r in role_rows}

        return {
            "status": "ok",
            "since_days": since_days,
            "project_id": project_id or "all",
            "total": total_row.get("c", 0) if total_row else 0,
            "labeled": total_row.get("labeled", 0) if total_row else 0,
            "avg_reward": round(total_row.get("avg_r", 0) or 0, 4) if total_row else 0,
            "tool_distribution": tool_distribution,
            "role_distribution": role_distribution,
            "daily_counts": daily_counts,
        }
