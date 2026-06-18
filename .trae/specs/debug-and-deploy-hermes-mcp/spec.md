# 调试运行 + 部署到 Trae Solo CN Spec

## Why
`enhance-hermes-memory-mcp` 已实现 22 个模块、15 个 MCP 工具、4 个 Skills，但还有 1 项 checklist 未通过——**完整端到端测试未执行**。本阶段需：
1. 安装全部依赖，补全端到端测试
2. 跑通全部 15 个 MCP 工具的真实调用
3. 修复测试中暴露的 bug
4. 把 MCP server + 4 个 Skills 部署到 Trae Solo CN 的 `.trae/` 目录

## What Changes
- **安装** requirements.txt 中全部 7 个依赖到本地 Python 环境
- **新增** 端到端测试脚本 `tests/test_e2e.py`，覆盖 15 个 tool 的真实调用
- **修复** 测试中暴露的所有 bug
- **部署** 到 `.trae/mcp.json`（替换占位符为绝对路径）+ `.trae/skills/hermes-*/SKILL.md`
- **生成** 部署报告（`tests/deployment_report.md`）：路径、工具清单、测试结果

## Impact
- Affected specs: `enhance-hermes-memory-mcp`（前序 spec，本阶段为后续）
- Affected code:
  - `hermes_memory_mcp/server.py`（可能需修 bug）
  - `hermes_memory_mcp/core/memory_manager.py`（可能需修 bug）
  - 新增 `tests/test_e2e.py`
  - 新增 `.trae/mcp.json`（项目根目录部署用）
  - 复制 `skills/*` 到 `.trae/skills/*`

## ADDED Requirements

### Requirement: 依赖安装
系统 SHALL 在用户 Python 环境中安装 requirements.txt 全部依赖（无报错）。

#### Scenario: 安装成功
- **WHEN** 执行 `pip install -r requirements.txt`
- **THEN** 7 个包全部安装成功，可被 `import` 验证

### Requirement: 端到端测试覆盖
系统 SHALL 提供 `tests/test_e2e.py`，对 15 个 MCP tool 全部执行真实调用并断言结果。

#### Scenario: retain/recall 闭环
- **WHEN** 写入一条记忆后立即检索
- **THEN** 能命中，包含正确 headline/summary/importance_score

#### Scenario: 去重合并
- **WHEN** 重复写入相同 content
- **THEN** 第二次返回 `"status": "merged"`，不创建新记录

#### Scenario: 跨项目回退
- **WHEN** 在 project_a 下查不到结果
- **THEN** 自动回退 global，结果带 `global_fallback: true`

#### Scenario: 反思生成永久记忆
- **WHEN** 调用 reflect_on_content
- **THEN** 反思结果以 permanent 类型保存，reflections 表新增 1 行

#### Scenario: 进化统计更新
- **WHEN** 调用 evolve_system
- **THEN** evolution_stats 表新增 1 行，optimization_actions 非空

#### Scenario: 备份/恢复
- **WHEN** 调用 backup_memory 后调用 restore_memory
- **THEN** zip 文件存在，restore 后数据完整

#### Scenario: 审计日志
- **WHEN** 调用任意 tool
- **THEN** audit_log 表新增对应事件

#### Scenario: 批量接口
- **WHEN** 调用 batch_retain(items_json=[...]) 一次写 3 条
- **THEN** 返回 `count: 3`，向量库新增 3 条

#### Scenario: 进化策略热更新
- **WHEN** 调用 update_strategy 修改 kg_depth
- **THEN** evolution_strategies 表对应行 params 更新

### Requirement: Bug 修复闭环
所有测试中暴露的 bug SHALL 在部署前修复并重新跑通。

#### Scenario: 失败转通过
- **WHEN** 测试中某用例失败
- **THEN** 修复代码、重新运行、该用例转为通过

### Requirement: 部署到 Trae Solo CN
系统 SHALL 将 MCP server 与 4 个 Skills 部署到 Trae 可识别的标准路径。

#### Scenario: MCP 配置文件就位
- **WHEN** 部署完成
- **THEN** 项目根目录存在 `.trae/mcp.json`，`args[0]` 为 hermes_memory_mcp_server.py 的绝对路径

#### Scenario: Skills 就位
- **WHEN** 部署完成
- **THEN** 项目根目录存在 `.trae/skills/hermes-memory/SKILL.md` 等 4 个文件

#### Scenario: 启动命令可执行
- **WHEN** Trae 通过 mcp.json 拉起 `python hermes_memory_mcp_server.py`
- **THEN** 输出中文启动横幅，stdio 监听就绪

## MODIFIED Requirements
无（不在前序 spec 范围内做语义修改）

## REMOVED Requirements
无

## 非目标
- 不修改 Trae 自身的 MCP 注册机制（只输出标准 `.trae/mcp.json` + `.trae/skills/`，由 Trae 自动发现）
- 不打包成可执行文件（保持 Python 源码部署）
- 不做云端发布
