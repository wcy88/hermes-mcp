"""记忆管理器：组合 retain/recall/reflect/evolve/clean/stats/backup/audit。"""

import json
import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from ..evolution.engine import EvolutionEngine
from ..nlp.local_nlp import LocalNLP
from ..nlp.zh_enhance import ZhEnhance
from ..orchestrator.multisignal import MultiSignalRecall
from ..storage.knowledge_graph import KnowledgeGraphStore
from ..storage.metadata_store import MetadataStore
from ..storage.vector_store import VectorStore
from ..utils.audit import audit
from ..utils.config import config
from . import dedup
from .importance import ImportanceScorer
from .lifecycle import Lifecycle


class MemoryManager:
    """记忆管理统一入口。"""

    def __init__(
        self,
        metadata_store: MetadataStore,
        vector_store: VectorStore,
        kg_store: KnowledgeGraphStore,
        embed_model,
    ):
        self.meta = metadata_store
        self.vec = vector_store
        self.kg = kg_store
        self.embed_model = embed_model
        self.nlp = LocalNLP()
        self.zh = ZhEnhance()
        self.lifecycle = Lifecycle()
        self.importance = ImportanceScorer()
        self.evolution = EvolutionEngine(metadata_store)
        # v2.2 P0-1：多信号融合检索器（语义 + BM25 + 实体加权）
        self.multisignal = MultiSignalRecall(metadata_store, vector_store)
        # v2.2 P1-5：vector self-healing 由 MemoryManager.recall 内部 try/except 控制
        # （更精确：把 query 字符串注入 fallback，而不是 vector_store 内部瞎猜）
        # 绑定审计
        audit.bind(metadata_store.conn, enabled=bool(config.get("audit.enabled", True)))
        # 加载 KG
        self._reload_kg()
        # 启动审计事件
        audit.log("config_loaded", "global", payload={"config_keys": list(config.dump().keys())})

    # ------------------- 内部 -------------------
    def _reload_kg(self) -> None:
        rows = self.meta.query(
            "SELECT source, target, relation, weight, memory_id FROM knowledge_graph"
        )
        self.kg.load([(r["source"], r["target"], r["relation"], r["weight"], r["memory_id"]) for r in rows])

    def _sql_fallback_search(
        self,
        query: str,
        project_id: str = "global",
        memory_type: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        """v2.2 P1-5：vector 异常时的 SQL LIKE fallback。

        签名兼容 VectorStore.set_fallback 注入要求。
        """
        # project_id='__recall_context__' 是哨兵，表示「由调用方更新」
        # 实际查询用 _last_recall_context 覆盖
        real_project = getattr(self, "_last_recall_context", {}).get("project_id", "global")
        real_memory_type = getattr(self, "_last_recall_context", {}).get("memory_type")
        if real_project == "__recall_context__":
            real_project = "global"
        return self.meta.like_search(
            query=query,
            project_id=real_project,
            memory_type=real_memory_type or memory_type,
            limit=limit,
        )

    def _encode(self, text: str) -> List[float]:
        return self.embed_model.encode(text).tolist()

    def _encode_batch(self, texts: List[str]) -> List[List[float]]:
        return [v.tolist() for v in self.embed_model.encode(texts, batch_size=32, show_progress_bar=False)]

    def _extract_features(self, content: str) -> Dict[str, Any]:
        """统一提取：entities / keywords / summary / headline。"""
        # 中英文分路
        if self.zh.is_chinese_dominant(content):
            entities = self.zh.extract_zh_entities(content)
            keywords = self.zh.extract_zh_keywords(content)
        else:
            entities = self.nlp.extract_entities(content)
            keywords = self.nlp.extract_keywords(content)

        # 合并两个 NLP 的结果去重
        en_set = set(self.nlp.extract_entities(content))
        zh_set = set(self.zh.extract_zh_entities(content))
        merged_entities = list(dict.fromkeys(list(entities) + list(en_set) + list(zh_set)))[:10]

        summary = self.nlp.summarize(content, max_length=int(config.get("summary.summary_max", 120)))
        headline = self.nlp.make_headline(content, max_length=int(config.get("summary.headline_max", 30)))
        return {
            "entities": merged_entities,
            "keywords": keywords,
            "summary": summary,
            "headline": headline,
        }

    # ------------------- retain -------------------
    def retain(
        self,
        content: str,
        tags: Optional[List[str]] = None,
        project_id: str = "global",
        memory_type: Optional[str] = None,
        force_type: bool = False,
        source: str = "user",
    ) -> Dict[str, Any]:
        tags = tags or []
        timestamp = datetime.now().isoformat()

        if not memory_type or not force_type:
            memory_type = self.lifecycle.classify(content, tags)

        # v2.2 P0-3：7-day rule 过滤（时效性内容降级到 medium_term）
        seven_day = None
        if memory_type == "permanent":
            from ..orchestrator.pre_compress import apply_seven_day_rule
            seven_day = apply_seven_day_rule(content, requested_type=memory_type)
            if seven_day["downgraded"]:
                memory_type = seven_day["memory_type"]

        c_hash = dedup.content_hash(content)
        embedding = self._encode(content)

        # 去重检测
        dup = dedup.check_duplicate(
            content, embedding, project_id,
            self.meta, self.vec, memory_type=memory_type,
        )
        if dup.merged and dup.duplicate_id:
            # 合并：更新元数据
            existing = self.meta.query_one(
                "SELECT tags, access_count FROM memory_lifecycle WHERE id = ?",
                (dup.duplicate_id,),
            )
            old_tags = json.loads(existing.get("tags") or "[]") if existing else []
            merged = dedup.merge_tags(old_tags, tags)
            self.meta.execute(
                "UPDATE memory_lifecycle SET tags = ?, access_count = access_count + 1, "
                "last_accessed = ?, memory_type = ? WHERE id = ?",
                (json.dumps(merged, ensure_ascii=False), timestamp, memory_type, dup.duplicate_id),
            )
            audit.log("retain_merged", project_id,
                      payload={"memory_id": dup.duplicate_id, "tags_added": tags})
            return {
                "memory_id": dup.duplicate_id,
                "memory_type": memory_type,
                "status": "merged",
                "duplicate": True,
            }

        # 正常写入
        feats = self._extract_features(content)
        memory_id = f"mem_{memory_type}_{c_hash}_{datetime.now().strftime('%H%M%S%f')[:-3]}"
        lifecycle_hours = self.lifecycle.hours_map.get(memory_type)
        expiration = self.lifecycle.expiration_for(memory_type)

        importance_initial = self.importance.initial_score(content, tags, memory_type)

        # 写入向量库
        self.vec.add(
            ids=[memory_id],
            documents=[content],
            embeddings=[embedding],
            metadatas=[{
                "id": memory_id,
                "memory_type": memory_type,
                "project_id": project_id,
                "tags": json.dumps(tags, ensure_ascii=False),
                "keywords": json.dumps(feats["keywords"], ensure_ascii=False),
                "summary": feats["summary"],
                "headline": feats["headline"],
                "importance": importance_initial,
                "created_at": timestamp,
            }],
        )

        # 写入元数据
        self.meta.execute(
            "INSERT OR REPLACE INTO memory_lifecycle "
            "(id, content_hash, memory_type, created_at, last_accessed, access_count, "
            " decay_rate, expiration_date, project_id, tags, entities, keywords, summary, headline, "
            " importance_score, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                memory_id, c_hash, memory_type, timestamp, timestamp, 1,
                float(config.get("importance.decay_rate", 0.01)),
                expiration, project_id,
                json.dumps(tags, ensure_ascii=False),
                json.dumps(feats["entities"], ensure_ascii=False),
                json.dumps(feats["keywords"], ensure_ascii=False),
                feats["summary"], feats["headline"],
                importance_initial, source,
            ),
        )

        # v2.2 P1-4：Linked Memory —— 写入时算关联（与历史记忆的语义相似度 > 0.7）
        related_ids: List[str] = []
        try:
            related_ids = self._find_related_memories(
                embedding=embedding,
                project_id=project_id,
                exclude_id=memory_id,
                threshold=0.7,
                top_n=3,
            )
            if related_ids:
                self.meta.execute(
                    "UPDATE memory_lifecycle SET related_memory_ids = ? WHERE id = ?",
                    (json.dumps(related_ids, ensure_ascii=False), memory_id),
                )
        except Exception:
            related_ids = []

        # v2.2 P0-1：同步进 BM25 + 实体索引
        try:
            self.multisignal.index(
                memory_id=memory_id,
                content=content,
                entities=feats["entities"],
                importance=importance_initial,
            )
        except Exception as _e:
            # 索引失败不应阻塞写入
            pass

        # 构建知识图谱
        chain_items = list(dict.fromkeys(feats["entities"] + feats["keywords"][:5]))
        kg_rows = self.kg.add_co_occurs_chain(chain_items, memory_id, timestamp)
        for s, t, r, w, mid in kg_rows:
            self.meta.execute(
                "INSERT OR REPLACE INTO knowledge_graph "
                "(source, target, relation, weight, memory_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (s, t, r, w, mid, timestamp),
            )

        audit.log("retain", project_id,
                  payload={"memory_id": memory_id, "memory_type": memory_type, "tags": tags})

        result = {
            "memory_id": memory_id,
            "memory_type": memory_type,
            "summary": feats["summary"],
            "headline": feats["headline"],
            "entities": feats["entities"],
            "keywords": feats["keywords"],
            "expiration": expiration,
            "importance_score": round(importance_initial, 4),
            "candidates": dup.candidates,
            "status": "retained",
        }
        # v2.2 P0-3：7-day rule 决策附加到返回值
        if seven_day and seven_day.get("downgraded"):
            result["seven_day_rule"] = seven_day
        # v2.2 P1-4：Linked Memory 关联列表
        if related_ids:
            result["related_memory_ids"] = related_ids
        return result

    # ------------------- recall -------------------
    def recall(
        self,
        query: str,
        tags: Optional[List[str]] = None,
        project_id: str = "global",
        memory_type: Optional[str] = None,
        k: int = 5,
        include_related: bool = True,
        include_global: bool = True,
        expand: bool = False,
        use_multisignal: bool = True,
    ) -> Dict[str, Any]:
        tags = tags or []
        from .dedup import _build_chroma_where
        where = _build_chroma_where(project_id=project_id, memory_type=memory_type)

        # v2.2 P1-5：保存 recall 上下文供 vector fallback 使用
        self._last_recall_context = {
            "project_id": project_id,
            "memory_type": memory_type,
            "query": query,
        }

        q_emb = self._encode(query)
        # v2.2 P0-1：over_fetch 4 倍（业界共识：先粗排再精排）
        # v2.2 P1-5：异常时自动 fallback 到 SQL LIKE
        try:
            results = self.vec.query(
                query_embeddings=[q_emb], n_results=max(k * 4, 20), where=where,
            )
        except Exception as vec_exc:
            audit.log("vector_fallback", project_id, payload={
                "error": str(vec_exc),
                "error_type": type(vec_exc).__name__,
                "trigger": "recall",
            })
            sql_rows = self.meta.like_search(
                query=query, project_id=project_id,
                memory_type=memory_type, limit=max(k * 4, 20),
            )
            # 包装成 ChromaDB 兼容结构
            results = {
                "ids": [[r["id"] for r in sql_rows]] if sql_rows else [[]],
                "documents": [[r.get("summary") or r.get("headline") or "" for r in sql_rows]] if sql_rows else [[]],
                "metadatas": [[
                    {k: v for k, v in r.items() if k in (
                        "id", "memory_type", "project_id", "tags", "keywords",
                        "summary", "headline", "importance_score", "source", "created_at",
                    )}
                    for r in sql_rows
                ]] if sql_rows else [[]],
                "distances": [[
                    max(0.0, 1.0 - float(r.get("importance_score", 0.5) or 0.5))
                    for r in sql_rows
                ]] if sql_rows else [[]],
            }

        # v2.2 P0-1：构造 candidates 给 MultiSignalRecall.score_and_rank
        raw_candidates: List[Dict[str, Any]] = []
        raw_lookup: Dict[str, Dict[str, Any]] = {}
        for idx, mid in enumerate(results["ids"][0]):
            if mid in raw_lookup:
                continue
            doc = results["documents"][0][idx]
            meta = results["metadatas"][0][idx]
            dist = results["distances"][0][idx] if idx < len(results["distances"][0]) else 1.0
            sim = round(1.0 - min(dist, 1.0), 4)
            raw_lookup[mid] = {"doc": doc, "meta": meta, "sim": sim}
            raw_candidates.append({
                "id": mid,
                "score": sim,
                "payload": {"content": doc, "meta": meta},
            })

        # v2.2 P0-1：3 路加性融合（Mem0 score_and_rank 公式）
        fused_order: Optional[List[str]] = None
        if use_multisignal and raw_candidates:
            try:
                fused = self.multisignal.score_and_rank(
                    query=query,
                    candidates=raw_candidates,
                    top_k=k * 2,  # 留足召回量，后续还有标签/类型过滤
                    threshold=0.0,  # semantic 阈值放低，避免在 over_fetch 阶段误杀
                )
                fused_order = [c["id"] for c in fused]
            except Exception:
                fused_order = None  # 失败回退到 v2.1 行为

        # 按 fused_order 重排 raw_lookup（若无融合则保持 v2.1 距离序）
        if fused_order is not None:
            ordered_ids = list(fused_order) + [mid for mid in raw_lookup if mid not in fused_order]
        else:
            ordered_ids = list(raw_lookup.keys())

        memories: List[Dict[str, Any]] = []
        seen: set = set()
        for mid in ordered_ids:
            if mid in seen:
                continue
            if mid not in raw_lookup:
                continue
            seen.add(mid)
            doc = raw_lookup[mid]["doc"]
            meta = raw_lookup[mid]["meta"]
            sim = raw_lookup[mid]["sim"]

            # 标签过滤
            if tags:
                try:
                    mem_tags = json.loads(meta.get("tags", "[]"))
                except Exception:
                    mem_tags = []
                if not any(t in mem_tags for t in tags):
                    continue

            # 标签/关键词/摘要按 expand 控制
            item: Dict[str, Any] = {
                "id": mid,
                "memory_type": meta.get("memory_type"),
                "relevance": sim,
                "tags": meta.get("tags", "[]"),
                "summary": meta.get("summary", ""),
                "headline": meta.get("headline", ""),
                "importance": meta.get("importance", 0.5),
            }
            if expand:
                item["content"] = doc
            else:
                # 默认仅 headline+summary
                item["preview"] = (meta.get("summary") or doc[:120])

            # 关联记忆（知识图谱）
            if include_related:
                try:
                    kws = json.loads(meta.get("keywords", "[]"))
                except Exception:
                    kws = []
                related = self.kg.related_memories(kws, exclude_id=mid, limit=3)
                # 关联记忆去向量库抓取 headline/summary
                rich_related = []
                for rel in related:
                    try:
                        res = self.vec.get([rel["id"]])
                        if res and res.get("metadatas"):
                            m = res["metadatas"][0]
                            rich_related.append({
                                "id": rel["id"],
                                "relation": rel["relation"],
                                "via": rel["via"],
                                "summary": m.get("summary", ""),
                                "headline": m.get("headline", ""),
                            })
                    except Exception:
                        pass
                item["related_memories"] = rich_related

            memories.append(item)
            if len(memories) >= k:
                break

        # 跨项目回退
        if not memories and include_global and project_id != "global":
            fallback = self.vec.query(
                query_embeddings=[q_emb], n_results=k,
                where={"project_id": "global"},
            )
            for idx, mid in enumerate(fallback["ids"][0]):
                doc = fallback["documents"][0][idx]
                meta = fallback["metadatas"][0][idx]
                dist = fallback["distances"][0][idx]
                memories.append({
                    "id": mid,
                    "memory_type": meta.get("memory_type"),
                    "relevance": round(1.0 - min(dist, 1.0), 4),
                    "summary": meta.get("summary", ""),
                    "headline": meta.get("headline", ""),
                    "importance": meta.get("importance", 0.5),
                    "preview": (meta.get("summary") or doc[:120]),
                    "source_project": "global",
                    "global_fallback": True,
                })

        # 排序 + 更新访问
        for m in memories:
            self.meta.execute(
                "UPDATE memory_lifecycle SET access_count = access_count + 1, last_accessed = ? WHERE id = ?",
                (datetime.now().isoformat(), m["id"]),
            )
        self.meta.conn.commit()

        avg_rel = sum(m["relevance"] for m in memories) / max(len(memories), 1)
        self.meta.execute(
            "INSERT INTO evolution_stats (metric_name, metric_value, recorded_at, scope) VALUES (?, ?, ?, ?)",
            ("retrieval_relevance", avg_rel, datetime.now().isoformat(), project_id),
        )

        audit.log("recall", project_id, payload={"query": query, "k": k, "count": len(memories)})

        return {
            "count": len(memories),
            "query": query,
            "avg_relevance": round(avg_rel, 4),
            "memories": memories,
        }

    # ------------------- reflect -------------------
    def reflect(self, content: str, project_id: str = "global") -> Dict[str, Any]:
        ts = datetime.now().isoformat()

        if self.zh.is_chinese_dominant(content):
            keywords = self.zh.extract_zh_keywords(content)
            entities = self.zh.extract_zh_entities(content)
        else:
            keywords = self.nlp.extract_keywords(content)
            entities = self.nlp.extract_entities(content)

        # 拉取历史
        historical = self.recall(
            query=" ".join(keywords[:5]),
            project_id=project_id, k=10, include_related=False,
        )

        # 模式统计
        patterns: dict = {}
        for m in historical["memories"]:
            try:
                res = self.vec.get([m["id"]])
                kws_meta = json.loads(res["metadatas"][0].get("keywords", "[]"))
                for k in kws_meta:
                    patterns[k] = patterns.get(k, 0) + 1
            except Exception:
                continue
        top_patterns = sorted(patterns.items(), key=lambda x: x[1], reverse=True)[:5]
        pattern_str = "; ".join(f"{k}({v}次)" for k, v in top_patterns)

        # 矛盾检测
        existing_contents: List[str] = []
        for m in historical["memories"][:5]:
            try:
                res = self.vec.get([m["id"]])
                if res.get("documents"):
                    existing_contents.append(res["documents"][0])
            except Exception:
                pass
        contradictions = self.nlp.detect_contradictions(content, existing_contents)

        # 教训生成
        lessons: List[str] = []
        if contradictions:
            lessons.append(f"检测到 {len(contradictions)} 处潜在矛盾，建议复核历史决策")
        if len(historical["memories"]) > 5:
            lessons.append(
                f"该主题已有 {len(historical['memories'])} 条相关记忆，知识体系趋于成熟，"
                "建议提炼通用模式"
            )
        if not lessons:
            lessons.append("新领域探索，建议持续积累案例并关注异常模式")
        lesson_str = " | ".join(lessons)

        # 保存反思
        reflection_id = f"ref_{dedup.content_hash(content)}"
        source_ids = [m["id"] for m in historical["memories"][:5]]
        self.meta.execute(
            "INSERT OR REPLACE INTO reflections "
            "(id, content, source_memory_ids, patterns, lessons, created_at, project_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (reflection_id, content, json.dumps(source_ids, ensure_ascii=False),
             pattern_str, lesson_str, ts, project_id),
        )

        # 反思内容固化为 permanent 记忆
        reflection_content = (
            f"[系统反思] {ts}\n"
            f"主题关键词: {', '.join(keywords)}\n"
            f"模式识别: {pattern_str}\n"
            f"经验教训: {lesson_str}\n"
            f"原始摘要: {self.nlp.summarize(content, 80)}\n"
        )
        self.retain(
            content=reflection_content.strip(),
            tags=["reflection", "system", "反思", "进化"],
            project_id=project_id,
            memory_type="permanent",
            force_type=True,
            source="reflection",
        )

        audit.log("reflect", project_id, payload={"reflection_id": reflection_id})

        return {
            "reflection_id": reflection_id,
            "patterns": pattern_str,
            "lessons": lesson_str,
            "contradictions": contradictions,
            "source_count": len(historical["memories"]),
            "status": "reflected",
        }

    # ------------------- evolve / clean / stats / batch -------------------
    # v2.2 P1-4：Linked Memory 工具方法
    def _find_related_memories(
        self,
        embedding: List[float],
        project_id: str,
        exclude_id: str,
        threshold: float = 0.7,
        top_n: int = 3,
    ) -> List[str]:
        """在向量库中查找与给定 embedding 相似的历史记忆 id 列表。

        Returns:
            [memory_id, ...] 长度 ≤ top_n
        """
        try:
            from .dedup import _build_chroma_where

            where = _build_chroma_where(project_id=project_id)
            results = self.vec.query(
                query_embeddings=[embedding],
                n_results=top_n + 1,
                where=where,
            )
            ids = (results.get("ids") or [[]])[0]
            dists = (results.get("distances") or [[]])[0]
            out: List[str] = []
            for i, mid in enumerate(ids):
                if mid == exclude_id:
                    continue
                d = dists[i] if i < len(dists) else 1.0
                sim = 1.0 - min(d, 1.0)
                if sim >= threshold:
                    out.append(mid)
                if len(out) >= top_n:
                    break
            return out
        except Exception:
            return []

    def recall_linked(self, memory_id: str) -> List[Dict[str, Any]]:
        """v2.2 P1-4：拉取与某记忆关联的所有记忆。

        Args:
            memory_id: 起始记忆 id

        Returns:
            [{id, memory_type, summary, headline, importance, relation, depth}, ...]
            包含 1-hop 直接关联 + 2-hop 间接关联。
        """
        visited: set = {memory_id}
        collected: List[Dict[str, Any]] = []

        # 1-hop: 直接查 related_memory_ids
        row = self.meta.query_one(
            "SELECT related_memory_ids, memory_type, summary, headline, project_id, importance_score "
            "FROM memory_lifecycle WHERE id = ?",
            (memory_id,),
        )
        if not row:
            return []

        try:
            direct_ids = json.loads(row.get("related_memory_ids") or "[]")
        except Exception:
            direct_ids = []

        project_id = row.get("project_id", "global")
        for rid in direct_ids:
            if rid in visited:
                continue
            visited.add(rid)
            r = self.meta.query_one(
                "SELECT id, memory_type, summary, headline, importance_score, related_memory_ids "
                "FROM memory_lifecycle WHERE id = ?",
                (rid,),
            )
            if r:
                collected.append({
                    "id": r["id"],
                    "memory_type": r["memory_type"],
                    "summary": r["summary"] or "",
                    "headline": r["headline"] or "",
                    "importance": r["importance_score"],
                    "relation": "direct",
                    "depth": 1,
                })
                # 2-hop
                try:
                    sub_ids = json.loads(r.get("related_memory_ids") or "[]")
                except Exception:
                    sub_ids = []
                for sub_id in sub_ids:
                    if sub_id in visited:
                        continue
                    visited.add(sub_id)
                    sub = self.meta.query_one(
                        "SELECT id, memory_type, summary, headline, importance_score "
                        "FROM memory_lifecycle WHERE id = ?",
                        (sub_id,),
                    )
                    if sub:
                        collected.append({
                            "id": sub["id"],
                            "memory_type": sub["memory_type"],
                            "summary": sub["summary"] or "",
                            "headline": sub["headline"] or "",
                            "importance": sub["importance_score"],
                            "relation": "indirect",
                            "depth": 2,
                        })

        audit.log("recall_linked", project_id, payload={
            "memory_id": memory_id,
            "linked_count": len(collected),
            "direct_count": sum(1 for c in collected if c["relation"] == "direct"),
        })

        return collected

    def evolve(self, metric: str = "retrieval_relevance", target: float = 0.8,
               scope: str = "global") -> Dict[str, Any]:
        result = self.evolution.run(metric, target, scope, memory_manager=self)
        audit.log("evolve", scope, payload={"metric": metric, "target": target}, result=result)
        return result

    def update_strategy(self, name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        result = self.evolution.update_strategy(name, params)
        audit.log("strategy_update", "global", payload={"name": name, "params": params})
        return result

    def get_strategy(self, name: str) -> Dict[str, Any]:
        return self.evolution.get_strategy(name)

    def clean_expired(self, project_id: str = "global") -> int:
        now = datetime.now().isoformat()
        rows = self.meta.query(
            "SELECT id FROM memory_lifecycle "
            "WHERE expiration_date IS NOT NULL AND expiration_date < ? AND project_id = ?",
            (now, project_id),
        )
        ids = [r["id"] for r in rows]
        if not ids:
            audit.log("clean", project_id, payload={"cleaned": 0})
            return 0

        # 删向量
        try:
            self.vec.delete(ids)
        except Exception as e:
            print(f"[MemoryManager] vector delete 失败: {e}")
        # 删元数据
        placeholders = ",".join("?" * len(ids))
        self.meta.execute(f"DELETE FROM memory_lifecycle WHERE id IN ({placeholders})", ids)
        self.meta.execute(f"DELETE FROM knowledge_graph WHERE memory_id IN ({placeholders})", ids)
        # 重建 KG
        self._reload_kg()
        audit.log("clean", project_id, payload={"cleaned": len(ids)})
        return len(ids)

    def get_stats(self, project_id: str = "global") -> Dict[str, Any]:
        rows = self.meta.query(
            "SELECT memory_type, COUNT(*) as cnt, AVG(access_count) as avg_access "
            "FROM memory_lifecycle WHERE project_id = ? GROUP BY memory_type",
            (project_id,),
        )
        stats: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            stats[r["memory_type"]] = {
                "count": r["cnt"],
                "avg_access": round(r["avg_access"] or 0, 2),
            }
        ref_count = self.meta.query_one(
            "SELECT COUNT(*) as cnt FROM reflections WHERE project_id = ?",
            (project_id,),
        ) or {"cnt": 0}
        return {
            "project_id": project_id,
            "memory_stats": stats,
            "reflection_count": ref_count["cnt"],
            "kg_nodes": self.kg.nodes_count(),
            "kg_edges": self.kg.edges_count(),
            "status": "ok",
        }

    def batch_retain(self, items: List[Dict[str, Any]]) -> Dict[str, Any]:
        """异步批量：单事务 + 批量 embedding。"""
        results: List[Dict[str, Any]] = []
        if not items:
            return {"count": 0, "results": []}

        # 批 embedding 提速
        texts = [it.get("content", "") for it in items]
        try:
            embeddings = self._encode_batch(texts)
        except Exception:
            embeddings = [self._encode(t) for t in texts]

        for it, emb in zip(items, embeddings):
            try:
                r = self.retain(
                    content=it.get("content", ""),
                    tags=it.get("tags"),
                    project_id=it.get("project_id", "global"),
                    memory_type=it.get("memory_type"),
                    force_type=it.get("force_type", False),
                    source=it.get("source", "batch"),
                )
                results.append(r)
            except Exception as e:
                results.append({"error": str(e), "input": it})
        audit.log("batch_retain", "global", payload={"count": len(items)})
        return {"count": len(results), "results": results}

    def batch_recall(self, queries: List[Dict[str, Any]]) -> Dict[str, Any]:
        results: List[Dict[str, Any]] = []
        for q in queries:
            try:
                r = self.recall(
                    query=q.get("query", ""),
                    tags=q.get("tags"),
                    project_id=q.get("project_id", "global"),
                    memory_type=q.get("memory_type"),
                    k=q.get("k", 5),
                    include_related=q.get("include_related", True),
                    include_global=q.get("include_global", True),
                    expand=q.get("expand", False),
                )
                results.append(r)
            except Exception as e:
                results.append({"error": str(e), "input": q})
        audit.log("batch_recall", "global", payload={"count": len(queries)})
        return {"count": len(results), "results": results}

    # ------------------- 跨项目知识图谱 -------------------
    def query_global_knowledge(self, query: str, k: int = 5) -> Dict[str, Any]:
        return self.recall(query=query, project_id="global", k=k, include_related=True, include_global=False)
