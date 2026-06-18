"""会话启动召回：新会话开始时自动拉取最近的永久 + 长期记忆。

新 MCP tool: startup_recall
- 用于「会话开始 → 注入上下文」
- 优先返回 permanent，其次 long_term
- 按 importance_score 降序
"""

from typing import Any, Dict, List


def startup_recall(
    manager,
    project_id: str = "default",
    last_n: int = 5,
    include_global: bool = True,
    use_three_layer: bool = False,
    session_id: str = "default",
    system_message: str = "",
    skills_prompt: str = "",
) -> Dict[str, Any]:
    """会话启动时拉取相关历史记忆。

    Args:
        manager: MemoryManager 实例
        project_id: 当前项目标识
        last_n: 每种类型拉取条数
        include_global: 是否同时拉取 global 记忆

    Returns:
        {
            "project_memories": [...],
            "global_memories": [...],
            "count": int,
            "summary": "...",
        }
    """
    from ..utils.audit import audit

    project_memories: List[Dict[str, Any]] = []
    global_memories: List[Dict[str, Any]] = []

    # 1. 拉取项目级 permanent + long_term
    for mem_type in ["permanent", "long_term"]:
        rows = manager.meta.query(
            "SELECT id, content_hash, memory_type, project_id, tags, summary, headline, "
            "importance_score, created_at, last_accessed "
            "FROM memory_lifecycle "
            "WHERE project_id = ? AND memory_type = ? "
            "ORDER BY importance_score DESC, last_accessed DESC LIMIT ?",
            (project_id, mem_type, last_n),
        )
        for r in rows:
            try:
                tags = __import__("json").loads(r["tags"] or "[]")
            except Exception:
                tags = []
            project_memories.append({
                "id": r["id"],
                "memory_type": r["memory_type"],
                "summary": r["summary"] or "",
                "headline": r["headline"] or "",
                "importance": r["importance_score"],
                "tags": tags,
                "last_accessed": r["last_accessed"],
            })

    # 2. 拉取 global
    if include_global:
        rows = manager.meta.query(
            "SELECT id, memory_type, tags, summary, headline, importance_score, last_accessed "
            "FROM memory_lifecycle "
            "WHERE project_id = 'global' AND memory_type IN ('permanent', 'long_term') "
            "ORDER BY importance_score DESC, last_accessed DESC LIMIT ?",
            (last_n,),
        )
        for r in rows:
            try:
                tags = __import__("json").loads(r["tags"] or "[]")
            except Exception:
                tags = []
            global_memories.append({
                "id": r["id"],
                "memory_type": r["memory_type"],
                "summary": r["summary"] or "",
                "headline": r["headline"] or "",
                "importance": r["importance_score"],
                "tags": tags,
                "last_accessed": r["last_accessed"],
                "source_project": "global",
            })

    audit.log(
        "startup_recall",
        project_id,
        payload={
            "last_n": last_n,
            "include_global": include_global,
            "project_count": len(project_memories),
            "global_count": len(global_memories),
        },
    )

    result = {
        "project_id": project_id,
        "project_memories": project_memories,
        "global_memories": global_memories,
        "count": len(project_memories) + len(global_memories),
        "summary": _make_summary(project_memories, global_memories),
    }

    # v2.2 P0-2：可选三层 system prompt（向后兼容，use_three_layer=False 时不构造）
    if use_three_layer:
        try:
            from .system_prompt import SystemPromptBuilder

            builder = SystemPromptBuilder(meta_store=manager.meta)
            memory_snapshot = _make_memory_snapshot(project_memories, global_memories)
            sp = builder.build(
                session_id=session_id,
                project_id=project_id,
                system_message=system_message,
                skills_prompt=skills_prompt,
                memory_snapshot=memory_snapshot,
            )
            result["system_prompt"] = {
                "stable": sp["stable"],
                "context": sp["context"],
                "volatile": sp["volatile"],
                "stable_hash": sp["stable_hash"],
                "cached": sp["cached"],
                "full": sp["full"],
            }
        except Exception as _e:
            result["system_prompt"] = {"error": f"build failed: {_e}"}

    return result


def _make_memory_snapshot(
    project_memories: List[Dict[str, Any]],
    global_memories: List[Dict[str, Any]],
    max_per_group: int = 5,
) -> str:
    """生成 memory_snapshot 文本（用于 volatile 段）。"""
    lines: List[str] = []
    if project_memories:
        lines.append(f"项目内 {len(project_memories)} 条记忆：")
        for m in project_memories[:max_per_group]:
            lines.append(f"  - [{m['memory_type']}] {m['headline'] or m['summary'][:60]}")
    if global_memories:
        lines.append(f"全局 {len(global_memories)} 条记忆：")
        for m in global_memories[:max_per_group]:
            lines.append(f"  - [{m['memory_type']}] {m['headline'] or m['summary'][:60]}")
    return "\n".join(lines)


def _make_summary(project: List[Dict[str, Any]], global_: List[Dict[str, Any]]) -> str:
    """生成给模型看的简短摘要。"""
    if not project and not global_:
        return "本次会话为新项目，无历史记忆。"
    parts = []
    if project:
        parts.append(f"项目内 {len(project)} 条（" + " / ".join(
            f"{m['headline'] or m['summary'][:30]}" for m in project[:3]
        ) + "）")
    if global_:
        parts.append(f"全局 {len(global_)} 条（" + " / ".join(
            f"{m['headline'] or m['summary'][:30]}" for m in global_[:3]
        ) + "）")
    return "本次会话已加载历史记忆：" + "; ".join(parts)
