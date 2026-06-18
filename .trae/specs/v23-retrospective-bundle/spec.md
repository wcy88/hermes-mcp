# v23 Retrospective & Bundle Spec

## Why
v23-self-evolution 已完成（51/51 e2e + 31 MCP Tool），需要一份结构化复盘报告总结这次演进的来龙去脉、决策、产出、教训，并把全部交付物打包归档以便交付 / 留底 / 二次开发。

## What Changes
- 新增 `tests/RETROSPECTIVE_v23.md`：完整复盘报告（背景 / 决策 / 实施 / 验证 / 教训）
- 新增 `tests/v23_bundle_<timestamp>.zip`：v23 全部交付物的打包
  - spec 3 份
  - 8 个新增/修改的源文件
  - 3 份 e2e 测试
  - deployment_report 第 9 节
- 复盘必须包含：5 大决策、4 个修复点、3 大能力验证截图、未来 4 个待办

## Impact
- Affected specs: `v23-self-evolution` (已 finished，作为被复盘对象)
- Affected code: 无（仅新增 1 份 md 报告 + 1 份 zip）
- Affected docs: `tests/RETROSPECTIVE_v23.md`（新增）
- Affected bundle: `tests/v23_bundle_*.zip`（新增）

## ADDED Requirements
### Requirement: v23 复盘报告
系统 SHALL 生成 `tests/RETROSPECTIVE_v23.md`，包含：
- **背景**：v2.1 → v2.2 → v2.3 演进驱动力
- **目标**：3 大自进化能力定义
- **决策日志**：5 大关键决策（spec 模式选型 / change-id 命名 / APScheduler 降级策略 / audit 双写 try/except / cross_project SQL 改写）
- **实施清单**：3 大能力 + 9 个 Tool + 31 个 Tool 总数
- **验证证据**：51/51 e2e 全过日志 + 3 大能力 smoke test 输出
- **Bug 修复**：4 个修复点（docstring \U / audit_log 列缺失 ×2 / 缩进错误）
- **借鉴点状态表**：v2.1/v2.2/v2.3 借鉴业界（NousResearch/Letta/Mem0）的状态汇总
- **未来路线图**：v2.4+ 4 个候选方向

#### Scenario: 复盘完整
- **WHEN** 用户 / 团队 review v23 工作
- **THEN** RETROSPECTIVE_v23.md 提供从背景到验证的全链路记录，无需翻看多次对话

### Requirement: v23 文件打包
系统 SHALL 生成 zip 包 `tests/v23_bundle_<YYYYMMDD_HHMMSS>.zip`，包含：
- `.trae/specs/v23-self-evolution/{spec,tasks,checklist}.md` (3 份)
- `hermes_memory_mcp/orchestrator/skill_factory.py`
- `hermes_memory_mcp/orchestrator/scheduler.py`
- `hermes_memory_mcp/orchestrator/trajectory.py`
- `hermes_memory_mcp/orchestrator/nudges/{__init__,clean_expired,compress_long_session,reflect_unreflected,cold_memory_warmup,cross_project_promote,health_check}.py` (7 份)
- `tests/test_v23.py`
- `tests/deployment_report.md`（含第 9 节 v2.3 总结）
- `tests/RETROSPECTIVE_v23.md`（自身）

#### Scenario: 打包成功
- **WHEN** 运行打包脚本
- **THEN** zip 文件存在 + 大小 > 10KB + 解压后 ≥ 15 份文件

## MODIFIED Requirements
无（这是独立交付任务，不改 v23 任何代码）

## REMOVED Requirements
无

## 不破坏 v2.3
- 任何 v23 实现代码、测试、Tool、nudge 行为均**只读引用**，不允许修改
- 仅生成新增文档 + zip 包
