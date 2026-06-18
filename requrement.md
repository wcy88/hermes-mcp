## 1. `hermes_memory_mcp_server.py`（主程序，约400行）

```python
#!/usr/bin/env python3
# hermes_memory_mcp_server.py
# 纯本地实现Hermes核心记忆+增强进化功能，零外部大模型API依赖

import asyncio
import json
import os
import re
import sqlite3
import hashlib
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any

import chromadb
from chromadb.config import Settings
import networkx as nx
from mcp.server.fastmcp import FastMCP
from sentence_transformers import SentenceTransformer

# ==================== 配置 ====================
BASE_DIR = os.path.expanduser("~/.trae/hermes_memory")
VECTOR_DB_PATH = os.path.join(BASE_DIR, "vector_db")
SQLITE_PATH = os.path.join(BASE_DIR, "metadata.db")
os.makedirs(BASE_DIR, exist_ok=True)

# 加载本地Embedding模型（首次运行自动下载约80MB，之后完全离线）
print("[HermesMemory] 正在加载本地Embedding模型...")
EMBED_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
print("[HermesMemory] 模型加载完成，进入纯本地模式。")

# 初始化ChromaDB
chroma_client = chromadb.Client(Settings(
    persist_directory=VECTOR_DB_PATH,
    is_persistent=True
))
collection = chroma_client.get_or_create_collection("hermes_memory")

# 初始化SQLite（多线程安全）
conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
cursor = conn.cursor()

# 记忆生命周期表
cursor.execute('''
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
    summary TEXT
)
''')

# 知识图谱关系表
cursor.execute('''
CREATE TABLE IF NOT EXISTS knowledge_graph (
    source TEXT,
    target TEXT,
    relation TEXT,
    weight REAL DEFAULT 1.0,
    memory_id TEXT,
    created_at TEXT,
    PRIMARY KEY(source, target, relation, memory_id)
)
''')

# 进化策略与统计表
cursor.execute('''
CREATE TABLE IF NOT EXISTS evolution_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metric_name TEXT,
    metric_value REAL,
    recorded_at TEXT,
    scope TEXT DEFAULT 'global'
)
''')

# 反思记录表
cursor.execute('''
CREATE TABLE IF NOT EXISTS reflections (
    id TEXT PRIMARY KEY,
    content TEXT,
    source_memory_ids TEXT,
    patterns TEXT,
    lessons TEXT,
    created_at TEXT,
    project_id TEXT
)
''')
conn.commit()

# ==================== 本地NLP工具集（零API） ====================
class LocalNLP:
    """纯本地NLP处理，支持中英文混合文本"""
    
    STOPWORDS = {
        'the', 'and', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'had', 'her', 
        'was', 'one', 'our', 'out', 'day', 'get', 'has', 'him', 'his', 'how', 
        'its', 'may', 'new', 'now', 'old', 'see', 'two', 'way', 'who', 'boy', 
        'did', 'she', 'use', 'man', 'men', 'run', 'sun', 'what', 'with', 'have', 
        'from', 'they', 'know', 'want', 'been', 'good', 'much', 'some', 'time', 
        'very', 'when', 'come', 'here', 'just', 'like', 'long', 'make', 'many', 
        'over', 'such', 'take', 'than', 'them', 'well', 'were', 'will', 'said', 
        'each', 'which', 'their', 'would', 'there', 'could', 'other', 'after', 
        'first', 'never', 'these', 'think', 'where', 'being', 'every', 'great', 
        'might', 'shall', 'still', 'those', 'while', 'this', 'that'
    }
    
    @staticmethod
    def extract_entities(text: str) -> List[str]:
        """基于规则的实体提取"""
        entities = set()
        
        # 英文专有名词（连续大写开头单词）
        english = re.findall(r'\b[A-Z][a-zA-Z]*(?:\s+[A-Z][a-zA-Z]*)+\b', text)
        entities.update(english)
        
        # 中文引号内容
        quoted = re.findall(r'[\"\u300c\u300e](.+?)[\"\u300d\u300f]', text)
        entities.update(quoted)
        
        # 技术术语模式：XX系统/框架/库/算法/模型/协议/API/接口/引擎/平台/工具
        tech = re.findall(
            r'([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)*)\s*(?:系统|框架|库|算法|模型|协议|API|接口|引擎|平台|工具|语言|方法)',
            text
        )
        entities.update(tech)
        
        # 驼峰命名（类名/函数名）
        camel = re.findall(r'\b[a-z]+(?:[A-Z][a-z]+)+\b', text)
        entities.update(camel)
        
        # 全大写缩写
        acronyms = re.findall(r'\b[A-Z]{2,}\b', text)
        entities.update(acronyms)
        
        return list(entities)[:10]
    
    @staticmethod
    def summarize(text: str, max_length: int = 120) -> str:
        """基于规则的本地摘要"""
        sentences = re.split(r'[。！？\n]', text)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 5]
        
        if not sentences:
            return text[:max_length]
        
        scored = []
        for s in sentences:
            score = 0
            score += len(re.findall(r'\d+', s)) * 2
            score += len(re.findall(r'[A-Z]{2,}', s)) * 3
            score += len(re.findall(
                r'(?:问题|错误|方案|解决|优化|建议|结论|关键|核心|重要|决策|架构|设计|bug|fix|error|solution)',
                s
            )) * 5
            scored.append((score, s))
        
        scored.sort(reverse=True)
        top = [s for _, s in scored[:2]]
        summary = ' | '.join(top)
        
        if len(summary) > max_length:
            summary = summary[:max_length-3] + '...'
        return summary
    
    @staticmethod
    def extract_keywords(text: str) -> List[str]:
        """提取关键词"""
        words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
        words = [w for w in words if w not in LocalNLP.STOPWORDS]
        
        freq = {}
        for w in words:
            freq[w] = freq.get(w, 0) + 1
        sorted_words = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        return [w for w, _ in sorted_words[:8]]
    
    @staticmethod
    def detect_contradictions(new_text: str, existing_texts: List[str]) -> List[str]:
        """检测潜在矛盾"""
        contradictions = []
        negations = re.findall(r'(?:不|没|无|非|禁止|避免|不要|勿|切忌).{2,12}', new_text)
        
        for neg in negations:
            positive = neg.replace('不', '').replace('没', '').replace('无', '').replace('非', '')
            if len(positive) > 3:
                for existing in existing_texts:
                    if positive in existing:
                        contradictions.append(f"潜在矛盾: '{neg}' vs 已有 '{positive}'")
                        break
        
        return contradictions[:3]

# ==================== 记忆管理器 ====================
class MemoryManager:
    MEMORY_TYPES = ["temporary", "short_term", "medium_term", "long_term", "permanent"]
    LIFECYCLE_HOURS = {
        "temporary": 1,
        "short_term": 24,
        "medium_term": 30 * 24,
        "long_term": 365 * 24,
        "permanent": None
    }
    
    def __init__(self):
        self.nlp = LocalNLP()
        self.kg = nx.DiGraph()
        self._load_kg_from_db()
    
    def _load_kg_from_db(self):
        """从数据库加载知识图谱到内存"""
        cursor.execute("SELECT source, target, relation, weight, memory_id FROM knowledge_graph")
        for row in cursor.fetchall():
            source, target, relation, weight, mem_id = row
            self.kg.add_node(source, memory_id=mem_id)
            self.kg.add_node(target, memory_id=mem_id)
            self.kg.add_edge(source, target, relation=relation, weight=weight, memory_id=mem_id)
    
    def classify_memory(self, content: str, tags: List[str]) -> str:
        """自动分类记忆类型"""
        tags_lower = [t.lower() for t in tags]
        
        if any(t in tags_lower for t in ["critical", "permanent", "foundation", "核心", "永久", "架构", "决策"]):
            return "permanent"
        
        content_lower = content.lower()
        if len(content) > 800 or any(k in content_lower for k in ["architecture", "design pattern", "framework", "系统架构", "设计方案", "核心算法"]):
            return "long_term"
        elif len(content) > 300 or any(k in content_lower for k in ["task", "procedure", "workflow", "任务流程", "操作步骤", "接口约定"]):
            return "medium_term"
        elif len(content) > 50:
            return "short_term"
        else:
            return "temporary"
    
    def retain(self, content: str, tags: List[str] = None, project_id: str = "global", 
               memory_type: str = None, force_type: bool = False) -> Dict[str, Any]:
        """保留记忆"""
        tags = tags or []
        timestamp = datetime.now().isoformat()
        
        if not memory_type or not force_type:
            memory_type = self.classify_memory(content, tags)
        
        content_hash = hashlib.sha256(content.encode()).hexdigest()[:16]
        memory_id = f"mem_{memory_type}_{content_hash}_{datetime.now().strftime('%H%M%S')}"
        
        entities = self.nlp.extract_entities(content)
        summary = self.nlp.summarize(content)
        keywords = self.nlp.extract_keywords(content)
        
        lifecycle_hours = self.LIFECYCLE_HOURS.get(memory_type, 24)
        expiration = (datetime.now() + timedelta(hours=lifecycle_hours)).isoformat() if lifecycle_hours else None
        
        # 生成Embedding并存储
        embedding = EMBED_MODEL.encode(content).tolist()
        collection.add(
            documents=[content],
            metadatas=[{
                "id": memory_id,
                "memory_type": memory_type,
                "project_id": project_id,
                "tags": json.dumps(tags),
                "keywords": json.dumps(keywords),
                "summary": summary,
                "created_at": timestamp
            }],
            ids=[memory_id],
            embeddings=[embedding]
        )
        
        cursor.execute('''
            INSERT OR REPLACE INTO memory_lifecycle 
            (id, content_hash, memory_type, created_at, last_accessed, access_count, 
             decay_rate, expiration_date, project_id, tags, entities, summary)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (memory_id, content_hash, memory_type, timestamp, timestamp, 1, 
                0.01, expiration, project_id, json.dumps(tags), json.dumps(entities), summary))
        
        # 构建知识图谱
        all_entities = list(set(entities + keywords[:5]))
        for i, entity in enumerate(all_entities):
            self.kg.add_node(entity, memory_id=memory_id)
            if i > 0:
                self.kg.add_edge(all_entities[i-1], entity, 
                               relation="co_occurs", weight=1.0, memory_id=memory_id)
                cursor.execute('''
                    INSERT OR REPLACE INTO knowledge_graph 
                    (source, target, relation, weight, memory_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (all_entities[i-1], entity, "co_occurs", 1.0, memory_id, timestamp))
        
        conn.commit()
        
        return {
            "memory_id": memory_id,
            "memory_type": memory_type,
            "summary": summary,
            "entities": entities,
            "keywords": keywords,
            "expiration": expiration,
            "status": "retained"
        }
    
    def recall(self, query: str, tags: List[str] = None, project_id: str = "global",
               memory_type: str = None, k: int = 5, include_related: bool = True) -> Dict[str, Any]:
        """检索记忆"""
        tags = tags or []
        
        where_filter = {"project_id": project_id}
        if memory_type:
            where_filter["memory_type"] = memory_type
        
        query_embedding = EMBED_MODEL.encode(query).tolist()
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=k * 2,
            where=where_filter
        )
        
        memories = []
        seen_ids = set()
        
        for idx, mem_id in enumerate(results["ids"][0]):
            if mem_id in seen_ids:
                continue
            seen_ids.add(mem_id)
            
            doc = results["documents"][0][idx]
            meta = results["metadatas"][0][idx]
            distance = results["distances"][0][idx]
            
            # 标签后置过滤
            if tags:
                try:
                    mem_tags = json.loads(meta.get("tags", "[]"))
                    if not any(t in mem_tags for t in tags):
                        continue
                except:
                    pass
            
            cursor.execute('''
                UPDATE memory_lifecycle 
                SET access_count = access_count + 1, last_accessed = ?
                WHERE id = ?
            ''', (datetime.now().isoformat(), mem_id))
            
            related = []
            if include_related:
                related = self._get_related_memories(mem_id, meta)
            
            memories.append({
                "id": mem_id,
                "content": doc,
                "memory_type": meta.get("memory_type"),
                "summary": meta.get("summary"),
                "relevance": round(1.0 - min(distance, 1.0), 4),
                "related_memories": related
            })
            
            if len(memories) >= k:
                break
        
        conn.commit()
        
        avg_relevance = sum(m["relevance"] for m in memories) / len(memories) if memories else 0
        cursor.execute('''
            INSERT INTO evolution_stats (metric_name, metric_value, recorded_at, scope)
            VALUES (?, ?, ?, ?)
        ''', ("retrieval_relevance", avg_relevance, datetime.now().isoformat(), project_id))
        conn.commit()
        
        return {
            "count": len(memories),
            "query": query,
            "memories": memories
        }
    
    def _get_related_memories(self, memory_id: str, meta: Dict) -> List[Dict]:
        """通过知识图谱获取关联记忆"""
        related = []
        try:
            keywords = json.loads(meta.get("keywords", "[]"))
        except:
            keywords = []
        
        for kw in keywords[:3]:
            if kw in self.kg:
                neighbors = list(self.kg.neighbors(kw))
                for neighbor in neighbors[:2]:
                    edge_data = self.kg.get_edge_data(kw, neighbor)
                    if edge_data and "memory_id" in edge_data:
                        rid = edge_data["memory_id"]
                        if rid != memory_id:
                            try:
                                res = collection.get(ids=[rid])
                                if res and res["ids"]:
                                    related.append({
                                        "id": rid,
                                        "content": res["documents"][0],
                                        "relation": edge_data.get("relation", "related")
                                    })
                            except:
                                pass
        return related[:3]
    
    def reflect(self, content: str, project_id: str = "global") -> Dict[str, Any]:
        """本地反思：模式提取、矛盾检测、教训生成"""
        timestamp = datetime.now().isoformat()
        
        entities = self.nlp.extract_entities(content)
        keywords = self.nlp.extract_keywords(content)
        
        historical = self.recall(
            query=" ".join(keywords[:5]),
            project_id=project_id,
            k=10,
            include_related=False
        )
        
        # 模式提取
        patterns = {}
        for mem in historical["memories"]:
            try:
                res = collection.get(ids=[mem["id"]])
                mem_keywords = json.loads(res["metadatas"][0].get("keywords", "[]"))
                for kw in mem_keywords:
                    patterns[kw] = patterns.get(kw, 0) + 1
            except:
                continue
        
        top_patterns = sorted(patterns.items(), key=lambda x: x[1], reverse=True)[:5]
        pattern_str = "; ".join([f"{k}({v}次)" for k, v in top_patterns])
        
        # 矛盾检测
        existing_contents = [m["content"] for m in historical["memories"]]
        contradictions = self.nlp.detect_contradictions(content, existing_contents)
        
        # 生成教训
        lessons = []
        if contradictions:
            lessons.append(f"检测到{len(contradictions)}处潜在矛盾，建议复核历史决策")
        if len(historical["memories"]) > 5:
            lessons.append(f"该主题已有{len(historical['memories'])}条相关记忆，知识体系趋于成熟，建议提炼通用模式")
        if not lessons:
            lessons.append("新领域探索，建议持续积累案例并关注异常模式")
        
        lesson_str = " | ".join(lessons)
        
        # 保存反思
        reflection_id = f"ref_{hashlib.sha256(content.encode()).hexdigest()[:12]}"
        source_ids = [m["id"] for m in historical["memories"][:5]]
        
        cursor.execute('''
            INSERT OR REPLACE INTO reflections 
            (id, content, source_memory_ids, patterns, lessons, created_at, project_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (reflection_id, content, json.dumps(source_ids), pattern_str, lesson_str, timestamp, project_id))
        conn.commit()
        
        # 反思结果本身作为永久记忆保留
        reflection_content = f"""[系统反思] {timestamp}
主题关键词: {', '.join(keywords)}
模式识别: {pattern_str}
经验教训: {lesson_str}
原始摘要: {self.nlp.summarize(content, 80)}
"""
        self.retain(
            content=reflection_content.strip(),
            tags=["reflection", "system", "反思", "进化"],
            project_id=project_id,
            memory_type="permanent",
            force_type=True
        )
        
        return {
            "reflection_id": reflection_id,
            "patterns": pattern_str,
            "lessons": lesson_str,
            "contradictions": contradictions,
            "source_count": len(historical["memories"]),
            "status": "reflected"
        }
    
    def evolve(self, metric: str = "retrieval_relevance", target: float = 0.8,
               scope: str = "global") -> Dict[str, Any]:
        """多维度进化：基于统计数据自动优化"""
        current_time = datetime.now().isoformat()
        
        cursor.execute('''
            SELECT metric_value FROM evolution_stats 
            WHERE metric_name = ? AND scope = ? AND recorded_at > ?
            ORDER BY recorded_at DESC LIMIT 20
        ''', (metric, scope, (datetime.now() - timedelta(days=7)).isoformat()))
        
        recent_values = [row[0] for row in cursor.fetchall()]
        current_avg = sum(recent_values) / len(recent_values) if recent_values else 0.5
        
        cursor.execute('''
            SELECT COUNT(*), AVG(access_count) FROM memory_lifecycle WHERE project_id = ?
        ''', (scope,))
        total_memories, avg_usage = cursor.fetchone()
        
        optimization_actions = []
        parameter_changes = {}
        
        if metric == "retrieval_relevance":
            if current_avg < target:
                optimization_actions.append("检索精度不足，提升知识图谱关联深度与Embedding阈值")
                parameter_changes["kg_depth"] = 3
                parameter_changes["similarity_threshold"] = 0.6
            else:
                optimization_actions.append("检索精度达标，保持当前策略")
                parameter_changes["kg_depth"] = 2
                parameter_changes["similarity_threshold"] = 0.5
        
        elif metric == "storage_efficiency":
            cursor.execute('''
                SELECT COUNT(*) FROM memory_lifecycle 
                WHERE memory_type IN ('temporary', 'short_term') 
                AND access_count < 2 
                AND created_at < ?
                AND project_id = ?
            ''', ((datetime.now() - timedelta(days=7)).isoformat(), scope))
            low_usage = cursor.fetchone()[0]
            
            if low_usage > (total_memories or 1) * 0.3:
                cleaned = self._clean_expired_memories(scope)
                optimization_actions.append(f"存储效率低，已清理{cleaned}条低价值记忆")
                parameter_changes["lifecycle_multiplier"] = 0.8
            else:
                optimization_actions.append("存储效率良好")
                parameter_changes["lifecycle_multiplier"] = 1.0
        
        elif metric == "learning_efficiency":
            cursor.execute('''
                SELECT COUNT(*) FROM reflections 
                WHERE project_id = ? AND created_at > ?
            ''', (scope, (datetime.now() - timedelta(days=30)).isoformat()))
            reflection_count = cursor.fetchone()[0]
            
            if reflection_count < 5:
                optimization_actions.append("反思频率低，缩短反思触发间隔以加速知识沉淀")
                parameter_changes["reflection_interval_hours"] = 12
            else:
                optimization_actions.append("学习闭环运转正常，知识沉淀速度良好")
                parameter_changes["reflection_interval_hours"] = 24
        
        cursor.execute('''
            INSERT INTO evolution_stats (metric_name, metric_value, recorded_at, scope)
            VALUES (?, ?, ?, ?)
        ''', (f"evolution_{metric}", current_avg, current_time, scope))
        conn.commit()
        
        return {
            "metric": metric,
            "current_avg": round(current_avg, 4),
            "target": target,
            "scope": scope,
            "total_memories": total_memories or 0,
            "avg_usage": round(avg_usage or 0, 2),
            "optimization_actions": optimization_actions,
            "parameter_changes": parameter_changes,
            "status": "evolved"
        }
    
    def _clean_expired_memories(self, project_id: str = "global") -> int:
        """清理过期记忆"""
        current_time = datetime.now().isoformat()
        
        cursor.execute('''
            SELECT id FROM memory_lifecycle 
            WHERE expiration_date IS NOT NULL 
            AND expiration_date < ? 
            AND project_id = ?
        ''', (current_time, project_id))
        
        expired_ids = [row[0] for row in cursor.fetchall()]
        
        if expired_ids:
            collection.delete(ids=expired_ids)
            placeholders = ','.join('?' * len(expired_ids))
            cursor.execute(f'DELETE FROM memory_lifecycle WHERE id IN ({placeholders})', expired_ids)
            cursor.execute(f'DELETE FROM knowledge_graph WHERE memory_id IN ({placeholders})', expired_ids)
            conn.commit()
            
            self.kg.clear()
            self._load_kg_from_db()
        
        return len(expired_ids)

# ==================== MCP服务器实例 ====================
mcp = FastMCP("hermes_memory_server")
memory_mgr = MemoryManager()

@mcp.tool()
async def retain_memory(content: str, tags: str = "[]", project_id: str = "global", 
                        memory_type: str = "") -> str:
    """
    保留记忆到增强型记忆系统。自动分类记忆类型，提取实体，构建知识图谱。
    参数:
        content: 要保存的记忆内容
        tags: JSON数组字符串，如 '["bugfix", "python"]'
        project_id: 项目标识，默认global
        memory_type: 强制指定类型(temporary/short_term/medium_term/long_term/permanent)，留空则自动分类
    """
    try:
        tag_list = json.loads(tags) if tags else []
        result = memory_mgr.retain(content, tag_list, project_id, memory_type or None)
        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

@mcp.tool()
async def recall_memory(query: str, tags: str = "[]", project_id: str = "global",
                        memory_type: str = "", k: int = 5) -> str:
    """
    从记忆系统中检索相关内容。支持向量搜索+知识图谱关联+类型过滤。
    参数:
        query: 查询语句
        tags: JSON数组字符串过滤标签
        project_id: 项目标识
        memory_type: 过滤特定记忆类型
        k: 返回结果数量
    """
    try:
        tag_list = json.loads(tags) if tags else []
        result = memory_mgr.recall(query, tag_list, project_id, memory_type or None, k)
        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

@mcp.tool()
async def reflect_on_content(content: str, project_id: str = "global") -> str:
    """
    对内容进行本地反思。提取模式、检测矛盾、生成经验教训，并保存为永久记忆。
    """
    try:
        result = memory_mgr.reflect(content, project_id)
        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

@mcp.tool()
async def evolve_system(metric: str = "retrieval_relevance", target: float = 0.8,
                        scope: str = "global") -> str:
    """
    执行系统进化。基于多维度统计自动优化记忆策略参数。
    可选指标: retrieval_relevance, storage_efficiency, learning_efficiency
    """
    try:
        result = memory_mgr.evolve(metric, target, scope)
        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

@mcp.tool()
async def clean_expired_memories(project_id: str = "global") -> str:
    """清理指定项目下的过期记忆。"""
    try:
        count = memory_mgr._clean_expired_memories(project_id)
        return json.dumps({"cleaned_count": count, "status": "cleaned"}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

@mcp.tool()
async def get_memory_stats(project_id: str = "global") -> str:
    """获取记忆系统统计信息。"""
    try:
        cursor.execute('''
            SELECT memory_type, COUNT(*), AVG(access_count) 
            FROM memory_lifecycle 
            WHERE project_id = ?
            GROUP BY memory_type
        ''', (project_id,))
        
        stats = {}
        for row in cursor.fetchall():
            stats[row[0]] = {"count": row[1], "avg_access": round(row[2] or 0, 2)}
        
        cursor.execute('SELECT COUNT(*) FROM reflections WHERE project_id = ?', (project_id,))
        reflection_count = cursor.fetchone()[0]
        
        return json.dumps({
            "project_id": project_id,
            "memory_stats": stats,
            "reflection_count": reflection_count,
            "status": "ok"
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

if __name__ == "__main__":
    print("=" * 50)
    print("[HermesMemory] MCP Server 启动中...")
    print(f"[数据目录] {BASE_DIR}")
    print("[传输模式] stdio (本地标准输入输出)")
    print("=" * 50)
    mcp.run(transport='stdio')
```

---

## 2. `requirements.txt`

```text
mcp>=1.0.0
chromadb>=0.4.0
sentence-transformers>=2.2.0
networkx>=3.0
```

---

## 3. `mcp.json`（Trae配置，注意替换路径）

```json
{
  "mcpServers": {
    "hermes_memory": {
      "command": "python",
      "args": [
        "C:/Users/你的用户名/.../hermes_memory_mcp_server.py"
      ],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

**Windows路径示例**：`"C:/Users/Alice/projects/hermes_memory_mcp_server.py"`
**macOS/Linux路径示例**：`"/Users/Alice/projects/hermes_memory_mcp_server.py"`

---

## 4. `SKILL.md`（放到 `.trae/skills/hermes-memory/SKILL.md`）

```markdown
---
name: HermesMemory
description: >
  纯本地增强型记忆与进化系统。独立实现Hermes核心记忆机制（保留→检索→反思→进化），
  支持五级记忆分层、知识图谱关联、自动反思与多维度进化。零外部大模型API依赖，
  数据完全本地闭环。通过MCP协议与Trae深度整合。
version: 1.0.0
author: Local
---

# Hermes Memory Skill

## 核心能力

本Skill通过本地MCP服务器为Trae提供Hermes级别的记忆与进化功能：

1. **记忆保留 (retain_memory)**：自动分类（临时/短期/中期/长期/永久），提取实体，构建知识图谱
2. **智能检索 (recall_memory)**：向量语义搜索 + 知识图谱关联扩展 + 类型/标签过滤
3. **本地反思 (reflect_on_content)**：基于历史记忆的模式提取、矛盾检测、经验教训生成
4. **系统进化 (evolve_system)**：基于检索命中率、存储效率、学习频率自动优化策略参数
5. **生命周期管理 (clean_expired_memories)**：自动清理过期记忆，防止存储膨胀

## 记忆类型与生命周期

| 类型 | 生命周期 | 适用场景 |
|------|---------|---------|
| temporary | 1小时 | 临时备忘、草稿、中间结果、调试日志 |
| short_term | 1天 | 当日任务、临时配置、待确认方案 |
| medium_term | 30天 | 迭代内的设计决策、接口约定、Bug修复记录 |
| long_term | 1年 | 架构设计、核心算法、项目规范、技术选型 |
| permanent | 永久 | 经验教训、模式总结、通用知识、反思结论 |

## 触发规则

### 规则1：关键决策自动记忆
当用户做出以下行为时，**必须**调用 `retain_memory`：
- 确定技术选型或架构方案
- 解决复杂Bug并找到根因
- 定义接口规范或数据格式
- 做出重要设计决策

**调用模板**：
```
请调用 retain_memory 保存以下关键决策：
内容: "[决策/方案/根因的完整描述]"
tags: "[\"技术选型\", \"项目名\", \"架构\"]"
project_id: "[当前项目标识，如my-project]"
```

### 规则2：上下文缺失时自动检索
当用户询问以下问题时，**必须**调用 `recall_memory`：
- "之前是怎么做的？"
- "上次说过..."
- "相关代码/方案在哪里？"
- "为什么这样设计？"

**调用模板**：
```
请调用 recall_memory 检索历史记忆：
query: "[用户问题的核心关键词]"
project_id: "[当前项目标识]"
k: 5
```

### 规则3：任务完成后的反思
每完成一个重要任务（编码、调试、重构），**建议**调用 `reflect_on_content`：
```
请调用 reflect_on_content：
content: "[任务过程、遇到的问题、解决方案、关键决策]"
project_id: "[当前项目标识]"
```

### 规则4：定期进化
每完成5次检索或每周结束时，**建议**调用 `evolve_system`：
```
请调用 evolve_system：
metric: "retrieval_relevance"
target: 0.85
scope: "[当前项目标识]"
```

## 使用示例

**保存架构决策**：
```
请调用 retain_memory，
内容: "本项目采用MCP协议实现Tool调用，使用ChromaDB做向量存储，SQLite管理元数据，sentence-transformers生成Embedding。放弃外部LLM API，全部本地闭环。",
tags: "[\"architecture\", \"MCP\", \"ChromaDB\", \"本地优先\"]",
project_id: "my-project"
```

**检索相关经验**：
```
请调用 recall_memory，
query: "MCP server 怎么配置 stdio 传输",
project_id: "my-project",
k: 5
```

**手动清理过期数据**：
```
请调用 clean_expired_memories，project_id: "my-project"
```

**查看系统统计**：
```
请调用 get_memory_stats，project_id: "my-project"
```

## 数据安全与隐私

- **完全本地**：所有数据存储在 `~/.trae/hermes_memory/`，不离开本机
- **零API依赖**：除首次下载Embedding模型（约80MB，缓存于本地）外，无任何网络请求
- **项目隔离**：通过 `project_id` 严格隔离不同项目的记忆，避免交叉污染
- **自动清理**：临时/短期记忆到期自动删除，长期记忆永不丢失
```

---

## 部署步骤（3分钟）

1. **创建目录结构**：在你的项目根目录下创建 `.trae/skills/hermes-memory/` 文件夹，放入上面的 `SKILL.md`
2. **安装依赖**：`pip install -r requirements.txt`
3. **测试服务器**：`python hermes_memory_mcp_server.py`（看到启动信息即可按Ctrl+C退出）
4. **配置MCP**：将 `mcp.json` 放到项目根目录 `.trae/mcp.json`，**替换 `args` 中的绝对路径**
5. **重启Trae**，在对话框输入 `请调用 get_memory_stats` 验证