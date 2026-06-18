"""v2.2 三层 System Prompt 构造器。

设计借鉴：NousResearch/hermes-agent agent/system_prompt.py

三层划分（业界共识：Anthropic prompt cache prefix 命中率最高）：
- stable   —— 身份 / 工具描述 / Skills prompt / 环境提示；session 内不变
- context  —— caller-supplied system_message + AGENTS.md / .cursorsorrules 等上下文文件
- volatile —— 记忆快照 / USER.md / 时间戳；每轮可能变

FROZEN SNAPSHOT：
- stable 段写回 SQLite `system_prompt_snapshots` 表
- 同一 session 同一输入，stable 段字节相同
- 配合 Anthropic prompt cache，prefix 命中率接近 100%
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from typing import Any, Dict, Optional


# 稳定层默认内容（v2.2 默认 SOUL + 工具描述）
DEFAULT_STABLE = (
    "你是 Hermes，一个本地增强型记忆助手。\n"
    "可用 MCP Tools：retain_memory / recall_memory / reflect_on_content / "
    "evolve_system / clean_expired_memories / get_memory_stats / "
    "backup_memory / restore_memory / list_backups / get_audit_log / "
    "update_strategy / get_strategy / batch_retain / batch_recall / "
    "query_global_knowledge / auto_retain_if_important / "
    "startup_recall / summarize_session / multi_signal_recall / "
    "build_system_prompt / recall_linked / vector_health_check。\n"
    "记忆分级：temporary / short_term / medium_term / long_term / permanent。\n"
    "重要：用户的偏好/决策会自动捕获；用 auto_retain_if_important 写入。"
)


def _stable_hash(stable: str) -> str:
    """stable 段 SHA-256 前 16 位。"""
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()[:16]


def _ensure_snapshot_table(meta_store) -> None:
    """确保 system_prompt_snapshots 表存在。"""
    try:
        meta_store.execute(
            """
            CREATE TABLE IF NOT EXISTS system_prompt_snapshots (
                session_id TEXT PRIMARY KEY,
                stable_hash TEXT NOT NULL,
                stable_content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
    except Exception:
        # 表已存在或创建失败
        pass


class SystemPromptBuilder:
    """v2.2 三层 System Prompt 构造器 + FrozenSnapshot 持久化。

    用法：
        builder = SystemPromptBuilder(meta_store)
        result = builder.build(
            session_id="...",
            project_id="...",
            system_message="...",  # 进入 context 层
            skills_prompt="...",   # 进入 stable 层（追加）
            memory_snapshot="...", # 进入 volatile 层
        )
        # result: {"stable": str, "context": str, "volatile": str,
        #          "stable_hash": str, "cached": bool, "full": str}
    """

    def __init__(self, meta_store=None) -> None:
        self._meta = meta_store
        if meta_store is not None:
            _ensure_snapshot_table(meta_store)

    def _build_stable(self, system_message: str, skills_prompt: str) -> str:
        """stable 段：身份 + 工具 + skills + system_message（caller-supplied 不进 stable）。

        注意：caller-supplied system_message 在 Hermes 设计里是 context 层，不进 stable。
        """
        parts = [DEFAULT_STABLE]
        if skills_prompt:
            parts.append("\n## Skills\n" + skills_prompt.strip())
        return "\n".join(parts).strip()

    def _build_context(self, system_message: str, project_id: str) -> str:
        """context 段：caller-supplied + 项目上下文。"""
        parts = []
        if system_message:
            parts.append("## Caller System Message\n" + system_message.strip())
        parts.append(f"## Project\nproject_id={project_id}")
        return "\n".join(parts).strip() if parts else ""

    def _build_volatile(self, memory_snapshot: str) -> str:
        """volatile 段：记忆快照 + 时间戳。"""
        ts = datetime.now().isoformat()
        parts = [f"## Timestamp\n{ts}"]
        if memory_snapshot:
            parts.append("## Memory Snapshot\n" + memory_snapshot.strip())
        return "\n".join(parts).strip()

    def _persist_snapshot(self, session_id: str, stable_content: str) -> None:
        """把 stable 段持久化（FROZEN SNAPSHOT）。

        同一 session_id 同一 stable_hash：跳过
        同一 session_id 不同 stable_hash：更新
        """
        if self._meta is None:
            return
        try:
            s_hash = _stable_hash(stable_content)
            existing = self._meta.query_one(
                "SELECT stable_hash FROM system_prompt_snapshots WHERE session_id = ?",
                (session_id,),
            )
            now = datetime.now().isoformat()
            if existing and existing.get("stable_hash") == s_hash:
                # 命中：什么都不做（prefix cache 受益）
                return
            if existing:
                self._meta.execute(
                    "UPDATE system_prompt_snapshots SET stable_hash = ?, stable_content = ?, "
                    "updated_at = ? WHERE session_id = ?",
                    (s_hash, stable_content, now, session_id),
                )
            else:
                self._meta.execute(
                    "INSERT INTO system_prompt_snapshots "
                    "(session_id, stable_hash, stable_content, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (session_id, s_hash, stable_content, now, now),
                )
        except Exception:
            # 持久化失败不应阻塞业务
            pass

    def build(
        self,
        session_id: str = "default",
        project_id: str = "global",
        system_message: str = "",
        skills_prompt: str = "",
        memory_snapshot: str = "",
        force_rebuild: bool = False,
    ) -> Dict[str, Any]:
        """构造三层 prompt。

        Args:
            session_id: 会话 id（用于 FrozenSnapshot 关联）
            project_id: 项目 id
            system_message: caller-supplied system prompt（进 context 层）
            skills_prompt: Skills 描述（进 stable 层）
            memory_snapshot: 记忆快照（进 volatile 层）
            force_rebuild: 强制重建（不读缓存）

        Returns:
            {
                "stable": str,
                "context": str,
                "volatile": str,
                "stable_hash": str,
                "cached": bool,  # stable 段是否命中缓存
                "full": str,     # 拼接后的完整 prompt（含 3 段 BEGIN/END 标记）
            }
        """
        stable = self._build_stable(system_message, skills_prompt)
        context = self._build_context(system_message, project_id)
        volatile = self._build_volatile(memory_snapshot)
        s_hash = _stable_hash(stable)

        # 持久化
        cached = False
        if self._meta is not None and not force_rebuild:
            try:
                existing = self._meta.query_one(
                    "SELECT stable_hash FROM system_prompt_snapshots WHERE session_id = ?",
                    (session_id,),
                )
                cached = existing is not None and existing.get("stable_hash") == s_hash
            except Exception:
                cached = False

        self._persist_snapshot(session_id, stable)

        full = build_three_layer_prompt({
            "stable": stable,
            "context": context,
            "volatile": volatile,
        })

        return {
            "stable": stable,
            "context": context,
            "volatile": volatile,
            "stable_hash": s_hash,
            "cached": cached,
            "full": full,
        }


# 便捷函数：直接拼接 3 段为带 BEGIN/END 标记的字符串
def build_three_layer_prompt(parts: Dict[str, str]) -> str:
    """拼接 3 段为带 BEGIN/END 标记的完整 prompt。

    格式：
        <<STABLE_BEGIN>>
        {stable}
        <<STABLE_END>>
        <<CONTEXT_BEGIN>>
        {context}
        <<CONTEXT_END>>
        <<VOLATILE_BEGIN>>
        {volatile}
        <<VOLATILE_END>>
    """
    sections = []
    if parts.get("stable"):
        sections.append(f"<<STABLE_BEGIN>>\n{parts['stable']}\n<<STABLE_END>>")
    if parts.get("context"):
        sections.append(f"<<CONTEXT_BEGIN>>\n{parts['context']}\n<<CONTEXT_END>>")
    if parts.get("volatile"):
        sections.append(f"<<VOLATILE_BEGIN>>\n{parts['volatile']}\n<<VOLATILE_END>>")
    return "\n\n".join(sections)
