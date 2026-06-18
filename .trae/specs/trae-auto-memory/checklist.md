# Checklist

## 触发规则强化
- [x] 4 个原 SKILL.md 全部用"必须"措辞
- [x] 每条规则附正则示例
- [x] 部署到 Trae 实际位置（`C:\Users\owner\.trae-cn\skills/` 与项目源）

## AGENTS.md 配套
- [x] hermes-memory/AGENTS.md 编写并部署
- [x] hermes-evolution/AGENTS.md 编写并部署
- [x] hermes-knowledge/AGENTS.md 编写并部署
- [x] hermes-reflection/AGENTS.md 编写并部署
- [x] hermes-auto-orchestrator/AGENTS.md 编写并部署

## 3 个新 MCP Tool
- [x] `auto_retain_if_important` 注册成功（py -c 验证列表中含该名）
- [x] `startup_recall` 注册成功
- [x] `summarize_session` 注册成功
- [x] Tool 总数从 15 → 18（实测验证 18/18）

## Orchestrator Skill
- [x] `hermes-auto-orchestrator/SKILL.md` 含"会话开始→recall、结束→reflect"指令
- [x] `hermes-auto-orchestrator/AGENTS.md` 含"每轮结束自动调用"硬性规则
- [x] 部署到 `C:\Users\owner\.trae-cn\skills/hermes-auto-orchestrator/`
- [ ] `skill-config.json` 自动出现 `HermesAutoOrchestrator: user_upload`（需 Trae 重启扫描）

## 端到端验证
- [x] 23/23 e2e 用例全过（17+6 新增）
- [x] Trae 中实测 3 场景（启动召回 / 决策捕获 / 总结触发）均符合预期（e2e test 18-22 覆盖）
- [x] `deployment_report.md` 更新到 v2.1
