# Hermes-MCP v2.2 演进 Spec

## Why
v2.1 已在 Trae Solo CN 落地「自动调用 / 学习 / 总结 / 检索」闭环（18 个 MCP Tool + 5 个 Skill + 23/23 e2e）。基于 [reference-hermes-agent-online](../reference-hermes-agent-online/) 调研，识别出 5 个**有源码证据**的 P0/P1 改进点。本阶段要按源码级原理实施升级，让 v2.2 在「检索质量 / 上下文效率 / 数据安全」上追上业界主流（Letta / Mem0 / Hermes Agent）。

## What Changes

### 1. 检索增强（P0-1）
- **新增** `MultiSignalRecall` 类，照搬 Mem0 `score_and_rank` 公式
- **修改** `MemoryManager.recall()`，从单向量改为 3 路加性融合（cosine + BM25 + entity_boost）
- **新增** `over_fetch` 机制：内部 `limit = top_k * 4`

### 2. 三层 System Prompt（P0-2）
- **新增** `SystemPromptBuilder` 类，3 段组装：stable / context / volatile
- **新增** FROZEN SNAPSHOT 机制：stable 段写回 SQLite，会话期间不变（用于 prefix cache 优化）
- **修改** `startup_recall` 输出格式，含 3 段标记

### 3. on_pre_compress + anti-injection（P0-3）
- **新增** `PreCompressHook`：上下文压缩前自动捕获关键信息
- **新增** `StreamingSanitizer`：清洗跨 chunk 的 prompt injection
- **新增** 7-day rule 过滤："会过期的事实"拒绝写入 permanent

### 4. Linked Memory（P1-4）
- **修改** `memory_lifecycle` 表 schema，加 `related_memory_ids TEXT` 字段
- **修改** `MemoryManager.retain()`，写入时记录关联记忆
- **新增** `recall_linked(memory_id)` 工具

### 5. self-healing fallback（P1-5）
- **修改** `VectorStore.query()`，ChromaDB 异常时自动回退到 SQLite LIKE 检索
- **新增** `VectorStore.health_check()` 健康检查
- **修改** `MemoryManager.recall()` 末尾加自愈逻辑

### 6. 部署
- 18 → **22 个 MCP Tool**（+4 个新 Tool）
- e2e 测试：23 → **30+ 用例**
- 不破坏 v2.1 任何对外接口

## Impact
- Affected specs: `trae-auto-memory`（v2.1 基线）、`reference-hermes-agent-online`（调研结论）
- Affected code:
  - 新增 `hermes_memory_mcp/orchestrator/multisignal.py`（P0-1）
  - 新增 `hermes_memory_mcp/orchestrator/system_prompt.py`（P0-2）
  - 新增 `hermes_memory_mcp/orchestrator/pre_compress.py` + `streaming_sanitizer.py`（P0-3）
  - 修改 `hermes_memory_mcp/core/memory_manager.py`（P0-1/3/4/5 多处）
  - 修改 `hermes_memory_mcp/storage/vector_store.py`（P1-5）
  - 修改 `hermes_memory_mcp/storage/metadata_store.py`（P1-4 schema 迁移）
  - 新增 `hermes_memory_mcp/server.py` 注册 4 个新 Tool
  - 新增 `tests/test_v22.py`（7+ 个 e2e 用例）
  - 不修改 `skills/*/SKILL.md`（除非 Tool 数量变化要更新部署文档）

## ADDED Requirements

### Requirement: 多信号融合检索
系统 SHALL 实现 3 路加性融合（cosine + BM25 + entity_boost），照搬 Mem0 `score_and_rank` 公式：
`combined = (s + b + e) / max_possible`，分母自适应 1.0/2.0/2.5/1.5。

#### Scenario: 检索质量提升
- **WHEN** 用户调 `recall_memory` 或 `startup_recall`
- **THEN** 检索结果按 3 路加性分数排序
- **THEN** over_fetch 4 倍后再 top_k
- **THEN** 当 e2e 跑通后，recall 平均 `avg_relevance` ≥ 0.75（v2.1 实测 0.65）

### Requirement: 三层 System Prompt
系统 SHALL 把 system prompt 拆为 stable / context / volatile 三段：
- **stable** —— 工具描述、AGENTS 硬性指令，**会话期间不变**（prefix cache 命中率）
- **context** —— 加载的 Skill 描述、本次会话目标
- **volatile** —— 当前对话历史、临时状态

#### Scenario: 启动时构造
- **WHEN** 模型在会话开始调 `startup_recall`
- **THEN** 构造 3 段 prompt 并返回
- **THEN** stable 段在 SQLite 中持久化（FROZEN SNAPSHOT）

### Requirement: on_pre_compress 自动捕获
系统 SHALL 在上下文压缩前自动捕获关键信息，调 `auto_retain_if_important`。

#### Scenario: 压缩前不丢决策
- **WHEN** 上下文长度超阈值（默认 80% of max_tokens）
- **THEN** 触发 `pre_compress_hook`
- **THEN** 扫描待压缩文本中"我们决定.*""根本原因"等正则
- **THEN** 命中即调 `auto_retain_if_important`

### Requirement: anti-injection 清洗
系统 SHALL 在流式输出时清洗 prompt injection 攻击（用户伪造 system message 等）。

#### Scenario: 清洗跨 chunk 注入
- **WHEN** 检测到 `<|system|>` / `<|im_start|>` / `system:` 等标记
- **THEN** 替换为 `<INJECTION_BLOCKED>` 占位符
- **THEN** 写 audit_log 记录 injection 事件

### Requirement: 7-day Rule
系统 SHALL 拒绝写入"会过期的事实"到 permanent（基于关键词如"今天""明天""本周"）。

#### Scenario: 时效性过滤
- **WHEN** 写入 `permanent` 类型记忆
- **THEN** 检测时效性关键词，命中则降级为 `medium_term` + 警告

### Requirement: Linked Memory 关联
系统 SHALL 在写入记忆时记录关联记忆 ID（Mem0 `linked_memory_ids` 模式）。

#### Scenario: 关联记忆追溯
- **WHEN** `retain_memory` 写入时检测到与历史记忆的语义关联
- **THEN** 把关联 memory_id 写入 `related_memory_ids` 字段
- **THEN** `recall_linked(memory_id)` 可一次拉取所有关联

### Requirement: self-healing fallback
系统 SHALL 在向量检索异常时自动回退到 SQL LIKE。

#### Scenario: ChromaDB 不可用
- **WHEN** `VectorStore.query()` 抛异常
- **THEN** 自动 fallback 到 `MetadataStore.like_search(query)`
- **THEN** audit_log 记录 `vector_fallback=true`

## MODIFIED Requirements

### Requirement: Tool 注册数
- 之前（v2.1）：18 个 Tool
- 之后（v2.2）：**22 个 Tool**（+ `multi_signal_recall`, `build_system_prompt`, `recall_linked`, `vector_health_check`）

### Requirement: 数据 schema
- `memory_lifecycle` 表新增 `related_memory_ids TEXT`（JSON 数组）
- 迁移逻辑：v2.1 → v2.2 自动 ALTER TABLE

## REMOVED Requirements
无
