# Checklist

## 前置准备
- [ ] 列出所有必要文件（v23 + 基础）
- [ ] `.gitignore` 写好
- [ ] `README.md` 写好

## GitHub 仓库
- [ ] 用户提供 GitHub PAT
- [ ] 仓库 `wcy88/hermes-mcp` 创建成功（201）
- [ ] 仓库是 private 可见性
- [ ] 拿到 clone_url

## 本地 git
- [ ] `e:\hermes-project\hermes-mcp` 是 git 仓库
- [ ] 分支为 main
- [ ] user.name = wcy88
- [ ] user.email 配置好
- [ ] remote origin = https://github.com/wcy88/hermes-mcp.git

## 推送
- [ ] `git status` 显示已跟踪文件
- [ ] 1 个初始 commit
- [ ] `git push -u origin main` 成功

## 验证
- [ ] 远程 main 分支存在
- [ ] GitHub 页面可访问（私有，需登录）
- [ ] 必要文件全部在远程
  - [ ] `hermes_memory_mcp/server.py`
  - [ ] `hermes_memory_mcp/orchestrator/skill_factory.py`
  - [ ] `hermes_memory_mcp/orchestrator/scheduler.py`
  - [ ] `hermes_memory_mcp/orchestrator/trajectory.py`
  - [ ] `hermes_memory_mcp/orchestrator/nudges/*.py` (7 份)
  - [ ] `tests/test_e2e.py` + `test_v22.py` + `test_v23.py`
  - [ ] `tests/RETROSPECTIVE_v23.md` + `deployment_report.md`
  - [ ] `tests/build_v23_bundle.py`
  - [ ] `skills/hermes-*/` (5 份)
  - [ ] `.trae/specs/v22-evolution/*` + `v23-self-evolution/*` + `v23-retrospective-bundle/*`
  - [ ] `.trae/mcp.json`
  - [ ] `README.md` + `.gitignore`

## 不破坏 v23
- [ ] v23 源文件未修改
- [ ] v23 e2e 仍 51/51 通过
- [ ] 仅新增 .gitignore / README.md（如缺）+ 一次性 git 推送
