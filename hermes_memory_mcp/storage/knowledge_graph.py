"""NetworkX 知识图谱封装 + 跨项目链接支持。"""

import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple

import networkx as nx


class KnowledgeGraphStore:
    """线程安全的知识图谱封装。

    节点 = 实体或关键词
    边   = 共现/语义关系，weight + memory_id
    """

    def __init__(self):
        self._lock = threading.RLock()
        self.kg: nx.DiGraph = nx.DiGraph()

    # ---------- 加载/重建 ----------
    def load(self, rows: Iterable[Tuple[str, str, str, float, str]]) -> None:
        """从 DB 行加载：(source, target, relation, weight, memory_id)"""
        with self._lock:
            self.kg.clear()
            for source, target, relation, weight, mem_id in rows:
                self.kg.add_node(source, memory_id=mem_id)
                self.kg.add_node(target, memory_id=mem_id)
                self.kg.add_edge(
                    source, target,
                    relation=relation, weight=weight, memory_id=mem_id,
                )

    def clear(self) -> None:
        with self._lock:
            self.kg.clear()

    # ---------- 增删 ----------
    def add_node(self, node: str, **attrs: Any) -> None:
        with self._lock:
            self.kg.add_node(node, **attrs)

    def add_edge(self, source: str, target: str, **attrs: Any) -> None:
        with self._lock:
            self.kg.add_edge(source, target, **attrs)

    def add_co_occurs_chain(self, items: List[str], memory_id: str, timestamp: str) -> List[Tuple[str, str, str, float, str]]:
        """为 items 建立共现链，返回 (source, target, relation, weight, memory_id) 列表。"""
        rows: List[Tuple[str, str, str, float, str]] = []
        with self._lock:
            for i, node in enumerate(items):
                self.kg.add_node(node, memory_id=memory_id)
                if i > 0:
                    prev = items[i - 1]
                    self.kg.add_edge(prev, node, relation="co_occurs", weight=1.0, memory_id=memory_id)
                    rows.append((prev, node, "co_occurs", 1.0, memory_id))
        return rows

    def remove_memory(self, memory_id: str) -> int:
        """移除与某 memory_id 相关的所有节点/边。"""
        removed = 0
        with self._lock:
            edges_to_remove = [
                (u, v) for u, v, d in self.kg.edges(data=True)
                if d.get("memory_id") == memory_id
            ]
            for u, v in edges_to_remove:
                self.kg.remove_edge(u, v)
                removed += 1
            # 清理孤立节点
            for n in list(self.kg.nodes()):
                if self.kg.degree(n) == 0 and self.kg.nodes[n].get("memory_id") == memory_id:
                    self.kg.remove_node(n)
        return removed

    # ---------- 查 ----------
    def neighbors(self, node: str) -> List[str]:
        with self._lock:
            if node in self.kg:
                return list(self.kg.neighbors(node))
            return []

    def edge_data(self, source: str, target: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self.kg.get_edge_data(source, target)

    def has_node(self, node: str) -> bool:
        with self._lock:
            return node in self.kg

    def nodes_count(self) -> int:
        with self._lock:
            return self.kg.number_of_nodes()

    def edges_count(self) -> int:
        with self._lock:
            return self.kg.number_of_edges()

    def related_memories(self, keywords: List[str], exclude_id: str, limit: int = 3) -> List[Dict[str, Any]]:
        """通过前 N 个关键词的邻居节点找到关联 memory_id。"""
        seen: set = set()
        out: List[Dict[str, Any]] = []
        with self._lock:
            for kw in keywords[:3]:
                if kw not in self.kg:
                    continue
                for nb in list(self.kg.neighbors(kw))[:2]:
                    edge = self.kg.get_edge_data(kw, nb)
                    if not edge:
                        continue
                    rid = edge.get("memory_id")
                    if not rid or rid == exclude_id or rid in seen:
                        continue
                    seen.add(rid)
                    out.append(
                        {
                            "id": rid,
                            "relation": edge.get("relation", "related"),
                            "via": kw,
                        }
                    )
                    if len(out) >= limit:
                        return out
        return out
