"""v2.2 多信号融合检索。

照搬 Mem0 `score_and_rank` 公式（mem0/utils/scoring.py:60-121）：
    combined = (semantic + bm25 + entity_boost) / max_possible

分母自适应：
    - 仅 semantic:               max_possible = 1.0
    - semantic + BM25:            max_possible = 2.0
    - semantic + BM25 + entity:   max_possible = 2.5
    - semantic + entity（无 BM25）: max_possible = 1.5

实体传播衰减公式（mem0/memory/main.py:1440-1499）：
    boost = similarity × ENTITY_BOOST_WEIGHT × 1/(1 + 0.001·(n-1)²)
    ENTITY_BOOST_WEIGHT = 0.5

设计目标：把 v2.1 单向量检索（`recall_memory`）升级为 3 路加性融合，
让 avg_relevance 从 ~0.65 提升到 ≥ 0.75。
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

ENTITY_BOOST_WEIGHT = 0.5

# 中英双语停用词（避免 BM25 噪声）
_STOPWORDS_ZH = {
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一",
    "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有",
    "看", "好", "自己", "这", "那", "把", "让", "并", "用", "做", "呢",
}
_STOPWORDS_EN = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "and", "or", "but", "with",
    "this", "that", "it", "its", "i", "you", "we", "they", "he", "she",
}
_STOPWORDS = _STOPWORDS_ZH | _STOPWORDS_EN


# ============== 文本预处理 ==============
def _tokenize(text: str) -> List[str]:
    """中英双语分词：英文按小写词 + 中文按二元 bigram。"""
    if not text:
        return []
    # 英文词
    en_words = re.findall(r"[a-z]+", text.lower())
    # 中文 bigram
    zh_chars = re.findall(r"[\u4e00-\u9fa5]", text)
    zh_bigrams = [
        text[i : i + 2]
        for i in range(len(text) - 1)
        if all("\u4e00" <= c <= "\u9fa5" for c in text[i : i + 2])
    ]
    tokens = en_words + zh_chars + zh_bigrams
    return [t for t in tokens if t and t not in _STOPWORDS]


# ============== BM25 子函数 ==============
class _BM25Index:
    """进程内 BM25 倒排索引（轻量、无外部依赖）。"""

    def __init__(self) -> None:
        # doc_id -> token_count
        self._doc_lens: Dict[str, int] = {}
        # token -> {doc_id: tf}
        self._postings: Dict[str, Dict[str, int]] = {}
        # total docs
        self._n = 0
        # avg doc length
        self._avgdl = 0.0

    def add(self, doc_id: str, tokens: List[str]) -> None:
        if not tokens or not doc_id:
            return
        self._doc_lens[doc_id] = len(tokens)
        seen_in_doc: Dict[str, int] = {}
        for t in tokens:
            seen_in_doc[t] = seen_in_doc.get(t, 0) + 1
        for t, tf in seen_in_doc.items():
            self._postings.setdefault(t, {})[doc_id] = tf
        self._n += 1
        self._avgdl = sum(self._doc_lens.values()) / max(self._n, 1)

    def remove(self, doc_id: str) -> None:
        if doc_id not in self._doc_lens:
            return
        for posting in self._postings.values():
            posting.pop(doc_id, None)
        self._doc_lens.pop(doc_id, None)
        self._n = max(self._n - 1, 0)
        self._avgdl = sum(self._doc_lens.values()) / max(self._n, 1)

    def score(self, query_tokens: List[str], k1: float = 1.5, b: float = 0.75) -> Dict[str, float]:
        """返回 {doc_id: bm25_score}。"""
        if not query_tokens or self._n == 0:
            return {}
        out: Dict[str, float] = {}
        for q in query_tokens:
            posting = self._postings.get(q)
            if not posting:
                continue
            df = len(posting)
            idf = math.log(1 + (self._n - df + 0.5) / (df + 0.5))
            for doc_id, tf in posting.items():
                dl = self._doc_lens.get(doc_id, 1)
                denom = tf + k1 * (1 - b + b * dl / max(self._avgdl, 1e-6))
                s = idf * (tf * (k1 + 1)) / max(denom, 1e-6)
                out[doc_id] = out.get(doc_id, 0.0) + s
        return out


def _bm25_score(query: str, text: str, bm25_index: Optional[_BM25Index] = None,
                doc_id: Optional[str] = None) -> float:
    """计算 query 和 text 的 BM25 分数（0~∞，需 sigmoid 归一化）。

    用法 1（带 index）：_bm25_score(query, "", index) —— 由 score() 批量算
    用法 2（不带 index）：_bm25_score(query, text) —— 用全文本作为 doc 算单条分数
    """
    q_tokens = _tokenize(query)
    t_tokens = _tokenize(text)
    if not q_tokens or not t_tokens:
        return 0.0

    if bm25_index is not None and doc_id is not None:
        bm25_index.add(doc_id, t_tokens)
        scores = bm25_index.score(q_tokens)
        return scores.get(doc_id, 0.0)

    # 无 index：单条 doc，idf≈log(2)=0.69 简化处理
    k1, b = 1.5, 0.75
    dl = len(t_tokens)
    avgdl = max(dl, 1)
    n = 1
    df = 1
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
    tf_map: Dict[str, int] = {}
    for t in t_tokens:
        tf_map[t] = tf_map.get(t, 0) + 1
    score = 0.0
    for q in q_tokens:
        tf = tf_map.get(q, 0)
        if tf == 0:
            continue
        denom = tf + k1 * (1 - b + b * dl / avgdl)
        score += idf * (tf * (k1 + 1)) / max(denom, 1e-6)
    return score


def _bm25_sigmoid(raw: float, midpoint: float = 7.0, steepness: float = 0.6) -> float:
    """BM25 sigmoid 归一化到 [0, 1]，照搬 mem0/utils/scoring.py:43-54。

    raw=0 时返回 0（无 BM25 命中即无信号）。
    """
    if raw <= 0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-steepness * (raw - midpoint)))


def _get_bm25_params(query: str) -> Tuple[float, float]:
    """照搬 mem0/utils/scoring.py:16-41 —— 根据查询长度调参。"""
    num_terms = len(_tokenize(query))
    if num_terms <= 3:
        return 5.0, 0.7
    elif num_terms <= 6:
        return 7.0, 0.6
    elif num_terms <= 9:
        return 9.0, 0.5
    elif num_terms <= 15:
        return 10.0, 0.5
    else:
        return 12.0, 0.5


# ============== 实体加权 ==============
def _extract_query_entities(query: str) -> List[str]:
    """查询侧的实体抽取（简版：复用 nlp/ 的实体 + 关键词）。"""
    try:
        from ..nlp.local_nlp import LocalNLP
        from ..nlp.zh_enhance import ZhEnhance

        nlp = LocalNLP()
        zh = ZhEnhance()
        ents: List[str] = []
        if zh.is_chinese_dominant(query):
            ents.extend(zh.extract_zh_entities(query))
            ents.extend(zh.extract_zh_keywords(query))
        else:
            ents.extend(nlp.extract_entities(query))
            ents.extend(nlp.extract_keywords(query))
        # 去重 + 小写
        seen: set = set()
        out: List[str] = []
        for e in ents:
            k = str(e).strip().lower()
            if k and k not in seen:
                seen.add(k)
                out.append(str(e).strip())
        return out[:8]
    except Exception:
        return []


def _entity_boost(memory_id: str, memory_entities: List[str],
                  memory_meta: Dict[str, Dict[str, Any]],
                  query_entities: List[str]) -> float:
    """实体加权（Mem0 公式 + 传播衰减）。

    Args:
        memory_id: 候选记忆 id
        memory_entities: 候选记忆的实体列表
        memory_meta: {memory_id: {entities: [...], importance: float}} —— 同实体出现的记忆统计
        query_entities: 查询侧的实体列表

    Returns:
        boost ∈ [0, ENTITY_BOOST_WEIGHT]
    """
    if not query_entities or not memory_entities:
        return 0.0

    # 命中实体数
    q_set = {e.strip().lower() for e in query_entities if e}
    m_set = {e.strip().lower() for e in memory_entities if e}
    overlap = q_set & m_set
    if not overlap:
        return 0.0

    # 相似度：overlap / max(|q|, |m|)
    similarity = len(overlap) / max(len(q_set), len(m_set), 1)
    if similarity < 0.5:
        return 0.0

    # 传播衰减：同一实体出现在多少条记忆中
    # 简化：当前候选所在 group 大小（meta 中提供）
    n = max(int(memory_meta.get(memory_id, {}).get("group_size", 1)), 1)
    weight = 1.0 / (1.0 + 0.001 * ((n - 1) ** 2))

    return similarity * ENTITY_BOOST_WEIGHT * weight


# ============== 主体：MultiSignalRecall ==============
class MultiSignalRecall:
    """v2.2 3 路加性融合检索器。

    用法：
        m = MultiSignalRecall(meta, vec)
        m.index(memory_id, content=..., entities=...)
        results = m.score_and_rank(query, top_k=5, threshold=0.1)

    与 v2.1 的关系：
        - 不替换 v2.1 的 ChromaDB 向量检索（保留作为 semantic 路）
        - 增量添加 BM25 + entity_boost 两路
        - 3 路加性融合后排序，作为可选的 MCP Tool 暴露
    """

    def __init__(self, metadata_store=None, vector_store=None) -> None:
        self._meta = metadata_store
        self._vec = vector_store
        # BM25 倒排索引（可在 index() 时填充）
        self._bm25 = _BM25Index()
        # memory_id -> {content, entities, importance, group_size}
        self._cache: Dict[str, Dict[str, Any]] = {}
        # 实体 -> 出现过的 memory_id 列表（用于传播衰减统计）
        self._entity_index: Dict[str, List[str]] = {}

    # ------- 索引（写入/删除时同步） -------
    def index(self, memory_id: str, content: str, entities: Optional[List[str]] = None,
              importance: float = 0.5) -> None:
        """把一条记忆加入 BM25 + 实体索引。"""
        if not memory_id or not content:
            return
        self._cache[memory_id] = {
            "content": content,
            "entities": list(entities or []),
            "importance": float(importance),
            "group_size": 1,
        }
        # BM25
        tokens = _tokenize(content)
        self._bm25.add(memory_id, tokens)
        # 实体索引
        for e in (entities or []):
            k = str(e).strip().lower()
            if k:
                self._entity_index.setdefault(k, [])
                if memory_id not in self._entity_index[k]:
                    self._entity_index[k].append(memory_id)

        # 重算 group_size（同一实体在多少条记忆里）
        for k, ids in self._entity_index.items():
            for mid in ids:
                # 候选记忆含实体 k 的 group size
                size = sum(
                    1
                    for other_id in self._entity_index[k]
                    if other_id in self._cache
                )
                if mid in self._cache:
                    # 取所有实体中最大 group_size（保守）
                    self._cache[mid]["group_size"] = max(
                        self._cache[mid].get("group_size", 1), size
                    )

    def remove(self, memory_id: str) -> None:
        """把一条记忆从索引中移除。"""
        if memory_id not in self._cache:
            return
        ents = self._cache[memory_id].get("entities", [])
        self._bm25.remove(memory_id)
        for e in ents:
            k = str(e).strip().lower()
            if k in self._entity_index:
                lst = self._entity_index[k]
                if memory_id in lst:
                    lst.remove(memory_id)
                if not lst:
                    self._entity_index.pop(k, None)
        self._cache.pop(memory_id, None)

    # ------- 主入口 -------
    def score_and_rank(
        self,
        query: str,
        candidates: Optional[List[Dict[str, Any]]] = None,
        top_k: int = 5,
        threshold: float = 0.1,
        use_bm25: bool = True,
        use_entity: bool = True,
    ) -> List[Dict[str, Any]]:
        """3 路加性融合 + 排序（照搬 Mem0 score_and_rank）。

        Args:
            query: 查询字符串
            candidates: 候选列表，每项须含 {id, score, payload?}.
                       若 None 则从 cache 拿全部
            top_k: 返回条数
            threshold: semantic_score 硬阈值（求和前过滤）
            use_bm25: 是否启用 BM25 路
            use_entity: 是否启用 entity_boost 路

        Returns:
            [{"id", "score", "payload"}]，按 score 倒序
        """
        if candidates is None:
            candidates = [
                {"id": mid, "score": self._cache[mid].get("importance", 0.5),
                 "payload": {"content": self._cache[mid]["content"]}}
                for mid in self._cache
            ]

        # 分母自适应
        max_possible = 1.0
        if use_bm25:
            max_possible += 1.0
        if use_entity:
            max_possible += ENTITY_BOOST_WEIGHT

        # BM25 路
        bm25_scores: Dict[str, float] = {}
        if use_bm25 and self._cache:
            q_tokens = _tokenize(query)
            if q_tokens:
                raw = self._bm25.score(q_tokens)
                if raw:
                    mid, steep = _get_bm25_params(query)
                    for doc_id, s in raw.items():
                        bm25_scores[str(doc_id)] = _bm25_sigmoid(s, mid, steep)

        # 实体加权路
        entity_boosts: Dict[str, float] = {}
        if use_entity:
            q_ents = _extract_query_entities(query)
            if q_ents and self._cache:
                # 构建 memory_meta 用于 _entity_boost
                memory_meta = {
                    mid: {"group_size": self._cache[mid].get("group_size", 1)}
                    for mid in self._cache
                }
                for mid, info in self._cache.items():
                    b = _entity_boost(mid, info.get("entities", []), memory_meta, q_ents)
                    if b > 0:
                        entity_boosts[str(mid)] = b

        # 融合
        scored: List[Dict[str, Any]] = []
        for cand in candidates:
            mem_id = str(cand.get("id"))
            if not mem_id:
                continue
            sem = float(cand.get("score", 0.0) or 0.0)
            if sem < threshold:
                continue

            b = bm25_scores.get(mem_id, 0.0) if use_bm25 else 0.0
            e = entity_boosts.get(mem_id, 0.0) if use_entity else 0.0
            raw = sem + b + e
            combined = min(raw / max_possible, 1.0)
            scored.append({
                "id": mem_id,
                "score": round(combined, 4),
                "semantic": round(sem, 4),
                "bm25": round(b, 4),
                "entity_boost": round(e, 4),
                "payload": cand.get("payload", {}),
            })

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]


# ============== 便捷函数：直接对 (query, [(id, content, entities), ...]) 排序 ==============
def score_and_rank_simple(
    query: str,
    items: Iterable[Tuple[str, str, Optional[List[str]]]],
    top_k: int = 5,
    threshold: float = 0.1,
) -> List[Dict[str, Any]]:
    """无需长期索引的一次性排序（适用于小批量 / 测试场景）。

    Args:
        query: 查询字符串
        items: [(memory_id, content, entities_or_none), ...]
        top_k: 返回条数
        threshold: semantic 阈值（无向量相似度时用 BM25 sigmoid 替代）

    Returns:
        [{"id", "score", "bm25", "entity_boost"}]
    """
    items = list(items)
    if not items:
        return []

    m = MultiSignalRecall()
    for mid, content, ents in items:
        m.index(mid, content, ents or [])

    # 用 BM25 sigmoid 当 semantic score（无向量库时的回退）
    q_tokens = _tokenize(query)
    raw_bm25 = m._bm25.score(q_tokens) if q_tokens else {}
    if raw_bm25:
        mid, steep = _get_bm25_params(query)
        candidates = []
        for doc_id in [i[0] for i in items]:
            s = raw_bm25.get(doc_id, 0.0)
            # 关键：BM25 命中为 0 时 semantic=0（区别于默认 0.5）
            sem = _bm25_sigmoid(s, mid, steep) if s > 0 else 0.0
            candidates.append({
                "id": doc_id,
                "score": sem,
                "payload": {"content": next((c for mid_, c, _ in items if mid_ == doc_id), "")},
            })
    else:
        candidates = [{"id": i[0], "score": 0.0, "payload": {"content": i[1]}} for i in items]

    return m.score_and_rank(query, candidates=candidates, top_k=top_k, threshold=threshold)
