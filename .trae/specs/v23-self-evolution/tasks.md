# Tasks

- [x] Task 1: Skill 自动创建
  - [x] SubTask 1.1: 新建 `hermes_memory_mcp/orchestrator/skill_factory.py`
    - [x] `SkillFactory.create_draft(name, description, trigger_patterns, examples, target_path?)` —— 生成 SKILL.md + AGENTS.md
    - [x] `SkillFactory.approve_draft(name)` —— 草稿从 `skills/draft/` 移到 `skills/` + 部署到 Trae
    - [x] 模板：SKILL.md 含 frontmatter / description / trigger / examples / best practices
  - [x] SubTask 1.2: 注册 `auto_create_skill` MCP Tool
  - [x] SubTask 1.3: 注册 `approve_draft_skill` + `list_draft_skills` MCP Tool
  - [x] SubTask 1.4: e2e 用例：创建草稿 → 审核 → 部署 → 调 trigger (T01/T02/T03 PASS)

- [x] Task 2: 周期性 nudge 调度
  - [x] SubTask 2.1: 新建 `hermes_memory_mcp/orchestrator/scheduler.py`
    - [x] `HermesScheduler` 类（懒加载 BackgroundScheduler）
    - [x] 6 个内置 nudge 注册函数
  - [x] SubTask 2.2: 新建 `hermes_memory_mcp/orchestrator/nudges/` 包（6 个模块）
    - [x] `clean_expired.py` / `compress_long_session.py` / `reflect_unreflected.py` /
      `cold_memory_warmup.py` / `cross_project_promote.py` / `health_check.py`
  - [x] SubTask 2.3: 注册 `trigger_nudge` + `list_nudges` MCP Tool
  - [x] SubTask 2.4: 修改 `server.py` 启动时注册 SIGINT 钩子优雅关闭
  - [x] SubTask 2.5: e2e 用例：手动 trigger / list / 健康异常自愈 (T04-T10 PASS)

- [x] Task 3: Trajectory 训练管道闭环
  - [x] SubTask 3.1: 在 `metadata_store.py` 加 `trajectory` + `nudge_executions` 表
  - [x] SubTask 3.2: 修改 `audit.py` 双写（audit_log + trajectory）
  - [x] SubTask 3.3: 新建 `hermes_memory_mcp/orchestrator/trajectory.py`
    - [x] `TrajectoryRecorder` 类（自动捕获所有 tool 调用）
    - [x] `export_trajectory(...)` 导出 JSONL
    - [x] `mark_reward(...)` 打标
    - [x] `get_stats(...)` 统计
  - [x] SubTask 3.4: 注册 4 个新 MCP Tool (export_trajectory / mark_trajectory_reward / get_trajectory_stats / list_trajectories)
  - [x] SubTask 3.5: e2e 用例：自动捕获 → 打标 → 导出 → 统计 (T11-T16 PASS)

- [x] Task 4: 部署与回归
  - [x] SubTask 4.1: 全跑 v2.1 的 23 个 e2e（不破坏） — **23/23 PASS**
  - [x] SubTask 4.2: 全跑 v2.2 的 11 个 e2e（不破坏） — **11/11 PASS**
  - [x] SubTask 4.3: 跑 v2.3 新增的 17 个 e2e — **17/17 PASS** (T17 Tool 注册验证通过)
  - [x] SubTask 4.4: 验证 28+ Tool 注册 — **实际注册 31 个 MCP Tool** (v2.1=15 + v2.2=4 + v2.3=9 + extra=3, 总计 31)
  - [x] SubTask 4.5: 更新 `deployment_report.md` 到 v2.3 — 第 9 节 9 个子章节
  - [x] SubTask 4.6: 更新 `skills/hermes-auto-orchestrator/SKILL.md` 中 v2.3 借鉴点状态

# Task Dependencies
- [x] Task 1 / 2 / 3 互相独立，可并行
- [x] Task 4 依赖 Task 1/2/3 — 已串行完成
- [x] SubTask 2.4 server.py 优雅关闭依赖 Task 1/2/3 全部完成
- [x] SubTask 3.2 audit 双写依赖 SubTask 3.1 trajectory 表先建好
- [x] SubTask 4.6 SKILL.md 更新依赖 Task 1/2/3 全部验证通过

## 实施结果
- **e2e 总成绩**: 51/51 (v2.1 23 + v2.2 11 + v2.3 17)
- **MCP Tool 总数**: 31
- **3 大自进化能力**: Skill 自动创建 ✓ / 6 nudge ✓ / Trajectory 管道 ✓
- **部署报告**: [deployment_report.md 第 9 节](file:///e:/hermes-project/hermes-mcp/tests/deployment_report.md)
- **smoke test**: 3 大能力端到端可用
