"""MCP 服务器入口：暴露 18 个 tools（v2.1 新增 auto_retain_if_important / startup_recall / summarize_session）。"""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP

from .core.memory_manager import MemoryManager
from .orchestrator import auto_retain_if_important, startup_recall, summarize_session
from .storage.knowledge_graph import KnowledgeGraphStore
from .storage.metadata_store import MetadataStore
from .storage.vector_store import VectorStore
from .utils.audit import audit
from .utils.backup import backup_memory, list_backups, restore_memory
from .utils.config import config

# ==================== 全局初始化 ====================
BASE_DIR = Path(os.path.expanduser("~/.trae/hermes_memory"))
VECTOR_DB_PATH = BASE_DIR / "vector_db"
SQLITE_PATH = BASE_DIR / "metadata.db"
BASE_DIR.mkdir(parents=True, exist_ok=True)

print("[HermesMemory] 正在加载本地 Embedding 模型（首次约 80MB，之后离线）...")

# 默认使用离线 Mock，避免在无外网环境下卡死。
# 如需真实模型，export HERMES_USE_REAL_EMBED=1 并保证 ~/.cache/huggingface 已缓存。
USE_REAL = os.environ.get("HERMES_USE_REAL_EMBED", "0") == "1"

if USE_REAL:
    try:
        from sentence_transformers import SentenceTransformer  # noqa: E402

        EMBED_MODEL = SentenceTransformer(config.get("embed_model", "all-MiniLM-L6-v2"))
        print("[HermesMemory] 真实 Embedding 模型加载完成。")
    except Exception as _e:
        print(f"[HermesMemory] 真实模型不可用（{type(_e).__name__}），启用离线 Mock Embedder。")
        EMBED_MODEL = None
else:
    print("[HermesMemory] 跳过真实模型加载（HERMES_USE_REAL_EMBED=0），使用离线 Mock Embedder。")
    EMBED_MODEL = None

if EMBED_MODEL is None:
    class _MockEmbedder:
        """离线 mock：与 test_e2e.py 中实现保持一致。"""
        DIM = 384

        def encode(self, texts, batch_size=32, show_progress_bar=False, **_):
            import hashlib
            import math
            import re as _re
            if isinstance(texts, str):
                texts = [texts]
            out = []
            for t in texts:
                words = _re.findall(r"[a-z]+", t.lower())
                chars = _re.findall(r"[\u4e00-\u9fa5]", t)
                bigrams = [t[i:i + 2] for i in range(len(t) - 1)
                           if all('\u4e00' <= c <= '\u9fa5' for c in t[i:i + 2])]
                tokens = words + chars + bigrams
                vec = [0.0] * self.DIM
                for tok in tokens:
                    h = hashlib.sha256(tok.encode("utf-8")).digest()
                    for i in range(0, len(h), 4):
                        dim_idx = int.from_bytes(h[i:i + 4], "big") % self.DIM
                        sign = 1.0 if (h[i] & 1) else -1.0
                        vec[dim_idx] += sign
                seed = int.from_bytes(hashlib.sha256(t.encode("utf-8")).digest()[:4], "big")
                for i in range(self.DIM):
                    vec[i] += math.sin(seed + i * 0.01) * 0.1
                norm = math.sqrt(sum(x * x for x in vec)) or 1.0
                vec = [x / norm for x in vec]
                try:
                    import numpy as _np
                    out.append(_np.array(vec, dtype="float32"))
                except ImportError:
                    out.append(vec)
            return out if len(out) > 1 else out[0]

        def get_sentence_embedding_dimension(self):
            return self.DIM

    EMBED_MODEL = _MockEmbedder()

# 初始化存储
_metadata = MetadataStore(str(SQLITE_PATH))
_vector = VectorStore(str(VECTOR_DB_PATH))
_kg = KnowledgeGraphStore()
_manager = MemoryManager(_metadata, _vector, _kg, EMBED_MODEL)

mcp = FastMCP("hermes_memory_server")


# ==================== 工具函数 ====================
def _to_json(obj: Any) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"序列化失败: {e}"}, ensure_ascii=False)


def _parse_tags(tags: str) -> List[str]:
    if not tags:
        return []
    try:
        v = json.loads(tags)
        return v if isinstance(v, list) else []
    except Exception:
        return []


# ==================== 11 个 MCP Tools ====================
@mcp.tool()
async def retain_memory(
    content: str,
    tags: str = "[]",
    project_id: str = "global",
    memory_type: str = "",
) -> str:
    """保留记忆到增强型记忆系统。自动分类、提取实体、构建知识图谱、支持去重合并。

    Args:
        content: 要保存的记忆内容
        tags: JSON 数组字符串，如 '["bugfix", "python"]'
        project_id: 项目标识，默认 "global"
        memory_type: 强制指定类型 (temporary/short_term/medium_term/long_term/permanent)，留空自动分类
    """
    try:
        result = _manager.retain(
            content=content,
            tags=_parse_tags(tags),
            project_id=project_id,
            memory_type=memory_type or None,
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def recall_memory(
    query: str,
    tags: str = "[]",
    project_id: str = "global",
    memory_type: str = "",
    k: int = 5,
    include_related: bool = True,
    include_global: bool = True,
    expand: bool = False,
) -> str:
    """检索记忆。向量语义 + 知识图谱关联 + 类型/标签过滤 + 跨项目回退。

    Args:
        query: 查询语句
        tags: JSON 数组字符串过滤标签
        project_id: 项目标识
        memory_type: 过滤特定记忆类型
        k: 返回数量
        include_related: 是否包含知识图谱关联记忆
        include_global: 命中为空时是否回退 global 范围
        expand: 是否返回完整内容（默认仅 summary/headline）
    """
    try:
        result = _manager.recall(
            query=query,
            tags=_parse_tags(tags),
            project_id=project_id,
            memory_type=memory_type or None,
            k=k,
            include_related=include_related,
            include_global=include_global,
            expand=expand,
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def reflect_on_content(content: str, project_id: str = "global") -> str:
    """对内容进行本地反思：模式提取、矛盾检测、经验教训生成，并保存为永久记忆。

    Args:
        content: 待反思的内容
        project_id: 项目标识
    """
    try:
        result = _manager.reflect(content, project_id=project_id)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def evolve_system(
    metric: str = "retrieval_relevance",
    target: float = 0.8,
    scope: str = "global",
) -> str:
    """执行系统进化。基于多维度统计自动优化记忆策略参数。

    可用指标: retrieval_relevance / storage_efficiency / learning_efficiency

    Args:
        metric: 进化指标
        target: 目标值
        scope: 作用范围（project_id）
    """
    try:
        result = _manager.evolve(metric=metric, target=target, scope=scope)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def clean_expired_memories(project_id: str = "global") -> str:
    """清理指定项目下的过期记忆。

    Args:
        project_id: 项目标识
    """
    try:
        count = _manager.clean_expired(project_id)
        return _to_json({"cleaned_count": count, "status": "cleaned"})
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def get_memory_stats(project_id: str = "global") -> str:
    """获取记忆系统统计信息：按类型分布、知识图谱、反思数量等。

    Args:
        project_id: 项目标识
    """
    try:
        return _to_json(_manager.get_stats(project_id))
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def backup_memory(output_path: str = "") -> str:
    """备份整个 Hermes 记忆系统到 zip 文件。

    Args:
        output_path: 备份文件绝对路径，留空则写入 ~/.trae/hermes_memory/backups/
    """
    try:
        path = backup_memory(str(BASE_DIR), output_path=output_path or None)
        return _to_json({"backup_path": path, "status": "ok"})
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def restore_memory(backup_path: str) -> str:
    """从 zip 备份恢复 Hermes 记忆系统（覆盖现有数据）。

    Args:
        backup_path: 备份文件绝对路径
    """
    try:
        info = restore_memory(backup_path, str(BASE_DIR))
        return _to_json({"status": "restored", **info})
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def list_backups() -> str:
    """列出所有可用备份文件。"""
    try:
        return _to_json({"backups": list_backups(str(BASE_DIR))})
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def get_audit_log(
    event: str = "",
    project_id: str = "",
    since: str = "",
    limit: int = 50,
) -> str:
    """查询结构化审计日志。

    Args:
        event: 事件名过滤（retain/recall/reflect/evolve/clean/batch_retain/...）
        project_id: 项目过滤
        since: ISO 时间起点
        limit: 返回条数
    """
    try:
        rows = audit.query(
            event=event or None,
            project_id=project_id or None,
            since=since or None,
            limit=limit,
        )
        return _to_json({"count": len(rows), "events": rows})
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def update_strategy(name: str, params_json: str) -> str:
    """热更新进化策略参数，立即生效并持久化。

    Args:
        name: 策略名（retrieval_relevance/storage_efficiency/learning_efficiency）
        params_json: JSON 字符串，如 '{"retrieval.kg_depth": 3}'
    """
    try:
        params = json.loads(params_json) if params_json else {}
        result = _manager.update_strategy(name, params)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def get_strategy(name: str) -> str:
    """获取指定策略当前参数。

    Args:
        name: 策略名
    """
    try:
        return _to_json(_manager.get_strategy(name))
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def batch_retain(items_json: str) -> str:
    """异步批量写入记忆。items_json 是 JSON 数组，每个元素为 {content, tags?, project_id?, memory_type?}。

    Args:
        items_json: JSON 数组字符串
    """
    try:
        items = json.loads(items_json) if items_json else []
        if not isinstance(items, list):
            return _to_json({"error": "items_json 必须是 JSON 数组"})
        result = _manager.batch_retain(items)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def batch_recall(queries_json: str) -> str:
    """异步批量检索记忆。queries_json 是 JSON 数组，每个元素为 {query, project_id?, k?, ...}。

    Args:
        queries_json: JSON 数组字符串
    """
    try:
        queries = json.loads(queries_json) if queries_json else []
        if not isinstance(queries, list):
            return _to_json({"error": "queries_json 必须是 JSON 数组"})
        result = _manager.batch_recall(queries)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def query_global_knowledge(query: str, k: int = 5) -> str:
    """查询跨项目全局知识（project_id=global 的记忆）。

    Args:
        query: 查询语句
        k: 返回数量
    """
    try:
        result = _manager.query_global_knowledge(query, k=k)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


# ==================== v2.1 自动编排 3 个新 Tools ====================
@mcp.tool()
async def auto_retain_if_important(
    content: str,
    project_id: str = "default",
    source: str = "assistant",
    tags: str = "[]",
    force: bool = False,
) -> str:
    """【自动调用】判断内容是否为关键决策/用户偏好，命中则自动写入。

    与 retain_memory 的区别：audit_log 中标记 auto=true，区分"用户主动"与"模型自动"。
    触发正则见 hermes-memory/AGENTS.md 与 SKILL.md 规则 1/5。

    Args:
        content: 待保存内容
        project_id: 项目标识
        source: 来源（user / assistant / orchestrator）
        tags: 额外标签（JSON 数组）
        force: 强制写入，跳过重要性判断
    """
    try:
        result = auto_retain_if_important(
            _manager,
            content=content,
            project_id=project_id,
            source=source,
            tags=_parse_tags(tags),
            force=force,
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def startup_recall(
    project_id: str = "default",
    last_n: int = 5,
    include_global: bool = True,
) -> str:
    """【会话启动】拉取最近的 permanent + long_term 记忆作为上下文。

    优先按 importance_score 降序，可选包含 global 知识。
    用于会话开始时自动注入历史，避免模型失忆。

    Args:
        project_id: 当前项目标识
        last_n: 每种类型拉取条数
        include_global: 是否同时拉取 global 记忆
    """
    try:
        result = startup_recall(
            _manager,
            project_id=project_id,
            last_n=last_n,
            include_global=include_global,
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def summarize_session(
    messages_json: str,
    project_id: str = "default",
    auto_reflect: bool = True,
) -> str:
    """【会话结束】从 messages 中抽取关键决策 / 用户偏好 / Bug 教训，并固化为 permanent 记忆。

    messages_json 是 JSON 数组，支持两种格式：
    - ["用户消息1", "用户消息2", ...]
    - [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}, ...]

    Args:
        messages_json: 会话消息 JSON 数组
        project_id: 项目标识
        auto_reflect: 是否自动调 reflect_on_content 固化
    """
    try:
        messages = json.loads(messages_json) if messages_json else []
        if not isinstance(messages, list):
            return _to_json({"error": "messages_json 必须是 JSON 数组"})
        result = summarize_session(
            _manager,
            messages=messages,
            project_id=project_id,
            auto_reflect=auto_reflect,
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


# ==================== v2.2 演进 4 个新 Tools ====================
@mcp.tool()
async def multi_signal_recall(
    query: str,
    project_id: str = "global",
    memory_type: str = "",
    k: int = 5,
) -> str:
    """【v2.2 P0-1】多信号融合检索（语义 + BM25 + 实体加权）。

    照搬 Mem0 score_and_rank 公式：
        combined = (semantic + bm25 + entity_boost) / max_possible

    Args:
        query: 查询字符串
        project_id: 项目标识
        memory_type: 记忆类型过滤（空字符串=全部）
        k: 返回条数
    """
    try:
        from .orchestrator.multisignal import MultiSignalRecall

        from .dedup import _build_chroma_where
        where = _build_chroma_where(
            project_id=project_id,
            memory_type=memory_type or None,
        )
        q_emb = _manager._encode(query)
        # 内部 over_fetch
        results = _manager.vec.query(
            query_embeddings=[q_emb],
            n_results=max(k * 4, 20),
            where=where,
        )

        raw_candidates = []
        for idx, mid in enumerate(results["ids"][0]):
            doc = results["documents"][0][idx]
            meta = results["metadatas"][0][idx]
            dist = results["distances"][0][idx] if idx < len(results["distances"][0]) else 1.0
            sim = round(1.0 - min(dist, 1.0), 4)
            raw_candidates.append({"id": mid, "score": sim, "payload": {"content": doc, "meta": meta}})

        ms = MultiSignalRecall(_manager.meta, _manager.vec)
        # 同步 multisignal 索引
        for cand in raw_candidates:
            try:
                meta = cand["payload"].get("meta", {})
                ents_raw = meta.get("entities", "[]")
                ents = json.loads(ents_raw) if isinstance(ents_raw, str) else (ents_raw or [])
                ms.index(
                    cand["id"],
                    cand["payload"]["content"],
                    ents,
                    float(meta.get("importance", 0.5) or 0.5),
                )
            except Exception:
                pass

        fused = ms.score_and_rank(query=query, candidates=raw_candidates, top_k=k, threshold=0.0)
        return _to_json({
            "query": query,
            "project_id": project_id,
            "results": fused,
            "count": len(fused),
            "fusion_formula": "combined = (semantic + bm25 + entity_boost) / max_possible",
        })
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def build_system_prompt(
    session_id: str = "default",
    project_id: str = "global",
    system_message: str = "",
    skills_prompt: str = "",
    memory_snapshot: str = "",
    use_three_layer: bool = True,
) -> str:
    """【v2.2 P0-2】构造三层 System Prompt（stable / context / volatile）。

    借鉴 NousResearch/hermes-agent 架构：
    - stable   —— 工具描述、AGENTS 硬性指令，**会话期间不变**（prefix cache 命中）
    - context  —— caller-supplied system_message + 项目上下文
    - volatile —— 记忆快照 + 时间戳

    FROZEN SNAPSHOT：stable 段持久化到 system_prompt_snapshots 表。

    Args:
        session_id: 会话 id（用于 FrozenSnapshot 关联）
        project_id: 项目标识
        system_message: caller-supplied system message
        skills_prompt: Skills 描述
        memory_snapshot: 记忆快照
        use_three_layer: 是否使用三层（默认 True，False 时回退到单字符串拼接）
    """
    try:
        from .orchestrator.system_prompt import SystemPromptBuilder

        builder = SystemPromptBuilder(meta_store=_manager.meta)
        result = builder.build(
            session_id=session_id,
            project_id=project_id,
            system_message=system_message,
            skills_prompt=skills_prompt,
            memory_snapshot=memory_snapshot,
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def recall_linked(memory_id: str) -> str:
    """【v2.2 P1-4】拉取与某记忆关联的所有记忆（1-hop + 2-hop）。

    借鉴 Mem0 linked_memory_ids 模式：
    - 1-hop：直接通过 related_memory_ids 字段
    - 2-hop：再次展开直接关联的 related_memory_ids

    Args:
        memory_id: 起始记忆 id
    """
    try:
        result = _manager.recall_linked(memory_id)
        return _to_json({
            "memory_id": memory_id,
            "linked": result,
            "count": len(result),
        })
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def vector_health_check() -> str:
    """【v2.2 P1-5】检查向量库与 SQLite 健康状态。

    Returns:
        {
            "chroma": "ok" | "down",
            "sqlite": "ok" | "down",
            "mode": "normal" | "fallback",
            "details": {...},
        }
    """
    try:
        health = _manager.vec.health_check(meta_store=_manager.meta)
        return _to_json(health)
    except Exception as e:
        return _to_json({"error": str(e)})


# ==================== v2.3 自我进化 8 个新 Tools ====================
@mcp.tool()
async def auto_create_skill(
    name: str,
    description: str,
    trigger_patterns: Optional[str] = "",
    examples: Optional[str] = "",
    best_practices: Optional[str] = "",
) -> str:
    """【v2.3 P2-1】自动从对话上下文生成 SKILL.md 草稿。

    Args:
        name: Skill 名称（kebab-case 推荐）
        description: 一句话描述
        trigger_patterns: 触发模式列表（JSON 数组字符串或换行分隔）
        examples: 使用示例列表（JSON 数组字符串或换行分隔）
        best_practices: 最佳实践列表（JSON 数组字符串或换行分隔）

    Returns:
        {
            "slug": str,
            "skill_md": str,
            "agents_md": str,
            "status": "created" | "exists",
        }
    """
    try:
        import json as _json
        from pathlib import Path
        from .orchestrator.skill_factory import SkillFactory

        def _parse(s: str) -> List[str]:
            if not s:
                return []
            s = s.strip()
            # 尝试 JSON
            try:
                v = _json.loads(s)
                if isinstance(v, list):
                    return [str(x) for x in v]
            except Exception:
                pass
            # 退化为换行/逗号分隔
            return [x.strip() for x in re.split(r"[\n,;]", s) if x.strip()]

        factory = SkillFactory(
            project_root=Path(str(_manager.meta.db_path)).parent.parent
            if False else None,
        )
        result = factory.create_draft(
            name=name,
            description=description,
            trigger_patterns=_parse(trigger_patterns),
            examples=_parse(examples),
            best_practices=_parse(best_practices),
        )
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def approve_draft_skill(
    name: str,
    deploy_to_trae: bool = True,
) -> str:
    r"""【v2.3 P2-1】审核通过 Skill 草稿，移到正式目录并部署到 Trae。

    Args:
        name: Skill 名称
        deploy_to_trae: 是否同时部署到 `C:\Users\owner\.trae-cn\skills\`
    """
    try:
        from .orchestrator.skill_factory import SkillFactory
        from pathlib import Path

        factory = SkillFactory(project_root=None)
        result = factory.approve_draft(name=name, deploy_to_trae=deploy_to_trae)
        return _to_json(result)
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def list_draft_skills() -> str:
    """【v2.3 P2-1】列出所有待审核的 Skill 草稿。"""
    try:
        from .orchestrator.skill_factory import SkillFactory
        factory = SkillFactory(project_root=None)
        return _to_json({"drafts": factory.list_drafts()})
    except Exception as e:
        return _to_json({"error": str(e)})


# 占位：v2.3 后续 Tool 由 Task 2/3 实施时追加
@mcp.tool()
async def trigger_nudge(
    nudge_name: str = "all",
    force: bool = False,
) -> str:
    """【v2.3 P2-2】手动触发周期性 nudge 任务（懒加载 scheduler）。"""
    try:
        from .orchestrator.scheduler import HermesScheduler
        scheduler = HermesScheduler.get_instance(_manager)
        return _to_json(scheduler.trigger(nudge_name=nudge_name, force=force))
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def list_nudges() -> str:
    """【v2.3 P2-2】列出所有 nudge 状态（next_run / last_result）。"""
    try:
        from .orchestrator.scheduler import HermesScheduler
        scheduler = HermesScheduler.get_instance(_manager)
        return _to_json(scheduler.list_all())
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def export_trajectory(
    format: str = "jsonl",
    since_days: int = 7,
    project_id: str = "",
) -> str:
    """【v2.3 P2-3】导出训练数据到 JSONL。"""
    try:
        from .orchestrator.trajectory import TrajectoryRecorder
        recorder = TrajectoryRecorder(meta_store=_manager.meta)
        return _to_json(recorder.export(
            fmt=format, since_days=since_days,
            project_id=project_id or None,
        ))
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def mark_trajectory_reward(
    trajectory_id: int,
    reward: float = 1.0,
) -> str:
    """【v2.3 P2-3】对某条 trajectory 打标（用于 RLHF/DPO）。"""
    try:
        from .orchestrator.trajectory import TrajectoryRecorder
        recorder = TrajectoryRecorder(meta_store=_manager.meta)
        return _to_json(recorder.mark_reward(trajectory_id=trajectory_id, reward=reward))
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def get_trajectory_stats(
    project_id: str = "",
    since_days: int = 30,
) -> str:
    """【v2.3 P2-3】训练数据统计。"""
    try:
        from .orchestrator.trajectory import TrajectoryRecorder
        recorder = TrajectoryRecorder(meta_store=_manager.meta)
        return _to_json(recorder.get_stats(
            project_id=project_id or None, since_days=since_days,
        ))
    except Exception as e:
        return _to_json({"error": str(e)})


@mcp.tool()
async def restart_vector_store() -> str:
    """【v2.3 P2-2 / P1-5 配合】强制重连 ChromaDB 客户端（异常恢复）。"""
    try:
        from .storage.vector_store import VectorStore
        # 用 BASE_DIR 重置
        _manager.vec._client = None  # 让下次 query 时重建
        try:
            _manager.vec._collection = None
        except Exception:
            pass
        # 触发 lazy 重建：访问一次 collection
        cnt = _manager.vec.count()
        return _to_json({"status": "restarted", "count": cnt})
    except Exception as e:
        return _to_json({"error": str(e)})


# ==================== 入口 ====================
if __name__ == "__main__":
    import sys
    mcp.run(transport="stdio")
