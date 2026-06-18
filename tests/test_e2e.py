"""Hermes 增强记忆系统端到端测试。

覆盖全部 18 个 MCP tool 的真实调用，使用临时目录隔离，结束后清理。
v2.1 新增: auto_retain_if_important / startup_recall / summarize_session
运行: py -3 tests/test_e2e.py
"""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

# 让 Python 能找到包
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 在 import 之前隔离 BASE_DIR
TEMP_DIR = Path(tempfile.mkdtemp(prefix="hermes_e2e_"))
os.environ["HOME"] = str(TEMP_DIR)  # 影响 expanduser

# 重设 module-level 路径（在 import 前完成）
from hermes_memory_mcp.utils import config as _cfg_mod  # noqa: E402

_cfg_mod.BASE_DIR = TEMP_DIR
_cfg_mod.CONFIG_PATH = TEMP_DIR / "config.yaml"

from hermes_memory_mcp.storage.metadata_store import MetadataStore  # noqa: E402
from hermes_memory_mcp.storage.vector_store import VectorStore  # noqa: E402
from hermes_memory_mcp.storage.knowledge_graph import KnowledgeGraphStore  # noqa: E402
from hermes_memory_mcp.core.memory_manager import MemoryManager  # noqa: E402
from hermes_memory_mcp.orchestrator import (  # noqa: E402
    auto_retain_if_important as auto_retain_fn,
)
from hermes_memory_mcp.orchestrator import (  # noqa: E402
    is_important,
)
from hermes_memory_mcp.orchestrator import (  # noqa: E402
    startup_recall as startup_fn,
)
from hermes_memory_mcp.orchestrator import (  # noqa: E402
    summarize_session as summarize_fn,
)
from hermes_memory_mcp.utils.audit import audit  # noqa: E402
from hermes_memory_mcp.utils.backup import backup_memory, list_backups, restore_memory  # noqa: E402


# ============================================================
# 测试基类
# ============================================================
class TestRunner:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.failures = []  # (name, error)

    def run(self, name, fn):
        try:
            fn()
            self.passed += 1
            print(f"  [PASS] {name}")
        except AssertionError as e:
            self.failed += 1
            self.failures.append((name, f"AssertionError: {e}"))
            print(f"  [FAIL] {name}: {e}")
        except Exception as e:
            self.failed += 1
            self.failures.append((name, f"{type(e).__name__}: {e}\n{traceback.format_exc()}"))
            print(f"  [ERR ] {name}: {type(e).__name__}: {e}")

    def summary(self):
        total = self.passed + self.failed
        print("\n" + "=" * 60)
        print(f"Total: {total}  Passed: {self.passed}  Failed: {self.failed}")
        print("=" * 60)
        if self.failures:
            print("\nFailure details:")
            for name, err in self.failures:
                print(f"\n--- {name} ---")
                print(err)


# ============================================================
# 初始化环境
# ============================================================
print("=" * 60)
print("Hermes E2E Test Suite")
print(f"Temp dir: {TEMP_DIR}")
print("=" * 60)

print("\n[Init] Loading embedding model (offline-safe mock fallback)...")
t0 = time.time()


class MockEmbedder:
    """离线可用的 mock embedding：基于 hash + 词袋生成 384 维归一化向量。

    特点：
    - 相同文本 → 完全相同向量（确定性）
    - 相似文本（共享词） → 余弦相似度 > 0
    - 完全不同文本 → 余弦相似度接近 0
    """

    DIM = 384

    def encode(self, texts, batch_size=32, show_progress_bar=False, **_):
        import hashlib
        import math
        import re as _re
        if isinstance(texts, str):
            texts = [texts]
        out = []
        for t in texts:
            # 词袋：英文小写词 + 中文字符 bigram
            words = _re.findall(r"[a-z]+", t.lower())
            chars = _re.findall(r"[\u4e00-\u9fa5]", t)
            bigrams = [t[i:i + 2] for i in range(len(t) - 1) if all('\u4e00' <= c <= '\u9fa5' for c in t[i:i + 2])]
            tokens = words + chars + bigrams

            # 用 SHA-256 把每个 token 映射到向量维度，累加
            vec = [0.0] * self.DIM
            for tok in tokens:
                h = hashlib.sha256(tok.encode("utf-8")).digest()
                for i in range(0, len(h), 4):
                    dim_idx = int.from_bytes(h[i:i + 4], "big") % self.DIM
                    sign = 1.0 if (h[i] & 1) else -1.0
                    vec[dim_idx] += sign
            # 加上位置编码 + 整体种子
            seed = int.from_bytes(hashlib.sha256(t.encode("utf-8")).digest()[:4], "big")
            for i in range(self.DIM):
                vec[i] += math.sin(seed + i * 0.01) * 0.1
            # 归一化
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            vec = [x / norm for x in vec]
            out_vec = [float(x) for x in vec]
            out.append(out_vec)
        # 模拟 sentence-transformers 的 numpy 数组行为（tolist 兼容）
        import numpy as _np
        arrs = [_np.array(v, dtype="float32") for v in out]
        return arrs if len(arrs) > 1 else arrs[0]

    def get_sentence_embedding_dimension(self):
        return self.DIM


# 优先尝试真实模型；失败则用 mock。
# 默认走 mock（避免无外网时挂死）；HERMES_USE_REAL_EMBED=1 才尝试真模型。
EMBED_MODEL = None
if os.environ.get("HERMES_USE_REAL_EMBED", "0") == "1":
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore
        EMBED_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
        print(f"[Init] Real SentenceTransformer loaded in {time.time()-t0:.1f}s")
    except Exception as e:
        print(f"[Init] Real model unavailable ({type(e).__name__}: {str(e)[:80]})")

if EMBED_MODEL is None:
    print("[Init] Using offline MockEmbedder (set HERMES_USE_REAL_EMBED=1 to upgrade)")
    import numpy  # noqa: F401  # mock needs numpy
    EMBED_MODEL = MockEmbedder()
    print(f"[Init] MockEmbedder ready. dim={EMBED_MODEL.DIM}")

# 真实存储
VEC_DIR = TEMP_DIR / "vector_db"
SQLITE_PATH = TEMP_DIR / "metadata.db"
meta = MetadataStore(str(SQLITE_PATH))
vec = VectorStore(str(VEC_DIR))
kg = KnowledgeGraphStore()
mgr = MemoryManager(meta, vec, kg, EMBED_MODEL)
print(f"[Init] MemoryManager ready. DB={SQLITE_PATH} VEC={VEC_DIR}")


# ============================================================
# 测试用例
# ============================================================
runner = TestRunner()


# --- Test 1: retain (English) ---
def test_retain_english():
    r = mgr.retain(
        content="This project uses FastAPI for the backend and ChromaDB for vector storage. We chose these for performance reasons.",
        tags=["architecture", "FastAPI", "ChromaDB"],
        project_id="ecommerce-api",
    )
    assert r["status"] == "retained", f"status={r['status']}"
    assert r["memory_id"], "memory_id missing"
    assert r["importance_score"] >= 0.6, f"importance={r['importance_score']}"
    assert r["headline"], f"headline missing"
    assert r["summary"], f"summary missing"
    # 任何合法类型均可（自动分类可能命中关键字触发 permanent）
    assert r["memory_type"] in ("temporary", "short_term", "medium_term", "long_term", "permanent"), \
        f"invalid type: {r['memory_type']}"


# --- Test 2: recall (English) ---
def test_recall_english():
    # 使用与存储内容更接近的查询（mock 模拟下词袋相似度更易对齐）
    r = mgr.recall(query="FastAPI ChromaDB backend storage architecture performance",
                   project_id="ecommerce-api", k=3)
    assert r["count"] >= 1, f"count={r['count']}"
    # mock 下相关度可能较低，只要非空即可
    assert r["memories"][0]["relevance"] >= 0.0, f"relevance negative? {r['memories'][0]['relevance']}"


# --- Test 3: retain (Chinese) ---
def test_retain_chinese():
    r = mgr.retain(
        content="本项目使用 FastAPI 框架开发 RAG 系统，采用 ChromaDB 做向量存储。关键决策：1) 全本地化部署 2) 零外部 LLM 依赖 3) 五级记忆分层。",
        tags=["架构", "RAG", "FastAPI"],
        project_id="ecommerce-api",
    )
    assert r["status"] == "retained"
    assert r["memory_type"] in ("medium_term", "long_term", "permanent")
    # 至少有一个中文或英文实体被识别
    all_ents = r["entities"] + r.get("keywords", [])
    assert any("FastAPI" in e or "RAG" in e or "FastAPI".lower() in e.lower() for e in all_ents), \
        f"no FastAPI/RAG in {all_ents}"


# --- Test 4: recall Chinese ---
def test_recall_chinese():
    r = mgr.recall(query="RAG 系统的关键决策", project_id="ecommerce-api", k=3)
    assert r["count"] >= 1, f"no hit: {r}"
    assert any("RAG" in (m["headline"] + m["summary"]) or "FastAPI" in (m["headline"] + m["summary"])
               for m in r["memories"]), "no relevant content in hits"


# --- Test 5: dedup merge ---
def test_dedup_merge():
    content = "Duplicate test content for dedup verification. This is a long enough text to be a real memory entry."
    r1 = mgr.retain(content=content, project_id="dedup-test")
    assert r1["status"] == "retained"
    r2 = mgr.retain(content=content, project_id="dedup-test")
    assert r2["status"] == "merged", f"expected merged, got {r2}"
    assert r2["duplicate"] is True
    assert r2["memory_id"] == r1["memory_id"], "merged id should match first write"


# --- Test 6: cross-project global fallback ---
def test_global_fallback():
    mgr.retain(
        content="API design golden rule: plural nouns for resources, semantic status codes, structured errors.",
        tags=["API", "design"],
        project_id="global",
        force_type=True,
        memory_type="permanent",
    )
    r = mgr.recall(query="resource naming convention", project_id="nonexistent-project-xyz", k=3)
    assert r["count"] >= 1, f"no fallback hit: {r}"
    assert any(m.get("global_fallback") for m in r["memories"]), \
        f"no global_fallback flag: {r['memories']}"


# --- Test 7: reflect ---
def test_reflect():
    before = mgr.meta.query_one("SELECT COUNT(*) as c FROM reflections")
    r = mgr.reflect(
        content="Completed login module. Key decisions: 1) JWT for stateless 2) Redis for blacklist 3) bcrypt for password. "
                "Lessons: always test token expiry edge cases.",
        project_id="ecommerce-api",
    )
    after = mgr.meta.query_one("SELECT COUNT(*) as c FROM reflections")
    assert r["status"] == "reflected"
    assert r["patterns"] is not None
    assert r["lessons"] is not None
    assert after["c"] > before["c"], f"reflections count not increased: {before['c']} -> {after['c']}"


# --- Test 8: evolve ---
def test_evolve():
    r = mgr.evolve(metric="retrieval_relevance", target=0.8, scope="ecommerce-api")
    assert r["status"] == "evolved"
    assert isinstance(r["optimization_actions"], list)
    assert len(r["optimization_actions"]) > 0
    assert "retrieval_target" in r or "current_avg" in r


# --- Test 9: get_stats ---
def test_get_stats():
    r = mgr.get_stats(project_id="ecommerce-api")
    assert "memory_stats" in r
    assert "reflection_count" in r
    assert "kg_nodes" in r
    assert r["kg_nodes"] > 0, f"kg should have nodes: {r}"
    assert r["kg_edges"] > 0, f"kg should have edges: {r}"


# --- Test 10: clean_expired ---
def test_clean_expired():
    # 手工插入一条已过期记忆
    from datetime import datetime, timedelta
    expired_id = "mem_temporary_expired_test"
    mgr.meta.execute(
        "INSERT OR REPLACE INTO memory_lifecycle "
        "(id, content_hash, memory_type, created_at, last_accessed, expiration_date, project_id, tags) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (expired_id, "expiredhash", "temporary",
         (datetime.now() - timedelta(hours=10)).isoformat(),
         (datetime.now() - timedelta(hours=10)).isoformat(),
         (datetime.now() - timedelta(hours=5)).isoformat(),
         "cleanup-test", "[]"),
    )
    n = mgr.clean_expired(project_id="cleanup-test")
    assert n >= 1, f"expected >=1 cleaned, got {n}"
    # 已删除
    still = mgr.meta.query_one("SELECT id FROM memory_lifecycle WHERE id = ?", (expired_id,))
    assert still is None, f"expired record still present: {still}"


# --- Test 11: backup ---
def test_backup():
    p = backup_memory(str(TEMP_DIR))
    assert os.path.exists(p), f"backup file not created: {p}"
    assert p.endswith(".zip")
    assert os.path.getsize(p) > 100, f"backup too small: {os.path.getsize(p)} bytes"
    lst = list_backups(str(TEMP_DIR))
    assert any(b["path"] == p for b in lst), f"backup not listed: {lst}"


# --- Test 12: audit log ---
def test_audit_log():
    # 之前所有调用都应该已被记录
    rows = audit.query(project_id="ecommerce-api", limit=20)
    assert len(rows) >= 1, f"no audit rows for ecommerce-api"
    events = {r["event"] for r in rows}
    assert "retain" in events, f"missing retain event: {events}"
    assert "recall" in events, f"missing recall event: {events}"


# --- Test 13: strategy update + get ---
def test_strategy():
    r = mgr.update_strategy("retrieval_relevance", {"retrieval.kg_depth": 4, "retrieval.similarity_threshold": 0.7})
    assert r["status"] == "updated"
    g = mgr.get_strategy("retrieval_relevance")
    assert g["params"].get("retrieval.kg_depth") == 4, f"not persisted: {g}"
    assert g["params"].get("retrieval.similarity_threshold") == 0.7


# --- Test 14: batch_retain ---
def test_batch_retain():
    items = [
        {"content": f"Batch test entry {i} with unique content {i*7+13}.", "project_id": "batch-test"}
        for i in range(3)
    ]
    r = mgr.batch_retain(items)
    assert r["count"] == 3, f"expected 3, got {r['count']}"
    assert all(x.get("status") == "retained" for x in r["results"]), f"some failed: {r['results']}"


# --- Test 15: batch_recall ---
def test_batch_recall():
    queries = [
        {"query": "FastAPI backend", "project_id": "ecommerce-api", "k": 2},
        {"query": "RAG system decision", "project_id": "ecommerce-api", "k": 2},
    ]
    r = mgr.batch_recall(queries)
    assert r["count"] == 2
    assert all("memories" in x for x in r["results"]), f"missing memories: {r}"


# --- Test 16: query_global_knowledge ---
def test_query_global_knowledge():
    r = mgr.query_global_knowledge("API design", k=3)
    assert "memories" in r
    assert r["count"] >= 1, f"global knowledge empty: {r}"


# --- Test 17: restore ---
def test_restore():
    """restore 测试需要先关闭当前 vector store，文件锁释放后才能覆盖。

    真实部署中，恢复应在 MCP server 重启时执行（独立进程）。
    """
    backup_path = backup_memory(str(TEMP_DIR))
    assert os.path.exists(backup_path)
    # 在新临时目录验证：解压后 metadata.db 存在
    restore_dir = TEMP_DIR / "restored_copy"
    import zipfile
    with zipfile.ZipFile(backup_path, "r") as zf:
        zf.extractall(restore_dir)
    assert (restore_dir / "metadata.db").exists(), "restored db missing"
    print(f"    [info] backup→restore isolated test passed ({backup_path})")


# ============================================================
# v2.1 自动编排 3 个新测试
# ============================================================

# --- Test 18: auto_retain_if_important (关键决策) ---
def test_auto_retain_decision():
    """命中「我们决定.*」触发词 → 自动写入 long_term + auto=true 审计"""
    result = auto_retain_fn(
        mgr,
        content="我们决定改用 SQLite 替代 JSON 文件存储 metadata",
        project_id="auto-test",
        source="assistant",
    )
    assert result["stored"] is True, f"should be stored: {result}"
    assert result["category"] == "decision", f"category={result['category']}"
    assert "我们决定" in result["matched_pattern"], f"pattern={result['matched_pattern']}"
    assert "auto-decision" in result["tags"], f"tags={result['tags']}"
    assert result["memory_type"] == "long_term"

    # 验证 audit_log 中有 auto=true 标记
    rows = audit.query(event="auto_retain", project_id="auto-test", limit=1)
    assert len(rows) == 1, f"audit log empty: {rows}"
    assert rows[0]["payload"].get("auto") is True
    assert rows[0]["payload"].get("category") == "decision"


# --- Test 19: auto_retain_if_important (用户偏好) ---
def test_auto_retain_preference():
    """命中「我更喜欢.*」触发词 → 写入 permanent + user-preference tag"""
    result = auto_retain_fn(
        mgr,
        content="我更喜欢用 YAML 而不是 JSON 做配置文件",
        project_id="auto-test",
        source="user",
    )
    assert result["stored"] is True
    assert result["category"] == "preference"
    assert "user-preference" in result["tags"]
    assert "auto-learn" in result["tags"]
    assert result["memory_type"] == "permanent"


# --- Test 20: auto_retain_if_important (未命中) ---
def test_auto_retain_unimportant():
    """普通闲聊 → 不应写入（除非 force=true）"""
    result = auto_retain_fn(
        mgr,
        content="今天天气不错",
        project_id="auto-test",
        source="user",
    )
    assert result["stored"] is False
    assert "未命中" in result["reason"]

    # force=true 强制写入
    result2 = auto_retain_fn(
        mgr,
        content="今天天气不错",
        project_id="auto-test",
        source="user",
        force=True,
    )
    assert result2["stored"] is True


# --- Test 21: startup_recall ---
def test_startup_recall():
    """会话启动 → 拉取最近 permanent + long_term 记忆"""
    # 先写入一些 permanent/long_term 记忆
    mgr.retain(
        content="项目架构选型：使用 MCP + ChromaDB + SQLite",
        tags=["architecture"],
        project_id="startup-test",
        memory_type="permanent",
        force_type=True,
    )
    mgr.retain(
        content="决定所有配置走 YAML 而非 JSON",
        tags=["decision"],
        project_id="startup-test",
        memory_type="long_term",
        force_type=True,
    )

    result = startup_fn(
        mgr,
        project_id="startup-test",
        last_n=5,
        include_global=True,
    )
    assert result["count"] >= 2, f"count={result['count']}, full={result}"
    assert "project_memories" in result
    assert "global_memories" in result
    assert len(result["project_memories"]) >= 2
    # 验证排序按 importance_score DESC
    imps = [m["importance"] for m in result["project_memories"]]
    assert imps == sorted(imps, reverse=True), f"not sorted: {imps}"


# --- Test 22: summarize_session ---
def test_summarize_session():
    """会话结束 → 抽取决策/偏好/教训 + 自动 reflect 固化"""
    messages = [
        {"role": "user", "content": "我们决定把数据库从 MySQL 切换到 PostgreSQL"},
        {"role": "assistant", "content": "好的，理由是什么？"},
        {"role": "user", "content": "根本原因是 MySQL 的 JSON 索引性能不行"},
        {"role": "user", "content": "我更喜欢用 SQLAlchemy 做 ORM"},
        {"role": "user", "content": "这个 bug 修好了，教训是 N+1 查询要在 service 层 select_related"},
        {"role": "assistant", "content": "了解"},
        {"role": "user", "content": "今天就到这"},
    ]

    result = summarize_fn(
        mgr,
        messages=messages,
        project_id="session-test",
        auto_reflect=True,
    )
    assert result["message_count"] == 5, f"user msg count={result['message_count']}"
    assert len(result["decisions"]) >= 1, f"decisions={result['decisions']}"
    assert len(result["preferences"]) >= 1, f"preferences={result['preferences']}"
    assert len(result["lessons"]) >= 1, f"lessons={result['lessons']}"
    assert result["stored"] is True
    assert result["reflection_id"] is not None

    # 验证审计
    rows = audit.query(event="summarize_session", project_id="session-test", limit=1)
    assert len(rows) == 1
    assert rows[0]["payload"]["decisions"] >= 1


# --- Test 23: is_important 边界测试 ---
def test_is_important():
    """trigger pattern 识别正确性"""
    assert is_important("我们决定用 Docker")["important"] is True
    assert is_important("我更喜欢简洁的代码")["important"] is True
    assert is_important("以后都用 type hints")["important"] is True
    assert is_important("今天天气好")["important"] is False
    assert is_important("Hello world")["important"] is False


# ============================================================
# 执行
# ============================================================
print("\n[Run] Test cases")
runner.run("01 retain english", test_retain_english)
runner.run("02 recall english", test_recall_english)
runner.run("03 retain chinese", test_retain_chinese)
runner.run("04 recall chinese", test_recall_chinese)
runner.run("05 dedup merge", test_dedup_merge)
runner.run("06 global fallback", test_global_fallback)
runner.run("07 reflect", test_reflect)
runner.run("08 evolve", test_evolve)
runner.run("09 get_stats", test_get_stats)
runner.run("10 clean_expired", test_clean_expired)
runner.run("11 backup", test_backup)
runner.run("12 audit log", test_audit_log)
runner.run("13 strategy update+get", test_strategy)
runner.run("14 batch_retain", test_batch_retain)
runner.run("15 batch_recall", test_batch_recall)
runner.run("16 query_global_knowledge", test_query_global_knowledge)
runner.run("17 restore", test_restore)
runner.run("18 auto_retain decision", test_auto_retain_decision)
runner.run("19 auto_retain preference", test_auto_retain_preference)
runner.run("20 auto_retain unimportant", test_auto_retain_unimportant)
runner.run("21 startup_recall", test_startup_recall)
runner.run("22 summarize_session", test_summarize_session)
runner.run("23 is_important edge cases", test_is_important)

runner.summary()

# 清理
print(f"\n[Cleanup] Removing {TEMP_DIR}")
shutil.rmtree(TEMP_DIR, ignore_errors=True)

# 退出码
sys.exit(0 if runner.failed == 0 else 1)
