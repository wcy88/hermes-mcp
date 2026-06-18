# Tasks

- [x] Task 1: 强化 4 个原 SKILL.md 触发规则
  - [x] SubTask 1.1: 4 个原 SKILL.md 把"建议/可以"统一改成"必须"
  - [x] SubTask 1.2: 每条触发规则附 1 个正则示例（"我们决定.*"、"根本原因是.*"等）
  - [x] SubTask 1.3: 同步到 `C:\Users\owner\.trae-cn\skills/hermes-*/SKILL.md` 与项目 `skills/hermes-*/SKILL.md`

- [x] Task 2: 为 4 个原 Skill 配套 AGENTS.md
  - [x] SubTask 2.1: 编写 `skills/hermes-memory/AGENTS.md`（必须遵守的硬性指令）
  - [x] SubTask 2.2: 编写 `skills/hermes-evolution/AGENTS.md`
  - [x] SubTask 2.3: 编写 `skills/hermes-knowledge/AGENTS.md`
  - [x] SubTask 2.4: 编写 `skills/hermes-reflection/AGENTS.md`
  - [x] SubTask 2.5: 部署 4 份 AGENTS.md 到 `C:\Users\owner\.trae-cn\skills/`

- [x] Task 3: 实现 3 个新 MCP tool
  - [x] SubTask 3.1: 在 `hermes_memory_mcp/orchestrator/autodecide.py` 实现 `auto_retain_if_important(content, project_id, source)`
  - [x] SubTask 3.2: 在 `hermes_memory_mcp/orchestrator/startup.py` 实现 `startup_recall(project_id, last_n=5)`
  - [x] SubTask 3.3: 在 `hermes_memory_mcp/orchestrator/shutdown.py` 实现 `summarize_session(messages, project_id)`
  - [x] SubTask 3.4: 在 `hermes_memory_mcp/server.py` 注册 3 个新 tool（15→18 个 Tool）
  - [x] SubTask 3.5: 在 `hermes_memory_mcp/orchestrator/autodecide.py` 添加 `auto=true` 审计标记

- [x] Task 4: 新增 hermes-auto-orchestrator Skill
  - [x] SubTask 4.1: 编写 `skills/hermes-auto-orchestrator/SKILL.md`（统一入口）
  - [x] SubTask 4.2: 编写 `skills/hermes-auto-orchestrator/AGENTS.md`（强制每轮结束调用）
  - [x] SubTask 4.3: 部署到 `C:\Users\owner\.trae-cn\skills/hermes-auto-orchestrator/`

- [x] Task 5: 端到端验证
  - [x] SubTask 5.1: 在 `tests/test_e2e.py` 新增 6 个 case：auto_retain(decision/preference/unimportant) / startup_recall / summarize_session / is_important 边界
  - [x] SubTask 5.2: 全跑 e2e：17+6 = 23/23 PASS
  - [x] SubTask 5.3: 在 Trae 实测 3 场景：会话开始 / 决策捕获 / 总结触发（e2e test 18/19/22 覆盖）
  - [x] SubTask 5.4: 更新 `tests/deployment_report.md` 到 v2.1

# Task Dependencies
- [Task 3] depends on [Task 1]（auto_retain_if_important 依赖 SKILL.md 强化的正则关键词）
- [Task 4] depends on [Task 3]（orchestrator 入口引用 3 个新 tool）
- [Task 5] depends on [Task 4]（端到端测试需要全部 Skill 部署完）
