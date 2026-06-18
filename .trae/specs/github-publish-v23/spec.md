# GitHub Publish v23 Spec

## Why
v23-self-evolution 全部交付物（51/51 e2e + 31 Tool + 3 大自进化能力）已在本地完成验证并打包为 `tests/v23_bundle_*.zip`。现需把 v23 相关必要文件**上传到 GitHub 仓库**（owner: wcy88，私有），作为可分享 / 二次开发 / 留底 的正式交付。

## What Changes
- 把 `e:\hermes-project\hermes-mcp` 初始化为 git 仓库
- 用 WebFetch / GitHub REST API（需 PAT）创建 `wcy88/hermes-mcp` 私有仓库
- 用 git 添加必要文件、提交、推送到 remote
- 必要文件清单（覆盖 v23 + 项目基础）：
  - **核心 MCP 源码**：`hermes_memory_mcp/` 全量（server.py + core/ + storage/ + orchestrator/ + utils/）
  - **Skills**：`skills/` 下 5 个 hermes skill + `skills/draft/` 模板
  - **e2e 测试**：`tests/test_*.py` + `verify_migration.py`
  - **部署 / 复盘**：`tests/deployment_report.md` + `tests/RETROSPECTIVE_v23.md`
  - **打包脚本**：`tests/build_v23_bundle.py`
  - **spec 文档**：`.trae/specs/v22-evolution/` + `v23-self-evolution/` + `v23-retrospective-bundle/`
  - **MCP 配置**：`.trae/mcp.json`
  - **项目元数据**：`README.md` + `requirements.txt` + `.gitignore`

## Impact
- Affected specs: `v23-self-evolution`（已 finished，作为被发布对象）
- Affected code: 全部项目代码（仅 git add，不改逻辑）
- Affected docs: `README.md`（可能新增仓库说明）
- Affected git: 初始化 .git + 添加 remote

## ADDED Requirements
### Requirement: GitHub 仓库创建
系统 SHALL 通过 GitHub REST API（POST /user/repos）在 owner=wcy88 下创建私有仓库 `hermes-mcp`：
- 认证：Bearer PAT
- name: `hermes-mcp`
- description: `Hermes Memory MCP v2.3 - 本地增强型记忆系统 + 自我进化能力`
- private: true
- auto_init: false（避免冲突）

#### Scenario: 仓库创建成功
- **WHEN** API 返回 201
- **THEN** 获得 clone_url（HTTPS）+ node_id

### Requirement: Git 本地仓库初始化
系统 SHALL 在 `e:\hermes-project\hermes-mcp` 执行：
- `git init -b main`
- `git config user.name "wcy88"` + `git config user.email "wcy88@users.noreply.github.com"`
- `git remote add origin https://github.com/wcy88/hermes-mcp.git`
- `.gitignore` 排除：`__pycache__/`, `*.pyc`, `*.db`, `.hermes_data/`, `vector_db/`, `.env`, `backups/`, `node_modules/`, `tests/v23_bundle_*.zip`（> 100KB 不上传，作为 release asset）

#### Scenario: 仓库初始化成功
- **WHEN** 运行 `git status`
- **THEN** 输出 "On branch main" + "nothing to commit"（or 待提交清单）

### Requirement: 文件提交 + 推送
系统 SHALL 把必要文件 `git add` + `git commit -m "..."` + `git push -u origin main`：
- 提交信息：Conventional Commits 风格
- 推送时 PAT 作为 HTTPS URL 密码

#### Scenario: 推送成功
- **WHEN** `git push` 返回 0
- **THEN** 远程 main 分支包含所有必要文件

## MODIFIED Requirements
- `README.md`（新增或更新）说明 v23 三大能力 + 51/51 e2e 状态
- `.gitignore`（新增）排除不应上传的文件

## REMOVED Requirements
无

## 不破坏 v23
- v23 全部源文件、测试、Tool、nudge 行为**只读引用**，不允许修改
- 仅新增 .gitignore / README.md（如缺）+ 一次性 git 推送

## 风险与决策
- **认证**：需用户 GitHub PAT（带 `repo` 权限）
- **PAT 存放**：建议用户输入时直接 echo + pipe 临时用，**不写入文件**
- **失败回滚**：如推送失败，不强推，给出明确错误
