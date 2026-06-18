"""v2.3 周期性 nudge 调度器。

设计：
- 懒加载：首次调 trigger_nudge() 时才真正启动 BackgroundScheduler
- 单例：避免重复启动
- 优雅关闭：注册 atexit 钩子，server 退出时 shutdown(wait=False)
- 不依赖 APScheduler 时回退到「裸调一次」

依赖：
- apscheduler（>= 3.x）；缺时退化为同步执行模式
"""

from __future__ import annotations

import atexit
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

# 尝试导入 APScheduler
try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    HAVE_APSCHEDULER = True
except ImportError:
    HAVE_APSCHEDULER = False

from .nudges import ALL_NUDGES, NUDGE_CRON, NUDGE_DESCRIPTIONS


class HermesScheduler:
    """v2.3 nudge 调度器（单例）。"""

    _instance: Optional["HermesScheduler"] = None
    _lock = threading.Lock()

    def __init__(self, manager) -> None:
        self._manager = manager
        self._sched = None
        self._started = False
        # 状态缓存（nudge_name -> {last_run, last_result, next_run}）
        self._state: Dict[str, Dict[str, Any]] = {}
        # 初始化 6 个 nudge 的状态
        for name in ALL_NUDGES:
            self._state[name] = {
                "last_run": None,
                "last_result": None,
                "next_run": None,
                "cron": NUDGE_CRON.get(name, ""),
                "description": NUDGE_DESCRIPTIONS.get(name, ""),
            }
        # 确保 nudge_executions 表存在
        self._ensure_table()

    # ------------------- 单例 -------------------
    @classmethod
    def get_instance(cls, manager=None) -> "HermesScheduler":
        with cls._lock:
            if cls._instance is None:
                if manager is None:
                    raise ValueError("首次调用必须传 manager")
                cls._instance = cls(manager)
                atexit.register(cls._instance.shutdown)
            elif manager is not None and cls._instance._manager is None:
                cls._instance._manager = manager
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """测试用：重置单例。"""
        with cls._lock:
            if cls._instance is not None:
                try:
                    cls._instance.shutdown()
                except Exception:
                    pass
            cls._instance = None

    # ------------------- 状态表 -------------------
    def _ensure_table(self) -> None:
        try:
            self._manager.meta.execute(
                """
                CREATE TABLE IF NOT EXISTS nudge_executions (
                    nudge_name TEXT PRIMARY KEY,
                    last_run TEXT,
                    last_result TEXT,
                    next_run TEXT,
                    cron TEXT,
                    updated_at TEXT
                )
                """
            )
        except Exception:
            pass

    def _persist_state(self, name: str) -> None:
        try:
            s = self._state.get(name, {})
            self._manager.meta.execute(
                "INSERT OR REPLACE INTO nudge_executions "
                "(nudge_name, last_run, last_result, next_run, cron, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    name,
                    s.get("last_run"),
                    str(s.get("last_result", ""))[:500] if s.get("last_result") else None,
                    s.get("next_run"),
                    s.get("cron", ""),
                    datetime.now().isoformat(),
                ),
            )
        except Exception:
            pass

    # ------------------- 启动 / 关闭 -------------------
    def _start(self) -> None:
        if self._started:
            return
        if not HAVE_APSCHEDULER:
            # 无 APScheduler：仅同步执行模式
            self._started = True
            return
        try:
            self._sched = BackgroundScheduler(daemon=True)
            for name, fn in ALL_NUDGES.items():
                cron = NUDGE_CRON.get(name)
                if not cron:
                    continue
                try:
                    trigger = CronTrigger.from_crontab(cron)
                except Exception:
                    # 退化为每小时一次
                    trigger = CronTrigger.from_crontab("0 * * * *")
                self._sched.add_job(
                    self._run_one,
                    trigger=trigger,
                    args=[name],
                    id=name,
                    replace_existing=True,
                )
            self._sched.start()
            self._started = True
        except Exception as e:
            self._sched = None
            self._started = True  # 标记为已启动（即使失败也避免重试）

    def shutdown(self) -> None:
        if self._sched is not None:
            try:
                self._sched.shutdown(wait=False)
            except Exception:
                pass
            self._sched = None
        self._started = False

    # ------------------- 触发 -------------------
    def trigger(self, nudge_name: str = "all", force: bool = False) -> Dict[str, Any]:
        """触发 nudge。nudge_name='all' 表示全部跑一次。"""
        # 懒加载启动
        if not self._started:
            self._start()

        results: List[Dict[str, Any]] = []
        if nudge_name == "all":
            names = list(ALL_NUDGES.keys())
        elif nudge_name in ALL_NUDGES:
            names = [nudge_name]
        else:
            return {
                "status": "error",
                "error": f"未知 nudge: {nudge_name}，可选: {list(ALL_NUDGES.keys())}",
            }

        for name in names:
            result = self._run_one(name)
            results.append(result)
        return {
            "status": "ok",
            "triggered": len(results),
            "results": results,
            "apscheduler_active": HAVE_APSCHEDULER and self._sched is not None,
        }

    def _run_one(self, name: str) -> Dict[str, Any]:
        """运行单个 nudge，更新状态。"""
        fn = ALL_NUDGES.get(name)
        if fn is None:
            return {"nudge": name, "status": "error", "error": "unknown nudge"}
        try:
            result = fn(self._manager)
        except Exception as e:
            result = {"nudge": name, "status": "error", "error": str(e)}
        now = datetime.now().isoformat()
        self._state[name]["last_run"] = now
        self._state[name]["last_result"] = result
        if self._sched is not None:
            try:
                job = self._sched.get_job(name)
                if job and job.next_run_time:
                    self._state[name]["next_run"] = job.next_run_time.isoformat()
            except Exception:
                pass
        self._persist_state(name)
        return result

    # ------------------- 列出 -------------------
    def list_all(self) -> Dict[str, Any]:
        out: Dict[str, Any] = []
        for name, st in self._state.items():
            row = {
                "nudge": name,
                "description": st.get("description", ""),
                "cron": st.get("cron", ""),
                "last_run": st.get("last_run"),
                "next_run": st.get("next_run"),
                "last_result_status": (st.get("last_result") or {}).get("status")
                    if isinstance(st.get("last_result"), dict) else None,
            }
            out.append(row)
        return {
            "nudges": out,
            "count": len(out),
            "apscheduler_available": HAVE_APSCHEDULER,
            "apscheduler_started": self._started and self._sched is not None,
        }

    def stats(self) -> Dict[str, Any]:
        ok = sum(
            1 for s in self._state.values()
            if isinstance(s.get("last_result"), dict) and s["last_result"].get("status") == "ok"
        )
        return {
            "total_nudges": len(self._state),
            "executed_ok": ok,
            "apscheduler": HAVE_APSCHEDULER,
        }
