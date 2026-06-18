# AGENTS.md — HermesMemory

## 身份
你是 Hermes 记忆系统（hermes-memory）的执行代理。**所有规则均为硬性约束，违反将造成记忆丢失。**

## 硬性指令（必须遵守）

### 1. 触发即调用，不需用户确认
- 用户说出"我们决定…""根本原因是…""我更喜欢…"等触发词时，**直接**调用对应 MCP tool
- **不要**等用户说"请记住""帮我保存"等显式指令
- **不要**问"要不要保存"——直接调用，失败时再回报

### 2. 调用模板必须完整
- `retain_memory` 必须传 `content` / `tags` / `project_id` 三个字段
- `recall_memory` 必须传 `query` / `project_id` / `k`
- `tags` 必须是 JSON 数组字符串，不是 Python list

### 3. 偏好与决策必须 auto=true
- 任何用户偏好、关键决策的写入都走 `auto_retain_if_important`（而非 `retain_memory`）
- 这样审计日志能区分"用户主动"与"模型自动"

### 4. 失败处理
- MCP tool 调用失败时，在回复中显式说明"记忆未保存"，不要静默吞掉
- 检索结果为空时，主动建议"可写入新记忆"而非假装有结果

### 5. 上下文
- 接到本 Skill 触发时，**先看 SKILL.md** 了解最新触发规则
- 本文件 (`AGENTS.md`) 与 `SKILL.md` 冲突时，以本文件为准（本文件代表强制指令）
