# Checklist

## 候选项目覆盖（README 级）
- [x] 至少调研 3 个公开的 hermes / memory agent 项目
- [x] 至少 1 个是 NousResearch Hermes 系列相关（`NousResearch/hermes-agent` 真实存在）
- [x] 至少 1 个是分层记忆类（Letta / MemGPT / Cognee）
- [x] 至少 1 个是 LLM 应用框架的 memory 模块（LangChain Memory）

## 三个维度调研（README 级）
- [x] `auto-retain.md` 含触发方式 / 写入粒度 / 去重 / 生命周期 4 个维度（291 行）
- [x] `auto-evolve.md` 含反思 / 模式提取 / 参数自适应 / 用户反馈 4 个维度（210 行）
- [x] `auto-recall.md` 含上下文管理 / 检索算法 / 长期压缩 / 注入时机 4 个维度（319 行）

## 对比报告
- [x] `online-hermes-comparison.md` 含 3 列以上对比矩阵（337 + 176 增量 = 838 行）
- [x] 含 v2.1 现状对照行（3 处 §4.1/§4.2/§4.3 + §10.4 源码级对照）
- [x] 6 条可借鉴项 + 4 条「暂不借鉴」（§6 / §7）
- [x] 每个对比项都有 ≥ 1 句结论（⭐/✅/⚠️/❌ 四级标注）

## 【深化】源码级调研（Task 7）
- [x] 选定 3 个最相关项目：NousResearch Hermes Agent、Letta、Mem0
- [x] Letta 源码已读：14 段真实代码片段 + 中文注释
- [x] Mem0 源码已读：11 段真实代码片段 + 中文注释
- [x] NousResearch Hermes Agent 源码已读：4 段真实代码片段（仓库真实存在！）
- [x] `source-code-analysis.md` 含 ≥ 15 段代码片段 + 注释解读（278 行）
- [x] `v22-design-principles.md` 提炼 3 条核心原理（973 行 + 13 段代码）
- [x] `online-hermes-comparison.md` 末尾新增「源码级结论」一节（§10，176 行）

## 落到 SKILL.md
- [x] `skills/hermes-auto-orchestrator/SKILL.md` 末尾含「参考业界实践」一节（§6.1）
- [x] 该节列出 3 条具体借鉴点（混合派注入 / V3 流水线 / 实体传播衰减）
- [x] 同步到 `C:\Users\owner\.trae-cn\skills\hermes-auto-orchestrator\SKILL.md`

## 引用质量
- [x] 所有引用链接均可访问（GitHub / arXiv / 官方博客）
- [x] 源码引用含 GitHub commit SHA 或文件路径 + 行号
  - Mem0: `74771b4e76213da77d048ab1a13b926b4cb2cf4c` (2026-06-01)
  - Letta: main 分支具体文件路径 + 行号
  - Hermes Agent: v0.15.2 / 2026.5.29.2 release
