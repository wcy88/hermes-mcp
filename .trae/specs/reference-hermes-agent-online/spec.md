# Hermes Agent 在线参考调研 Spec

## Why
本地 v2.1 的 hermes-mcp 已经实现「自动调用 / 学习 / 总结 / 检索」闭环，但缺乏对**外部公开的 hermes agent / memory agent** 设计思路的横向对比。本阶段要调研网上（特别是 NousResearch Hermes 系列 + 主流 memory agent 框架）是如何实现这三个维度的：
- **自动记住** —— 哪些 trigger / 哪些写入策略
- **自动学习 / 进化** —— 反思 / 反馈 / 策略调整
- **会话时自动读取** —— 上下文注入 / 检索时机

输出对比报告 + 可借鉴项，避免重复造轮子或遗漏业界最佳实践。

## What Changes
- **新增** `research/online-hermes/` 目录，存放调研产物
  - `online-hermes-comparison.md` —— 对比分析报告（核心交付）
  - `references.md` —— 所有引用的 GitHub README / 论文 / 博客链接
- **新增** `skills/hermes-auto-orchestrator/SKILL.md` 中加入「参考业界实践」一节（基于调研结论）
- **不修改** 任何 v2.1 已交付的代码与配置（这是研究任务，不动 v2.1 现状）

## Impact
- Affected specs: `trae-auto-memory`（v2.1 已完成，作为本调研的"现状"基线）
- Affected code: 仅 `skills/hermes-auto-orchestrator/SKILL.md` 末尾加一节（约 20 行）
- 不影响：`hermes_memory_mcp/` 任何业务代码、e2e 测试、数据目录

## ADDED Requirements

### Requirement: 自动记住机制调研
系统 SHALL 调研 ≥ 3 个公开的 hermes / memory agent 项目，记录其「自动记住」机制。

#### Scenario: 调研覆盖度
- **WHEN** 调研完成
- **THEN** 至少覆盖：NousResearch Hermes（model + agent）、MemGPT / Letta、LangChain Memory 模块、Mem0
- **THEN** 每个项目记录：触发方式（事件 / 显式 / 自动）、写入粒度（chunk / session / turn）、去重策略、生命周期模型

### Requirement: 自动学习 / 进化机制调研
系统 SHALL 调研 ≥ 3 个公开项目的「自动学习 / 进化」机制。

#### Scenario: 学习闭环覆盖度
- **WHEN** 调研完成
- **THEN** 至少覆盖：反思触发器、模式提取算法、参数自适应（如 MemGPT 的 archival storage）、用户反馈回路（点赞 / 修正）
- **THEN** 输出每个项目对应的"自我进化"是否有真实落地（不是仅文档）

### Requirement: 自动检索机制调研
系统 SHALL 调研 ≥ 3 个公开项目的「会话时自动读取记忆」机制。

#### Scenario: 检索注入覆盖度
- **WHEN** 调研完成
- **THEN** 至少覆盖：上下文窗口管理、向量检索 + 关键词混合、长期记忆压缩、跨会话回忆（recall）
- **THEN** 区分"懒加载"（按需查询）vs "预加载"（会话开始注入）

### Requirement: 对比分析 + 可借鉴项
系统 SHALL 输出 v2.1 现状与外部项目的对比表，并明确哪些值得借鉴。

#### Scenario: 对比报告完整性
- **WHEN** 调研完成
- **THEN** `online-hermes-comparison.md` 必须含：
  - 至少 3 个项目的特性对比矩阵
  - v2.1 现状对照行
  - 「可借鉴 / 暂不借鉴」结论（每项 ≥ 1 句说明）
  - 不强求全面超越，但要给出明确的差异化定位

## MODIFIED Requirements
无（仅研究任务，不动 v2.1 已交付的 18 个 Tool 与 5 个 Skill）

## REMOVED Requirements
无
