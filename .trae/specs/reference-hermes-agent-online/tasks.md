# Tasks

- [x] Task 1: 列出候选项目清单
  - [x] SubTask 1.1: 候选 1: NousResearch Hermes（开源 LLM 系列的 agent 范式）
  - [x] SubTask 1.2: 候选 2: MemGPT / Letta（虚拟上下文管理 + 分层记忆）
  - [x] SubTask 1.3: 候选 3: LangChain Memory（多种 memory 抽象）
  - [x] SubTask 1.4: 候选 4: Mem0（生产级 memory layer）
  - [x] SubTask 1.5: 候选 5: Cognee / Graphlit（知识图谱派）

- [x] Task 2: 调研「自动记住」机制（README / 论文 / 博客级）
  - [x] SubTask 2.1: 每个候选项目抓 README / 论文 / 博客 3 类来源
  - [x] SubTask 2.2: 记录 4 个维度: 触发方式 / 写入粒度 / 去重 / 生命周期
  - [x] SubTask 2.3: 输出到 `research/online-hermes/auto-retain.md`（291 行 ✅）

- [x] Task 3: 调研「自动学习 / 进化」机制（README / 论文 / 博客级）
  - [x] SubTask 3.1: 反思触发器
  - [x] SubTask 3.2: 模式提取
  - [x] SubTask 3.3: 参数自适应
  - [x] SubTask 3.4: 用户反馈回路
  - [x] SubTask 3.5: 输出到 `research/online-hermes/auto-evolve.md`（210 行 ✅）

- [x] Task 4: 调研「会话时自动读取记忆」机制（README / 论文 / 博客级）
  - [x] SubTask 4.1: 上下文窗口管理
  - [x] SubTask 4.2: 检索算法
  - [x] SubTask 4.3: 长期记忆压缩
  - [x] SubTask 4.4: 注入时机
  - [x] SubTask 4.5: 输出到 `research/online-hermes/auto-recall.md`（319 行 ✅）

- [x] Task 5: 对比分析与可借鉴项（基于 Task 2/3/4 的 README 级结论）
  - [x] SubTask 5.1: 输出对比矩阵到 `research/online-hermes/online-hermes-comparison.md`（337 行 ✅）
  - [x] SubTask 5.2: v2.1 现状对照 ✅
  - [x] SubTask 5.3: 给出 6 条可借鉴项（要求 ≥ 3 ✅）
  - [x] SubTask 5.4: 给出 4 条「暂不借鉴」（要求 ≥ 2 ✅）

- [x] Task 6: 把可借鉴项落到 SKILL.md
  - [x] SubTask 6.1: 在 `skills/hermes-auto-orchestrator/SKILL.md` 末尾新增「参考业界实践」一节 ✅
  - [x] SubTask 6.2: 列 3 条具体借鉴点 + 每条 1-2 句说明 ✅
  - [x] SubTask 6.3: 同步到 `C:\Users\owner\.trae-cn\skills\hermes-auto-orchestrator\SKILL.md` ✅

- [x] Task 7: 【深化】源码级调研 — 读官方项目源代码
  - [x] SubTask 7.1: 选定 3 个最相关项目：NousResearch Hermes Agent、Letta、Mem0 ✅
  - [x] SubTask 7.2: 抓取每个项目的关键源文件 ✅
  - [x] SubTask 7.3: 读 `letta-ai/letta` 源码：607 行 + 14 段代码片段 ✅
  - [x] SubTask 7.4: 读 `mem0ai/mem0` 源码：799 行 + 11 段代码片段 ✅
  - [x] SubTask 7.5: 读 `NousResearch/hermes-agent` 源码：582 行 + 4 段代码片段（仓库确实存在！）✅
  - [x] SubTask 7.6: 输出 `research/online-hermes/source-code-analysis.md`：278 行 ✅
  - [x] SubTask 7.7: 提炼 v2.2 实现原理：`v22-design-principles.md` 973 行 + 13 段代码 ✅
  - [x] SubTask 7.8: 追加源码级结论到 `online-hermes-comparison.md`（176 行增量）✅

# Task Dependencies
- Task 2 / 3 / 4 依赖 Task 1（先有清单）
- Task 5 依赖 Task 2 / 3 / 4
- Task 6 依赖 Task 5
- Task 7 依赖 Task 2 / 3 / 4（先有 README 级结论知道读哪些源码）
- Task 5 可与 Task 7 并行（一个文档级，一个源码级）
