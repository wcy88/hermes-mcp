# Checklist

## Skill 自动创建
- [x] `orchestrator/skill_factory.py` 实现 `create_draft` + `approve_draft`
- [x] SKILL.md 模板含 description / trigger_patterns / examples / best practices
- [x] AGENTS.md 自动生成（含触发硬性指令）
- [x] `skills/draft/` 暂存区
- [x] 审核后自动 Copy-Item 到 `C:\Users\owner\.trae-cn\skills\`
- [x] `auto_create_skill` + `approve_draft_skill` + `list_draft_skills` MCP Tool 注册成功
- [x] e2e: 创建草稿 → 审核 → 部署 → 文件实际存在 (T01/T02/T03 PASS)
- [x] audit_log 含 `skill_auto_created` / `skill_deployed`

## 周期性 nudge
- [x] `orchestrator/scheduler.py` 实现懒加载 BackgroundScheduler
- [x] 6 个 nudge 模块全部实现
  - [x] `clean_expired_nudge`（每 6 小时）
  - [x] `compress_long_session_nudge`（每 24 小时）
  - [x] `reflect_unreflected_nudge`（每 12 小时）
  - [x] `cold_memory_warmup_nudge`（每周日）
  - [x] `cross_project_promote_nudge`（每月 1 日）
  - [x] `health_check_nudge`（每 1 小时）
- [x] `nudge_executions` 表记录 last_run / last_result / next_run
- [x] `trigger_nudge` + `list_nudges` MCP Tool 注册成功
- [x] server.py SIGINT 钩子优雅关闭
- [x] e2e: 手动 trigger / list / mock chroma 异常自动恢复 (T04-T10 PASS)
- [x] audit_log 含 `nudge_*` 事件

## Trajectory 训练管道
- [x] `trajectory` 表 + `nudge_executions` 表 schema 正确
- [x] `audit.py` 双写（audit_log + trajectory）
- [x] `orchestrator/trajectory.py` 实现 4 个核心方法
- [x] 4 个新 MCP Tool 注册成功
  - [x] `export_trajectory(format, since_days, project_id?)`
  - [x] `mark_trajectory_reward(trajectory_id, reward)`
  - [x] `get_trajectory_stats(project_id?, since_days)`
  - [x] `list_trajectories(project_id?, since_days, limit)`
- [x] JSONL 导出到 `~/.trae/hermes_memory/trajectory/`
- [x] 每行格式：{user, assistant, tool_calls, tool_results, reward, timestamp}
- [x] e2e: 模拟 tool 调用 → 查 trajectory → 打标 → 导出 → 统计 (T11-T16 PASS)
- [x] audit_log 含 `trajectory_exported` / `trajectory_rewarded`

## 部署与回归
- [x] v2.1 的 23 个 e2e 全过（不破坏） — **23/23**
- [x] v2.2 的 11 个 e2e 全过（不破坏） — **11/11**
- [x] v2.3 的 17 个 e2e 全过 — **17/17**
- [x] 31 个 MCP Tool 注册成功（≥28）
- [x] `deployment_report.md` 更新到 v2.3（第 9 节 9 个子章节）
- [x] `skills/hermes-auto-orchestrator/SKILL.md` 中 v2.3 借鉴点状态更新

## 不破坏 v2.2
- [x] `auto_retain_if_important` / `startup_recall` / `summarize_session` 行为不变
- [x] `recall_memory` / `multi_signal_recall` 行为不变
- [x] `build_system_prompt` / `recall_linked` / `vector_health_check` 行为不变
- [x] 数据目录 `~/.trae/hermes_memory/` 兼容升级
- [x] v2.1 23 个 e2e 仍全过
- [x] v2.2 11 个 e2e 仍全过
- [x] audit 双写 try/except 兜底，老 v2.1 数据不被破坏

## 调试运行总结
- **v2.1 e2e**: 23/23 PASS
- **v2.2 e2e**: 11/11 PASS
- **v2.3 e2e**: 17/17 PASS (含 T06 cross_project_promote 修复后)
- **总成绩**: 51/51 0 失败
- **MCP Tool**: 31 个全部注册
- **3 大自进化能力 smoke test**: 全部通过
  - Skill: create_draft ✓ / list_drafts ✓ / approve_draft ✓
  - nudge: 6 个全部注册（cron 正确）✓
  - Trajectory: record ✓ / mark_reward ✓ / get_stats ✓
