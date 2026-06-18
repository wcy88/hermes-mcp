"""ChromaDB 向量存储封装。

v2.2 P1-5：self-healing fallback
- query() 抛异常时自动回退到 SQL LIKE（由调用方传入 meta_store + query）
- 提供 health_check() 健康检查
"""

import threading
from typing import Any, Dict, List, Optional

import chromadb
from chromadb.config import Settings


class VectorStore:
    """线程安全的 ChromaDB collection 封装。"""

    def __init__(self, persist_dir: str, collection_name: str = "hermes_memory"):
        self.persist_dir = persist_dir
        self._lock = threading.RLock()
        self._client = chromadb.Client(
            Settings(persist_directory=persist_dir, is_persistent=True)
        )
        self._collection = self._client.get_or_create_collection(collection_name)
        # v2.2 P1-5：fallback 注入（可选，由 MemoryManager 在 recall 时设置）
        self._fallback_fn = None
        self._fallback_kwargs: Dict[str, Any] = {}

    @property
    def collection(self):
        return self._collection

    def set_fallback(self, fallback_fn, **kwargs) -> None:
        """v2.2 P1-5：注册 fallback 函数。

        Args:
            fallback_fn: 签名 fallback_fn(query, **kwargs) -> List[Dict]
            kwargs: 透传给 fallback 的参数（如 project_id / memory_type / limit）
        """
        self._fallback_fn = fallback_fn
        self._fallback_kwargs = kwargs

    def add(
        self,
        ids: List[str],
        documents: List[str],
        embeddings: List[List[float]],
        metadatas: List[Dict[str, Any]],
    ) -> None:
        with self._lock:
            self._collection.add(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
            )

    def query(
        self,
        query_embeddings: List[List[float]],
        n_results: int = 5,
        where: Optional[Dict[str, Any]] = None,
        use_fallback: bool = True,
    ) -> Dict[str, Any]:
        """向量检索；异常时自动 fallback 到 SQL LIKE（如果已注册 fallback_fn）。

        Returns:
            与 ChromaDB 兼容的 {ids, documents, metadatas, distances} 结构。
            fallback 时 distances 用 1.0 - importance_score 模拟。
        """
        with self._lock:
            try:
                return self._collection.query(
                    query_embeddings=query_embeddings,
                    n_results=n_results,
                    where=where,
                )
            except Exception as exc:
                if not use_fallback or self._fallback_fn is None:
                    raise
                # 触发 self-healing fallback
                try:
                    from ..utils.audit import audit
                    audit.log(
                        "vector_fallback",
                        "global",
                        payload={
                            "error": str(exc),
                            "error_type": type(exc).__name__,
                            "fallback_fn": getattr(self._fallback_fn, "__name__", str(self._fallback_fn)),
                        },
                    )
                except Exception:
                    pass
                return self._fallback_to_sql(query_embeddings, n_results, where)

    def _fallback_to_sql(
        self,
        query_embeddings: List[List[float]],
        n_results: int,
        where: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """把向量查询降级到 SQL LIKE。query_embeddings 第一个用于派生 query 字符串。"""
        # 派生查询字符串：取 where 中的 project_id 和 memory_type，
        # 但 LIKE 搜索需要文本，从 query_embeddings 还原困难。
        # 简化：用 "" 作为 query，让 fallback_fn 用它去搜 metadata 里的 summary/tags。
        query_text = ""  # 实际 query 由调用方在 fallback_fn 内部从 query 上下文传入
        try:
            rows = self._fallback_fn(query_text, **self._fallback_kwargs) if self._fallback_fn else []
        except Exception:
            rows = []
        # 包装成 ChromaDB 兼容结构
        ids = [[r.get("id") for r in rows]] if rows else [[]]
        documents = [[r.get("summary") or r.get("headline") or "" for r in rows]] if rows else [[]]
        metadatas = [[
            {k: v for k, v in r.items() if k in (
                "id", "memory_type", "project_id", "tags", "keywords",
                "summary", "headline", "importance_score", "source", "created_at",
            )}
            for r in rows
        ]] if rows else [[]]
        # 距离用 1.0 - importance 模拟（importance 越高距离越小）
        distances = [[
            max(0.0, 1.0 - float(r.get("importance_score", 0.5) or 0.5))
            for r in rows
        ]] if rows else [[]]
        return {
            "ids": ids,
            "documents": documents,
            "metadatas": metadatas,
            "distances": distances,
        }

    def get(self, ids: List[str]) -> Dict[str, Any]:
        with self._lock:
            return self._collection.get(ids=ids)

    def delete(self, ids: List[str]) -> None:
        with self._lock:
            self._collection.delete(ids=ids)

    def count(self) -> int:
        with self._lock:
            return self._collection.count()

    def health_check(self, meta_store=None) -> Dict[str, Any]:
        """v2.2 P1-5：健康检查。

        Returns:
            {
                "chroma": "ok" | "down",
                "sqlite": "ok" | "down",
                "mode": "normal" | "fallback",
                "details": {...},
            }
        """
        result: Dict[str, Any] = {
            "chroma": "unknown",
            "sqlite": "unknown",
            "mode": "normal",
            "details": {},
        }
        # ChromaDB 检测
        try:
            cnt = self.count()
            result["chroma"] = "ok"
            result["details"]["chroma_count"] = cnt
        except Exception as e:
            result["chroma"] = "down"
            result["details"]["chroma_error"] = str(e)

        # SQLite 检测
        if meta_store is not None:
            try:
                row = meta_store.query_one("SELECT COUNT(*) AS c FROM memory_lifecycle")
                result["sqlite"] = "ok"
                result["details"]["sqlite_count"] = row.get("c", 0) if row else 0
            except Exception as e:
                result["sqlite"] = "down"
                result["details"]["sqlite_error"] = str(e)

        # 模式判定
        if result["chroma"] == "down":
            result["mode"] = "fallback"
        return result
