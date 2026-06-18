# Hermes 增强记忆与进化系统 Spec

## Why
现有 `hermes_memory_mcp_server.py` 已实现 Hermes 核心记忆闭环（retain→recall→reflect→evolve），但存在：
- 单一巨型文件，模块边界不清
- 缺少记忆去重/合并/重要性评分
- 无备份恢复、配置管理、审计日志
- 中文语义处理弱、无跨项目知识关联
- 进化策略参数写死，自适应能力不足
- 仅 1 个 Skill，未拆分为可组合的多个 Skills

本 Spec 将其重写为 Trae Solo CN 友好的多 Skill + MCP 架构，同时保留并强化所有原优势。

## What Changes
- **重构** 单文件为分层模块包（`mcp_server` / `core` / `nlp` / `storage` / `evolution` / `skills`）
- **新增** 记忆重要性评分 + Ebbinghaus 遗忘曲线动态衰减
- **新增** 记忆去重（基于语义+内容指纹）与合并
- **新增** 记忆压缩/摘要链（长内容自动分层摘要）
- **新增** 跨项目知识图谱链接（受控共享）
- **新增** 中文增强 NLP（jieba 分词 + 技术词典 + 句法模式）
- **新增** 备份/恢复、配置管理、结构化审计日志
- **新增** 进化策略自适应（参数可热更新、策略可注入）
- **拆分** 为 4 个独立 Skills：`hermes-memory` / `hermes-evolution` / `hermes-reflection` / `hermes-knowledge`
- **新增** 异步批量 API（`batch_retain` / `batch_recall`）
- **保留** 五级记忆生命周期、本地 Embedding、ChromaDB+SQLite、零外部 LLM 依赖

## Impact
- Affected specs: 无（新建）
- Affected code: `requrement.md` 中的原型 → 重写为以下结构：
  - `hermes_memory_mcp/`（包根）
  - `hermes_memory_mcp/server.py`（MCP 入口）
  - `hermes_memory_mcp/core/memory_manager.py`
  - `hermes_memory_mcp/core/lifecycle.py`
  - `hermes_memory_mcp/core/importance.py`
  - `hermes_memory_mcp/core/dedup.py`
  - `hermes_memory_mcp/nlp/local_nlp.py`
  - `hermes_memory_mcp/nlp/zh_enhance.py`
  - `hermes_memory_mcp/storage/vector_store.py`
  - `hermes_memory_mcp/storage/metadata_store.py`
  - `hermes_memory_mcp/storage/knowledge_graph.py`
  - `hermes_memory_mcp/evolution/engine.py`
  - `hermes_memory_mcp/evolution/strategies.py`
  - `hermes_memory_mcp/utils/config.py`
  - `hermes_memory_mcp/utils/audit.py`
  - `hermes_memory_mcp/utils/backup.py`
  - `skills/hermes-memory/SKILL.md`
  - `skills/hermes-evolution/SKILL.md`
  - `skills/hermes-reflection/SKILL.md`
  - `skills/hermes-knowledge/SKILL.md`
  - `mcp.json`
  - `requirements.txt`
  - `README.md`

## ADDED Requirements

### Requirement: 五级记忆生命周期（保留原能力）
系统 SHALL 提供 `temporary / short_term / medium_term / long_term / permanent` 五级生命周期。
- 各级默认时长：1h / 24h / 30d / 365d / 永久
- 时长可在 `config.yaml` 覆盖
- 到期记忆由 `clean_expired_memories` 清理

#### Scenario: 自动分类
- **WHEN** 调用 `retain_memory` 且未指定 `memory_type`
- **THEN** 系统按内容长度+关键词+标签自动判定类型

### Requirement: 记忆重要性评分与动态衰减
系统 SHALL 为每条记忆计算 `importance_score ∈ [0, 1]`，并按 Ebbinghaus 曲线随时间衰减。

#### Scenario: 评分依据
- **WHEN** 写入记忆
- **THEN** 综合内容长度、标签权重、来源类型、初始访问频次计算初始分数

#### Scenario: 衰减
- **WHEN** 检索时
- **THEN** 当前分数 = 初始分数 × exp(-decay_rate × elapsed_hours)

### Requirement: 记忆去重与合并
系统 SHALL 在写入时检测重复（语义相似度 > 0.92 或 content_hash 一致）。

#### Scenario: 重复命中
- **WHEN** 检测到重复
- **THEN** 合并 tags、更新 `last_accessed` 与 `access_count`，不创建新记录

#### Scenario: 近似合并
- **WHEN** 相似度 ∈ [0.75, 0.92]
- **THEN** 标记为 `related` 候选，由用户/agent 决定是否合并

### Requirement: 记忆压缩与摘要链
系统 SHALL 对长内容（> 500 字）自动生成三级摘要：`headline(≤30字) / summary(≤120字) / full`。

#### Scenario: 检索返回
- **WHEN** 检索结果默认仅返回 `headline + summary`
- **THEN** 通过 `expand=true` 参数可获取 full 内容

### Requirement: 中文增强 NLP
系统 SHALL 在英文规则匹配之外，加入：
- jieba 分词 + 技术词典
- 中文实体识别（项目名/库名/函数名）
- 中文关键词权重（idf + 位置）

#### Scenario: 混合中英文
- **WHEN** 输入 "使用 FastAPI 框架开发 RAG 系统"
- **THEN** 提取 entities: ["FastAPI", "RAG", "系统"]；keywords: ["FastAPI", "开发", "RAG", "系统"]

### Requirement: 跨项目知识图谱链接
系统 SHALL 支持受控的跨项目关联：`project_id=global` 的记忆可被其他项目检索为"全局知识"。

#### Scenario: 跨项目引用
- **WHEN** 项目 A 检索时无结果
- **THEN** 自动回退到 `global` 范围，结果标注 `source_project`

### Requirement: 进化引擎自适应
系统 SHALL 提供至少 3 个进化指标：`retrieval_relevance / storage_efficiency / learning_efficiency`，参数可热更新。

#### Scenario: 参数注入
- **WHEN** 通过 `update_strategy(strategy_name, params)` 调用
- **THEN** 新参数立即生效且持久化到 `evolution_strategies` 表

### Requirement: 备份与恢复
系统 SHALL 支持一键备份（导出 SQLite + ChromaDB 为 zip）和按时间点恢复。

#### Scenario: 备份
- **WHEN** 调用 `backup_memory(output_path)`
- **THEN** 生成 `{timestamp}_hermes_backup.zip` 包含全部数据

### Requirement: 结构化审计日志
系统 SHALL 记录所有 `retain/recall/reflect/evolve/clean` 调用到 `audit_log` 表。

#### Scenario: 审计查询
- **WHEN** 调用 `get_audit_log(project_id, since)`
- **THEN** 返回按时间倒序的事件列表

### Requirement: 配置管理
系统 SHALL 读取 `~/.trae/hermes_memory/config.yaml`，支持：模型路径、生命周期时长、衰减率、阈值、备份目录等。

#### Scenario: 配置加载
- **WHEN** 启动时
- **THEN** 加载配置，缺失字段使用默认值，并记录到 `config_loaded` 审计事件

### Requirement: 异步批量 API
系统 SHALL 提供 `batch_retain(items: List[dict])` 与 `batch_recall(queries: List[dict])`。

#### Scenario: 批量写入
- **WHEN** 一次写入 > 10 条
- **THEN** 使用单事务+单次 embedding 批编码，性能优于循环

### Requirement: 多 Skills 拆分
系统 SHALL 暴露 4 个独立 Skills，每个 SKILL.md 描述独立能力与触发规则：
- `hermes-memory`：核心 retain/recall
- `hermes-evolution`：evolve/clean/stats
- `hermes-reflection`：reflect
- `hermes-knowledge`：跨项目知识图谱查询

#### Scenario: Skill 独立调用
- **WHEN** 用户只关心"进化策略"时
- **THEN** 可单独加载 `hermes-evolution` Skill，行为一致

## MODIFIED Requirements
无（新建项目，无既有需求需要修改）

## REMOVED Requirements
无

## 非目标（明确不做）
- 不引入云端 LLM/Embedding API
- 不引入额外重型框架（保持轻量）
- 不做 Web UI（Trae Chat 内对话即可）
- 不做分布式部署（单机本地）
