# Tasks

- [ ] Task 1: 准备发布前置
  - [ ] SubTask 1.1: 列出所有必要文件清单 + 确认体积
  - [ ] SubTask 1.2: 写 `.gitignore`（排除 pycache/db/vector_db 等）
  - [ ] SubTask 1.3: 写/更新 `README.md`（v23 三大能力说明 + 51/51 e2e 状态）

- [ ] Task 2: GitHub 仓库创建
  - [ ] SubTask 2.1: 获取 GitHub PAT（用户提供，临时使用不落地）
  - [ ] SubTask 2.2: 调用 `POST https://api.github.com/user/repos` 创建私有仓库 `wcy88/hermes-mcp`
  - [ ] SubTask 2.3: 验证仓库创建成功（GET 拿到 clone_url）

- [ ] Task 3: 本地 git 仓库初始化
  - [ ] SubTask 3.1: `git init -b main`
  - [ ] SubTask 3.2: 配置 user.name / user.email
  - [ ] SubTask 3.3: `git remote add origin https://github.com/wcy88/hermes-mcp.git`

- [ ] Task 4: 文件提交 + 推送
  - [ ] SubTask 4.1: `git add` 必要文件
  - [ ] SubTask 4.2: `git commit -m "feat: v2.3 self-evolution release"`
  - [ ] SubTask 4.3: `git push -u origin main`（PAT 作为 URL 密码）

- [ ] Task 5: 验证
  - [ ] SubTask 5.1: `git log --oneline` 显示提交
  - [ ] SubTask 5.2: WebFetch `https://github.com/wcy88/hermes-mcp` 看到仓库页面
  - [ ] SubTask 5.3: 验证必要文件已在远程

# Task Dependencies
- Task 1 可独立
- Task 2 依赖 Task 1.1（文件清单）
- Task 3 依赖 Task 2.3（拿到 clone_url）
- Task 4 依赖 Task 3 + 用户提供 PAT
- Task 5 依赖 Task 4
