"""记忆去重：基于 content_hash + 语义相似度。"""

import hashlib
from typing import Any, Dict, List, Optional

from ..utils.config import config


def content_hash(content: str) -> str:
    """SHA-256 前 16 位。"""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def find_exact_duplicate(metadata_store, content_hash_value: str, project_id: str) -> Optional[Dict[str, Any]]:
    """在 metadata_store 中查找精确 hash 命中。"""
    return metadata_store.query_one(
        "SELECT id, memory_type, tags, access_count FROM memory_lifecycle "
        "WHERE content_hash = ? AND project_id = ? LIMIT 1",
        (content_hash_value, project_id),
    )


def find_semantic_duplicates(
    vector_store,
    embedding: List[float],
    project_id: str,
    memory_type: Optional[str] = None,
    sem_thr: float = 0.92,
    near_thr: float = 0.75,
    top_n: int = 5,
) -> Dict[str, List[Dict[str, Any]]]:
    """通过向量相似度查找重复 / 近似候选。

    Returns: {"exact": [...], "near": [...]}  ——  各项元素含 id / score / metadata
    """
    where = _build_chroma_where(project_id=project_id, memory_type=memory_type)
    res = vector_store.query(
        query_embeddings=[embedding],
        n_results=top_n,
        where=where,
    )
    out = {"exact": [], "near": []}
    ids = (res.get("ids") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    for i, mid in enumerate(ids):
        d = dists[i] if i < len(dists) else 1.0
        sim = max(0.0, 1.0 - min(d, 1.0))
        item = {"id": mid, "score": round(sim, 4), "metadata": metas[i] if i < len(metas) else {}}
        if sim >= sem_thr:
            out["exact"].append(item)
        elif sim >= near_thr:
            out["near"].append(item)
    return out


def _build_chroma_where(project_id: Optional[str] = None, memory_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """ChromaDB 多条件过滤必须用 $and 包裹。"""
    conds: List[Dict[str, Any]] = []
    if project_id:
        conds.append({"project_id": project_id})
    if memory_type:
        conds.append({"memory_type": memory_type})
    if not conds:
        return None
    if len(conds) == 1:
        return conds[0]
    return {"$and": conds}


def merge_tags(old_tags: List[str], new_tags: List[str]) -> List[str]:
    """合并标签去重。"""
    return list(dict.fromkeys((old_tags or []) + (new_tags or [])))


def should_auto_merge(sem_threshold: float, score: float) -> bool:
    return score >= sem_threshold


class DedupResult:
    """去重结果封装。"""

    def __init__(self):
        self.duplicate_id: Optional[str] = None
        self.merged: bool = False
        self.candidates: List[Dict[str, Any]] = []  # 近似候选

    def to_dict(self) -> Dict[str, Any]:
        return {
            "duplicate_id": self.duplicate_id,
            "merged": self.merged,
            "candidates": self.candidates,
        }


def check_duplicate(
    content: str,
    embedding: List[float],
    project_id: str,
    metadata_store,
    vector_store,
    memory_type: Optional[str] = None,
) -> DedupResult:
    """统一去重入口：先 hash 再语义。"""
    cfg = config.get("dedup") or {}
    sem_thr = float(cfg.get("semantic_threshold", 0.92))
    near_thr = float(cfg.get("near_threshold", 0.75))
    enable_hash = bool(cfg.get("exact_hash_match", True))

    dr = DedupResult()
    c_hash = content_hash(content)

    if enable_hash:
        hit = find_exact_duplicate(metadata_store, c_hash, project_id)
        if hit:
            dr.duplicate_id = hit["id"]
            dr.merged = True
            return dr

    sim = find_semantic_duplicates(
        vector_store, embedding, project_id,
        memory_type=memory_type,
        sem_thr=sem_thr, near_thr=near_thr,
    )
    if sim["exact"]:
        dr.duplicate_id = sim["exact"][0]["id"]
        dr.merged = True
    dr.candidates = sim["near"]
    return dr
