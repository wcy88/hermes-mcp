"""v2.3 端到端测试。

覆盖 3 大能力：Skill 自动创建 / 周期性 nudge / Trajectory 训练管道。
隔离 BASE_DIR，不破坏 v2.1 / v2.2 测试。

运行：py -3 tests/test_v23.py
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
from unittest.mock import patch

# 让 Python 能找到包
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 隔离 BASE_DIR
TEMP_DIR = Path(tempfile.mkdtemp(prefix="hermes_v23_"))
os.environ["HOME"] = str(TEMP_DIR)

from hermes_memory_mcp.utils import config as _cfg_mod  # noqa: E402

_cfg_mod.BASE_DIR = TEMP_DIR
_cfg_mod.CONFIG_PATH = TEMP_DIR / "config.yaml"

from hermes_memory_mcp.storage.metadata_store import MetadataStore  # noqa: E402
from hermes_memory_mcp.storage.vector_store import VectorStore  # noqa: E402
from hermes_memory_mcp.storage.knowledge_graph import KnowledgeGraphStore  # noqa: E402
from hermes_memory_mcp.core.memory_manager import MemoryManager  # noqa: E402
from hermes_memory_mcp.orchestrator.skill_factory import SkillFactory  # noqa: E402
from hermes_memory_mcp.orchestrator.scheduler import HermesScheduler  # noqa: E402
from hermes_memory_mcp.orchestrator.trajectory import TrajectoryRecorder  # noqa: E402
from hermes_memory_mcp.orchestrator.nudges import (  # noqa: E402
    ALL_NUDGES, NUDGE_CRON, NUDGE_DESCRIPTIONS,
)
from hermes_memory_mcp.orchestrator.nudges.clean_expired import clean_expired_nudge  # noqa: E402
from hermes_memory_mcp.orchestrator.nudges.health_check import health_check_nudge  # noqa: E402
from hermes_memory_mcp.orchestrator.nudges.reflect_unreflected import (  # noqa: E402
    reflect_unreflected_nudge,
)
from hermes_memory_mcp.utils.audit import audit  # noqa: E402


# ============================================================
# TestRunner
# ============================================================
class TestRunner:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.failures = []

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
        print(f"v2.3 Total: {total}  Passed: {self.passed}  Failed: {self.failed}")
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
print("Hermes v2.3 E2E Test Suite")
print(f"Temp dir: {TEMP_DIR}")
print("=" * 60)


class MockEmbedder:
    DIM = 384

    def encode(self, texts, **_):
        import hashlib
        import math
        import re as _re
        if isinstance(texts, str):
            texts = [texts]
        out = []
        for t in texts:
            words = _re.findall(r"[a-z]+", t.lower())
            chars = _re.findall(r"[\u4e00-\u9fa5]", t)
            bigrams = [t[i:i + 2] for i in range(len(t) - 1) if all('\u4e00' <= c <= '\u9fa5' for c in t[i:i + 2])]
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
            out.append([float(x) for x in vec])
        import numpy as _np
        arrs = [_np.array(v, dtype="float32") for v in out]
        return arrs if len(arrs) > 1 else arrs[0]

    def get_sentence_embedding_dimension(self):
        return self.DIM


EMBED_MODEL = MockEmbedder()
VEC_DIR = TEMP_DIR / "vector_db"
SQLITE_PATH = TEMP_DIR / "metadata.db"
meta = MetadataStore(str(SQLITE_PATH))
vec = VectorStore(str(VEC_DIR))
kg = KnowledgeGraphStore()
mgr = MemoryManager(meta, vec, kg, EMBED_MODEL)
print(f"[Init] MemoryManager ready (v2.3 trajectory tables created).")


# ============================================================
# Task 1: Skill 自动创建
# ============================================================
runner = TestRunner()


# T01
def test_skill_factory_create_draft():
    """SkillFactory.create_draft 应生成 SKILL.md + AGENTS.md"""
    factory = SkillFactory(project_root=ROOT)
    result = factory.create_draft(
        name="test-auto-skill",
        description="自动测试用的 Skill",
        trigger_patterns=["测试一下", "测一下", "跑测"],
        examples=["调 test_skill 看效果"],
        best_practices=["先看 description"],
    )
    assert result["status"] == "created", f"create_draft 失败: {result}"
    assert Path(result["skill_md"]).exists(), f"SKILL.md 不存在: {result}"
    assert Path(result["agents_md"]).exists(), f"AGENTS.md 不存在: {result}"
    # 验证内容
    skill_content = Path(result["skill_md"]).read_text(encoding="utf-8")
    assert "test-auto-skill" in skill_content
    assert "测试一下" in skill_content
    assert "调 test_skill" in skill_content


# T02
def test_skill_factory_approve():
    """SkillFactory.approve_draft 应移到正式目录"""
    # 复用 T01 创建的草稿
    factory = SkillFactory(project_root=ROOT)
    # 先确认草稿存在
    drafts = factory.list_drafts()
    slugs = [d["slug"] for d in drafts]
    assert "test-auto-skill" in slugs, f"草稿未列出: {drafts}"
    # 审核通过
    result = factory.approve_draft(name="test-auto-skill", deploy_to_trae=False)
    assert result["status"] == "moved", f"approve_draft 失败: {result}"
    assert Path(result["official_path"]).exists(), f"official_path 不存在: {result}"
    # 草稿应被清理
    drafts_after = factory.list_drafts()
    slugs_after = [d["slug"] for d in drafts_after]
    assert "test-auto-skill" not in slugs_after, f"草稿未清理: {drafts_after}"


# T03
def test_skill_factory_audit():
    """create_draft / approve_draft 应写 audit_log"""
    rows = meta.query(
        "SELECT event FROM audit_log WHERE event IN ('skill_auto_created', 'skill_deployed')"
    )
    events = [r["event"] for r in rows]
    assert "skill_auto_created" in events, f"未写 skill_auto_created: {events}"
    assert "skill_deployed" in events, f"未写 skill_deployed: {events}"


# ============================================================
# Task 2: 周期性 nudge
# ============================================================
# T04
def test_nudge_all_defined():
    """6 个 nudge 全部定义"""
    expected = {
        "clean_expired_nudge", "compress_long_session_nudge",
        "reflect_unreflected_nudge", "cold_memory_warmup_nudge",
        "cross_project_promote_nudge", "health_check_nudge",
    }
    assert set(ALL_NUDGES.keys()) == expected, f"nudge 集合不匹配: got {set(ALL_NUDGES.keys())}"
    # cron 全部配置
    for name in expected:
        assert name in NUDGE_CRON, f"cron 缺失: {name}"
        assert NUDGE_CRON[name], f"cron 为空: {name}"


# T05
def test_nudge_individual_run():
    """单个 nudge 单独执行"""
    result = clean_expired_nudge(mgr)
    assert result["status"] == "ok", f"clean_expired 失败: {result}"
    assert "deleted_count" in result

    result = health_check_nudge(mgr)
    assert result["status"] == "ok", f"health_check 失败: {result}"
    assert "chroma" in result
    assert "sqlite" in result

    result = reflect_unreflected_nudge(mgr)
    assert result["status"] == "ok", f"reflect_unreflected 失败: {result}"


# T06
def test_scheduler_trigger_all():
    """scheduler.trigger('all') 跑全部 6 个 nudge"""
    HermesScheduler.reset_instance()
    sched = HermesScheduler.get_instance(mgr)
    result = sched.trigger(nudge_name="all", force=True)
    assert result["status"] == "ok", f"trigger 失败: {result}"
    assert result["triggered"] == 6, f"应触发 6 个，实际 {result['triggered']}: {result}"
    for r in result["results"]:
        assert r["status"] == "ok", f"nudge 失败: {r}"


# T07
def test_scheduler_trigger_specific():
    """scheduler.trigger('clean_expired_nudge') 只跑一个"""
    sched = HermesScheduler.get_instance(mgr)
    result = sched.trigger(nudge_name="clean_expired_nudge", force=True)
    assert result["status"] == "ok", f"trigger 失败: {result}"
    assert result["triggered"] == 1, f"应触发 1 个: {result}"
    assert result["results"][0]["nudge"] == "clean_expired_nudge"


# T08
def test_scheduler_list_all():
    """scheduler.list_all 应返回 6 个 nudge 状态"""
    sched = HermesScheduler.get_instance(mgr)
    result = sched.list_all()
    assert result["count"] == 6, f"应有 6 个 nudge: {result}"
    for n in result["nudges"]:
        assert "description" in n
        assert "cron" in n
        assert "last_run" in n  # T06 跑过


# T09
def test_scheduler_unknown_nudge():
    """未知 nudge_name 应返回 error"""
    sched = HermesScheduler.get_instance(mgr)
    result = sched.trigger(nudge_name="unknown_nudge", force=True)
    assert result["status"] == "error", f"未知 nudge 应 error: {result}"


# T10
def test_nudge_executions_table():
    """nudge_executions 表应有数据"""
    rows = meta.query("SELECT nudge_name, last_run, cron FROM nudge_executions")
    assert len(rows) >= 6, f"应有 ≥6 条: {rows}"
    for r in rows:
        assert r["last_run"] is not None, f"last_run 为空: {r}"


# ============================================================
# Task 3: Trajectory 训练管道
# ============================================================
# T11
def test_trajectory_table_exists():
    """trajectory 表应存在"""
    rows = meta.query("SELECT name FROM sqlite_master WHERE type='table' AND name='trajectory'")
    assert len(rows) == 1, f"trajectory 表不存在: {rows}"


# T12
def test_audit_double_write_to_trajectory():
    """audit.log() 应同步写 trajectory 表"""
    before = meta.query_one("SELECT COUNT(*) AS c FROM trajectory")[ "c"]
    audit.log("test_double_write_event", "v23-test", payload={"foo": "bar"})
    after = meta.query_one("SELECT COUNT(*) AS c FROM trajectory")["c"]
    assert after == before + 1, f"trajectory 未递增: {before} -> {after}"
    # 检查最近一条
    last = meta.query_one(
        "SELECT tool_name, tool_calls, project_id FROM trajectory ORDER BY id DESC LIMIT 1"
    )
    assert last["tool_name"] == "test_double_write_event", f"tool_name 错: {last}"
    assert "\"foo\": \"bar\"" in (last["tool_calls"] or ""), f"payload 错: {last}"


# T13
def test_trajectory_record():
    """TrajectoryRecorder.record 应能记录多类型"""
    rec = TrajectoryRecorder(meta_store=meta)
    rid = rec.record(
        role="user",
        content={"text": "Hello, world"},
        session_id="test-session-1",
        project_id="v23-traj",
    )
    assert rid is not None, f"record 失败"
    rid2 = rec.record(
        role="assistant",
        content={"text": "Hi there"},
        session_id="test-session-1",
        project_id="v23-traj",
    )
    assert rid2 is not None
    rid3 = rec.record(
        role="tool_call",
        tool_name="recall_memory",
        tool_calls={"query": "FastAPI"},
        tool_results={"count": 3},
        session_id="test-session-1",
        project_id="v23-traj",
    )
    assert rid3 is not None


# T14
def test_trajectory_mark_reward():
    """mark_reward 应更新 reward 字段"""
    rec = TrajectoryRecorder(meta_store=meta)
    # 先记录一条
    rid = rec.record(role="assistant", content={"text": "ok"}, project_id="v23-traj")
    # 打标
    result = rec.mark_reward(trajectory_id=rid, reward=1.0)
    assert result["status"] == "ok", f"mark_reward 失败: {result}"
    # 验证
    row = meta.query_one("SELECT reward FROM trajectory WHERE id = ?", (rid,))
    assert row["reward"] == 1.0, f"reward 未更新: {row}"


# T15
def test_trajectory_export():
    """export 应生成 JSONL 文件"""
    rec = TrajectoryRecorder(meta_store=meta)
    # 先记录一组同 session 的轨迹
    sid = "test-export-session"
    rec.record(role="user", content={"text": "question"}, session_id=sid, project_id="v23-export")
    rec.record(role="assistant", content={"text": "answer"}, session_id=sid, project_id="v23-export")
    rec.record(
        role="tool_call",
        tool_name="recall_memory",
        tool_calls={"query": "x"},
        session_id=sid,
        project_id="v23-export",
    )

    result = rec.export(fmt="jsonl", since_days=7, project_id="v23-export")
    assert result["status"] == "ok", f"export 失败: {result}"
    assert result["count"] >= 1, f"应有 ≥1 条: {result}"
    assert Path(result["file_path"]).exists(), f"文件不存在: {result}"
    # 验证 JSONL 内容
    with open(result["file_path"], "r", encoding="utf-8") as f:
        lines = f.readlines()
    assert len(lines) >= 1, f"JSONL 为空: {result}"
    sample = json.loads(lines[0])
    assert "user" in sample
    assert "assistant" in sample
    assert "tool_calls" in sample
    assert "reward" in sample


# T16
def test_trajectory_stats():
    """get_stats 应返回完整统计"""
    rec = TrajectoryRecorder(meta_store=meta)
    stats = rec.get_stats(project_id="v23-traj", since_days=30)
    assert stats["status"] == "ok", f"stats 失败: {stats}"
    assert "total" in stats
    assert "labeled" in stats
    assert "avg_reward" in stats
    assert "tool_distribution" in stats
    assert "role_distribution" in stats
    assert "daily_counts" in stats
    # v23-traj 项目至少有 user/assistant/tool_call 各 1 条
    assert stats["total"] >= 3, f"total 不足: {stats}"


# ============================================================
# Task 4: 28 Tool 注册
# ============================================================
# T17
def test_28_tools_registered():
    """server.py 应注册 30 个 Tool（v2.2 22 + v2.3 8）"""
    import re
    src = (ROOT / "hermes_memory_mcp" / "server.py").read_text(encoding="utf-8")
    tools = re.findall(r"@mcp\.tool\(\)\s*async def (\w+)", src)
    # 验证 30 个（v2.3 实际注册 8 个：auto_create_skill / approve_draft_skill / list_draft_skills / trigger_nudge / list_nudges / export_trajectory / mark_trajectory_reward / get_trajectory_stats / restart_vector_store —— 共 9 个）
    assert len(tools) >= 30, f"Tool 数 <30: {len(tools)}: {tools}"
    # 验证 v2.3 新 Tool 全部注册
    v23_tools = {
        "auto_create_skill", "approve_draft_skill", "list_draft_skills",
        "trigger_nudge", "list_nudges", "export_trajectory",
        "mark_trajectory_reward", "get_trajectory_stats", "restart_vector_store",
    }
    for t in v23_tools:
        assert t in tools, f"v2.3 Tool 缺失: {t}"


# ============================================================
# 执行
# ============================================================
print("\n[Run] v2.3 test cases")
runner.run("T01 SkillFactory.create_draft", test_skill_factory_create_draft)
runner.run("T02 SkillFactory.approve_draft", test_skill_factory_approve)
runner.run("T03 Skill audit 写入", test_skill_factory_audit)
runner.run("T04 6 个 nudge 全部定义", test_nudge_all_defined)
runner.run("T05 nudge 单独执行", test_nudge_individual_run)
runner.run("T06 scheduler.trigger('all')", test_scheduler_trigger_all)
runner.run("T07 scheduler.trigger('clean_expired_nudge')", test_scheduler_trigger_specific)
runner.run("T08 scheduler.list_all", test_scheduler_list_all)
runner.run("T09 scheduler 未知 nudge_name", test_scheduler_unknown_nudge)
runner.run("T10 nudge_executions 表", test_nudge_executions_table)
runner.run("T11 trajectory 表存在", test_trajectory_table_exists)
runner.run("T12 audit 双写 trajectory", test_audit_double_write_to_trajectory)
runner.run("T13 trajectory.record 多种 role", test_trajectory_record)
runner.run("T14 mark_reward 打标", test_trajectory_mark_reward)
runner.run("T15 export JSONL", test_trajectory_export)
runner.run("T16 get_stats 统计", test_trajectory_stats)
runner.run("T17 30+ Tool 注册", test_28_tools_registered)

runner.summary()

# 清理
print(f"\n[Cleanup] Removing {TEMP_DIR}")
HermesScheduler.reset_instance()
shutil.rmtree(TEMP_DIR, ignore_errors=True)

# 清理 skills/draft（如果残留 test-auto-skill）
draft_dir = ROOT / "skills" / "draft"
if draft_dir.exists():
    for d in draft_dir.iterdir():
        if d.is_dir() and d.name == "test-auto-skill":
            shutil.rmtree(d, ignore_errors=True)

sys.exit(0 if runner.failed == 0 else 1)
