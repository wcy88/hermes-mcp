"""v2.3 6 个内置 nudge 任务。

每个 nudge 都是一个独立函数，签名：nudge(manager) -> Dict[str, Any]
由 scheduler.py 统一注册到 APScheduler。
"""

from .clean_expired import clean_expired_nudge
from .compress_long_session import compress_long_session_nudge
from .cross_project_promote import cross_project_promote_nudge
from .health_check import health_check_nudge
from .reflect_unreflected import reflect_unreflected_nudge
from .cold_memory_warmup import cold_memory_warmup_nudge

ALL_NUDGES = {
    "clean_expired_nudge": clean_expired_nudge,
    "compress_long_session_nudge": compress_long_session_nudge,
    "reflect_unreflected_nudge": reflect_unreflected_nudge,
    "cold_memory_warmup_nudge": cold_memory_warmup_nudge,
    "cross_project_promote_nudge": cross_project_promote_nudge,
    "health_check_nudge": health_check_nudge,
}

# 触发频率（cron 表达式）
NUDGE_CRON = {
    "clean_expired_nudge": "0 */6 * * *",          # 每 6 小时
    "compress_long_session_nudge": "0 3 * * *",    # 每天 3 点
    "reflect_unreflected_nudge": "0 */12 * * *",   # 每 12 小时
    "cold_memory_warmup_nudge": "0 4 * * 0",       # 每周日 4 点
    "cross_project_promote_nudge": "0 5 1 * *",    # 每月 1 日 5 点
    "health_check_nudge": "0 * * * *",             # 每小时
}

# 中文描述
NUDGE_DESCRIPTIONS = {
    "clean_expired_nudge": "每 6 小时清理过期记忆",
    "compress_long_session_nudge": "每天扫描 >100 条消息的会话并压缩",
    "reflect_unreflected_nudge": "每 12 小时反思未反思的会话",
    "cold_memory_warmup_nudge": "每周日预热 long_term 记忆",
    "cross_project_promote_nudge": "每月 1 日晋升高频 permanent 到 global",
    "health_check_nudge": "每小时检查向量库健康，异常时告警",
}
