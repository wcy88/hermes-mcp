# Trae Solo CN 自动调用 / 学习 / 总结 记忆 Spec

## Why
当前 4 个 Hermes SKILL.md 仅含**被动触发规则**（"应当""建议"），模型读不读、读后是否执行完全靠自觉。本阶段要让 Trae Solo CN 在日常对话中**真正自动**完成：
- **自动调用** —— 关键决策 / 用户偏好 / Bug 根因被识别时，无须用户说"记住"就写入记忆
- **自动学习** —— 跨会话、跨项目的成功模式被自动沉淀为 `permanent` 记忆
- **自动总结** —— 长会话结束、阶段性任务完成时，自动反思并固化经验
- **自动检索** —— 用户提"之前…"时，无须用户提示就调 `recall_memory`

实现方式：把"建议"升级为"必须"、用规则文件固化触发条件、加 session-level 钩子、给模型看一段 system-level 的指令前缀。

## What Changes
- **强化** 4 个 SKILL.md 触发规则，从"建议"升级为"必须"，并把条件改成机器可解析的关键词 / 正则模式
- **新增** 4 个 Skill 对应的 `AGENTS.md`，内容是"模型必须遵守的硬性指令"
- **新增** 顶层 `hermes-auto-orchestrator/SKILL.md` + `AGENTS.md`，作为统一入口（"会话开始 → 调 recall；会话结束 → 调 reflect"）
- **新增** MCP server 端的 3 个新 tool：
  - `auto_retain_if_important(content, project_id, source="user"|"assistant")` —— 内部调用 `retain_memory` 并打 `auto=true` 审计标记
  - `summarize_session(messages, project_id)` —— 用本地规则引擎做章节摘要、关键决策抽取
  - `startup_recall(project_id, last_n=5)` —— 会话开始时拉取最近 N 条 `permanent` + `long_term` 记忆作为上下文
- **新增** `hermes_memory_mcp/orchestrator/` 模块（`startup.py` / `shutdown.py` / `autodecide.py`），封装上述逻辑
- **更新** 4 个 SKILL.md 的"数据安全"小节，把新数据目录 `E:\hermes-project\hermes-mcp\.hermes_data` 写明
- **更新** `.trae/mcp.json` 与 `.trae-cn/skills/`，部署新 Skill

## Impact
- Affected specs: `enhance-hermes-memory-mcp`（v2.0 基础）、`debug-and-deploy-hermes-mcp`（部署链路）
- Affected code:
  - 新增 `hermes_memory_mcp/orchestrator/{startup,shutdown,autodecide}.py`
  - 修改 `hermes_memory_mcp/server.py`（注册 3 个新 tool）
  - 修改 `hermes_memory_mcp/core/memory_manager.py`（添加 `auto=true` 审计标记）
  - 新增 `skills/hermes-auto-orchestrator/{SKILL.md,AGENTS.md}`
  - 修改 4 个原 SKILL.md + 新增 4 个对应 `AGENTS.md`

## ADDED Requirements

### Requirement: 会话启动自动召回
系统 SHALL 在每次 Trae 对话开始（或每次新会话）时，**自动**调用 `startup_recall(project_id=<当前项目>, last_n=5)`，把结果注入模型上下文。

#### Scenario: 首次会话
- **WHEN** 用户在 Trae 中开启新对话且指定了项目
- **THEN** 自动调用 startup_recall；若无项目标识，使用 `default` 项目
- **THEN** 返回 5 条最近的 `permanent` + `long_term` 记忆供模型参考

### Requirement: 关键决策自动保留
系统 SHALL 在用户做出"技术选型 / 架构决策 / Bug 根因 / 接口规范 / 不可逆设计"等行为时，**自动**调用 `auto_retain_if_important`。

#### Scenario: 决策被识别
- **WHEN** 用户消息含"我们决定…"、"选用 X 因为…"、"根本原因是…"、"我同意方案"
- **THEN** 自动调用 `auto_retain_if_important` 写入记忆
- **THEN** 审计日志标记 `auto=true` 区别于用户主动调用

### Requirement: 长会话结束自动反思
系统 SHALL 在每轮对话结束（assistant 回复生成完成）或用户说"今天就到这""总结一下"时，**自动**调用 `summarize_session`。

#### Scenario: 会话结束信号
- **WHEN** 对话流结束 / 用户说"总结"
- **THEN** `summarize_session` 抽取本会话的：关键决策 / Bug 教训 / 用户偏好 / 跨会话引用
- **THEN** 调用 `reflect_on_content` 把反思结果固化为 `permanent` 记忆

### Requirement: 用户偏好自动学习
系统 SHALL 自动捕获用户表达的所有偏好句式（"我喜欢…"、"以后都…"、"别再…"），写入 `permanent` 记忆。

#### Scenario: 偏好被识别
- **WHEN** 用户消息含"我更喜欢 A 而不是 B"、"以后都用 C"、"不要再 D"
- **THEN** 写入 `permanent` 类型，tag = `["user-preference", "auto-learn"]`

### Requirement: 跨项目经验自动沉淀
系统 SHALL 在 `permanent` 记忆被同一项目写入 ≥ 3 次时，**自动**询问用户"是否沉淀到 global"（不在用户未确认前自动迁移）。

### Requirement: 强化 4 个原 Skill 触发规则
原 hermes-memory / hermes-evolution / hermes-knowledge / hermes-reflection 的 SKILL.md 触发规则须从"建议""应当"升级为"必须"，并补全对应的 `AGENTS.md` 作为模型必读文件。

## MODIFIED Requirements

### Requirement: SKILL.md 触发规则文本强度
**原 Requirement**: 触发规则以"建议""可以"措辞
**新 Requirement**: 触发规则统一使用"必须"措辞；每个规则附 1 个正则关键词示例（如"我们决定.*"），方便模型识别

### Requirement: 数据存储路径
**原 Requirement**: 数据存储 `~/.trae/hermes_memory/`
**新 Requirement**: 数据存储 `<项目根>/.hermes_data/`，路径由 `BASE_DIR` 决定（`hermes_memory_mcp/utils/config.py`）

## REMOVED Requirements

无。

## 部署与回滚
- 部署后向用户演示 3 个场景：
  1. 打开新会话 → 自动注入 5 条历史记忆
  2. 用户说"我们决定用 X" → 自动写入并审计
  3. 用户说"总结一下" → 自动反思并固化
- 回滚：删 `skills/hermes-auto-orchestrator/`，回退 4 个 SKILL.md，删 3 个新 tool 注册
