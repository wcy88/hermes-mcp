# Hermes-MCP v2.3 自我进化 Spec

## Why
v2.2 已实现「检索质量 / 上下文效率 / 数据安全」的演进升级（22 个 MCP Tool + 5 个 Skill + 34/34 e2e）。但要让 hermes-mcp 真正"活起来"，还差 3 个**自进化**能力：
- **Skill 自动创建** —— 当用户/模型识别出可复用的"工作流模板"时，自动从对话抽取 SKILL.md 草稿并部署
- **周期性 nudge** —— 后台定时任务：定时检查"该清理过期记忆了""该压缩长会话了""该提醒用户复盘了"等
- **Trajectory 训练管道闭环** —— 把 (user_query / assistant / tool_calls / tool_results) 完整记录到 `trajectory` 表，定期导出 JSONL 用于微调，让模型越用越聪明

这 3 个功能让系统从"被动响应"升级为"主动进化"——和业界 Mem0 / Hermes Agent 的「Sleeptime Agent」「self-improve」思路一致。

## What Changes

### 1. Skill 自动创建
- **新增** `hermes_memory_mcp/orchestrator/skill_factory.py` —— 从对话上下文抽取 SKILL.md 草稿
- **新增** MCP Tool `auto_create_skill(name, description, trigger_patterns, examples, target_path?)` —— 一键生成 Skill 草稿 + 落盘
- **新增** AGENTS.md 自动关联机制：新建 Skill 时同步生成对应 AGENTS.md
- **修改** `skills/` 目录：新增 `skills/draft/` 暂存区（人工审核后移到正式目录）
- **修改** Trae 部署流程：自动 `Copy-Item` 到 `C:\Users\owner\.trae-cn\skills\`

### 2. 周期性 nudge
- **新增** `hermes_memory_mcp/orchestrator/scheduler.py` —— APScheduler 后台调度器
- **新增** 6 类内置 nudge 任务：
  1. `clean_expired_nudge` —— 每 6 小时检查过期记忆并清理
  2. `compress_long_session_nudge` —— 每 24 小时扫描 >100 条消息的会话，触发 on_pre_compress
  3. `reflect_unreflected_nudge` —— 每 12 小时扫描"未反思"会话
  4. `cold_memory_warmup_nudge` —— 每周日扫描 long_term 记忆，preload 到 startup_recall
  5. `cross_project_promote_nudge` —— 每月 1 日扫描"可晋升到 global"的 permanent（命中 ≥3 次）
  6. `health_check_nudge` —— 每 1 小时跑 vector_health_check，异常时写 audit_log
- **新增** MCP Tool `trigger_nudge(nudge_name, force=False)` —— 手动触发某个 nudge
- **新增** MCP Tool `list_nudges()` —— 列出所有 nudge 状态（下次运行时间 / 上次结果）
- **修改** `server.py` 启动时自动启动 scheduler（懒加载，首次调 `trigger_nudge` 时才真正起线程）

### 3. Trajectory 训练管道闭环
- **新增** `trajectory` 表 schema（id / session_id / timestamp / role / content / tool_calls / tool_results / reward / exported）
- **新增** `hermes_memory_mcp/orchestrator/trajectory.py` —— 自动捕获所有 MCP Tool 调用的 (input, output)
- **新增** MCP Tool `export_trajectory(format="jsonl", since_days=7, project_id?)` —— 导出训练数据到 `~/.trae/hermes_memory/trajectory/` 目录
- **新增** MCP Tool `mark_trajectory_reward(trajectory_id, reward=1.0)` —— 用户对某条轨迹打标（用于 RLHF/DPO）
- **新增** MCP Tool `get_trajectory_stats(project_id?, since_days=30)` —— 训练数据统计（条数 / 平均 reward / 工具调用分布）
- **修改** `utils/audit.py` —— audit_log 写入时同步写 trajectory 表
- **可选**（v2.3 后期）: 集成 OpenAI/Anthropic 微调 API 提交训练任务

## Impact
- Affected specs: `v22-evolution`（基线）、`reference-hermes-agent-online`（业界实践参考）
- Affected code:
  - 新增 `hermes_memory_mcp/orchestrator/skill_factory.py`
  - 新增 `hermes_memory_mcp/orchestrator/scheduler.py`
  - 新增 `hermes_memory_mcp/orchestrator/trajectory.py`
  - 新增 `hermes_memory_mcp/orchestrator/nudges/*.py`（6 个 nudge 模块）
  - 修改 `hermes_memory_mcp/storage/metadata_store.py`（trajectory 表 + idx）
  - 修改 `hermes_memory_mcp/utils/audit.py`（同步写 trajectory）
  - 修改 `hermes_memory_mcp/server.py`（注册 6 个新 Tool + 启动 scheduler）
  - 新增 `tests/test_v23.py`（10+ 个 e2e 用例）
  - 新增 `skills/draft/` 目录

## ADDED Requirements

### Requirement: Skill 自动创建
系统 SHALL 提供从对话上下文自动生成 SKILL.md 草稿的能力，含 description / trigger_patterns / examples 3 大字段。

#### Scenario: 用户说"把这个流程做成 Skill"
- **WHEN** 调 `auto_create_skill(name="my-skill", description="...", trigger_patterns=["...", "..."], examples=["..."])`
- **THEN** 生成 `skills/draft/<name>/SKILL.md` 草稿
- **THEN** 同步生成 `skills/draft/<name>/AGENTS.md`（含触发硬性指令）
- **THEN** 写 audit_log 记录 `skill_auto_created`

#### Scenario: 草稿审核后部署
- **WHEN** 用户确认 `approve_draft_skill(name)` 
- **THEN** 草稿从 `skills/draft/` 移到 `skills/`
- **THEN** 自动 `Copy-Item` 到 `C:\Users\owner\.trae-cn\skills\<name>\`
- **THEN** 写 audit_log 记录 `skill_deployed`

### Requirement: 周期性 nudge 调度
系统 SHALL 用 APScheduler 提供后台定时任务，支持 6 类内置 nudge。

#### Scenario: 自动清理过期记忆
- **WHEN** 每 6 小时触发 `clean_expired_nudge`
- **THEN** 调 `clean_expired_memories` 工具
- **THEN** 写 audit_log 含 `nudge=clean_expired_nudge, count=N`

#### Scenario: 长会话压缩
- **WHEN** 每 24 小时触发 `compress_long_session_nudge`
- **THEN** 扫描 audit_log 找同一 session_id >100 条的会话
- **THEN** 调 `on_pre_compress_hook` + `auto_retain_if_important` 固化决策

#### Scenario: 健康检查异常自愈
- **WHEN** 每 1 小时 `vector_health_check()` 返回 `chroma=down`
- **THEN** 写 audit_log `nudge_health_alert`
- **THEN** 触发 `restart_vector_store`（重连 ChromaDB 客户端）

#### Scenario: 手动触发
- **WHEN** 调 `trigger_nudge(nudge_name="clean_expired_nudge", force=True)`
- **THEN** 立即运行，跳过下次定时
- **THEN** 返回 `{status, executed_at, result}`

### Requirement: Trajectory 训练数据闭环
系统 SHALL 自动捕获所有 MCP Tool 调用的 (input, output, tool_calls, tool_results)，存到 `trajectory` 表，支持 JSONL 导出。

#### Scenario: 自动捕获
- **WHEN** 任意 MCP Tool 被调
- **THEN** audit.log 同步写 trajectory 表（role=tool_call）
- **THEN** 含完整 input dict + output dict

#### Scenario: 导出训练数据
- **WHEN** 调 `export_trajectory(format="jsonl", since_days=7, project_id="...")`
- **THEN** 生成 `~/.trae/hermes_memory/trajectory/2026-06-04_xxx.jsonl`
- **THEN** 每行格式：{"user": ..., "assistant": ..., "tool_calls": [...], "tool_results": [...], "reward": null}
- **THEN** 写 audit_log `trajectory_exported`

#### Scenario: 用户打标
- **WHEN** 调 `mark_trajectory_reward(trajectory_id, reward=1.0)`
- **THEN** 更新 trajectory 表 reward 字段
- **THEN** 后续导出时 reward 写入 JSONL

#### Scenario: 训练数据统计
- **WHEN** 调 `get_trajectory_stats(project_id="...", since_days=30)`
- **THEN** 返回 `{total: N, avg_reward: 0.X, tool_distribution: {...}, daily_counts: [...]}`

### Requirement: 调度器生命周期
系统 SHALL 在 server.py 启动时懒加载 APScheduler，首次调 nudge 时才真正起线程；server 退出时优雅关闭。

#### Scenario: 懒加载启动
- **WHEN** `trigger_nudge(...)` 首次被调
- **THEN** scheduler = BackgroundScheduler() + start()
- **THEN** 6 个 nudge 按 cron 注册
- **THEN** 返回触发结果

#### Scenario: 优雅关闭
- **WHEN** MCP server 收到 SIGINT
- **THEN** scheduler.shutdown(wait=True)
- **THEN** 写 audit_log `scheduler_stopped`

## MODIFIED Requirements

### Requirement: Tool 注册数
- 之前（v2.2）：22 个 Tool
- 之后（v2.3）：**28 个 Tool**（+ `auto_create_skill`, `approve_draft_skill`, `trigger_nudge`, `list_nudges`, `export_trajectory`, `mark_trajectory_reward`, `get_trajectory_stats`, `restart_vector_store`）

### Requirement: 审计日志双写
- 之前（v2.2）：audit.log 只写 audit_log 表
- 之后（v2.3）：audit.log **同步写** trajectory 表（role=tool_call / tool_result）

### Requirement: 数据 schema
- 新增 `trajectory` 表（id / session_id / timestamp / role / content / tool_calls / tool_results / reward / exported）
- 新增 `nudge_executions` 表（nudge_name / last_run / last_result / next_run）

## REMOVED Requirements
无（v2.3 完全叠加在 v2.2 之上）
