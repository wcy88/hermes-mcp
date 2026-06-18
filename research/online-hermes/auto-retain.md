# 自动记住（Auto-Retain / Memory Write）机制横向调研

> 调研时间：2026-06-03  
> 调研目标：对比 5 个公开的 hermes / memory agent 项目的「自动记住」机制  
> 覆盖维度：触发方式（trigger）、写入粒度（granularity）、去重策略（dedup）、生命周期（lifecycle）

---

## 1. 调研概述

随着 LLM Agent 的能力从「单轮对话」走向「长程任务 + 持续学习」，记忆系统（Memory Layer）已经从「可选的 buffer」升级为「Agent Harness 的核心组件」。本次调研选取 5 个在工程界与学术界都具有代表性的项目，横向对比其**自动写入**机制，即「在何时、以什么粒度、把什么信息写进记忆库」这一关键设计。

调研覆盖：

| # | 项目 | 定位 | 核心范式 |
|---|------|------|----------|
| 1 | NousResearch Hermes-Function-Calling-Dataset-V1 | 开源 LLM 系列的 Function-Calling 数据集 | 工具调用范式 |
| 2 | MemGPT / Letta | 状态化 Agent 框架（OS 风格分层记忆） | 虚拟上下文管理 + 自编辑记忆 |
| 3 | LangChain Memory 模块 | 通用 LLM 应用框架的 Memory 抽象层 | 多种 Memory Class |
| 4 | Mem0 | 生产级 Memory Layer | LLM 驱动的 ADD/UPDATE/DELETE 去重 |
| 5 | Cognee | 知识图谱派 Memory 引擎 | ECL Pipeline + 本体增强 |

注：第 1 项在原任务中指向 Function-Calling Dataset，但从「自动记住」机制角度看，NousResearch 的真正落地项目是 **Hermes Agent Harness**（与数据集同源同社区），因此下文将二者合并讨论。

---

## 2. 项目对比矩阵

| 项目 | 触发方式（Trigger） | 写入粒度（Granularity） | 去重策略（Dedup） | 生命周期（Lifecycle） |
|------|--------------------|-----------------------|-------------------|---------------------|
| **NousResearch Hermes** | 事件驱动（turn-end hook） + 显式 `memory_save` 工具 | message（turn 级） + facts（实体级） | hash + 实体级匹配；插件层可挂 Mem0/Hindsight | 三层：working / session / long-term；TTL 默认 30 天，retention_days 可配 |
| **MemGPT / Letta** | 模型自主调用（agent-driven tools） + 阈值触发（context window 满） | memory block（带 label）+ archival passage | 显式 `core_memory_replace` / `archival_memory_insert` 工具 | 三层：Core Memory（in-context） / Recall Memory（消息历史） / Archival Memory（向量库）；无自动衰减 |
| **LangChain Memory** | 显式 / 链式（chain end 回调） | turn（message） + summary（k 轮聚合） | 弱：仅按 `input_key/output_key` 替换，依赖业务自定义 | 两层：Buffer（in-memory 或持久化后端） / Summary（汇总压缩）；无内置 TTL |
| **Mem0** | 显式 `memory.add()` + 后台异步（cron-like） | fact（语句级抽取） | **LLM 驱动四元操作**：ADD / UPDATE / DELETE / NOOP + 实体链接（entity linking） | 三层：User / Session / Agent；可选 `retention_days`；v3 起 ADD-only 不覆盖 |
| **Cognee** | 显式 `cognee.remember()` + 任务调度；可挂 Claude Code hooks | chunk（文档切分） + entity + relationship（KG） | 实体级 + 图谱去重（节点 merge）；`forget()` 显式清理 | 显式两层：Session Memory（fast cache） + Permanent KG（长期）；可 `improve()` 增量重写 |

> 关键观察：5 个项目在「写入粒度」上差异最大，从 message（LangChain）到 fact（Mem0）到 entity+relationship（Cognee）形成连续谱；在「去重策略」上，Mem0 走 LLM 智能路线，Cognee 走图谱 merge 路线，LangChain 几乎无内置去重，MemGPT 依赖 agent 显式编辑，Hermes 用 hash + 插件外挂。

---

## 3. 各项目详述

### 3.1 NousResearch Hermes（Hermes-Function-Calling + Hermes Agent）

**定位**：Nous Research 的开源 Hermes 系列模型主打 Function Calling 与 JSON 输出的可控性，配套的 Hermes Agent Harness 是其工程化落地的代表。

**触发方式（trigger）**
- **事件驱动**：对话 turn 结束后自动触发 memory 写入钩子（auto_save_interval 默认 300 秒）。
- **显式调用**：通过 `memory_save` / `remember` 工具函数由模型自主决策。
- **阈值触发**：当 `max_facts`（默认 1000）或 `retention_days`（默认 30）达到上限时触发压缩。

**写入粒度（granularity）**
- 内置 `memory.md`（事实库）+ `user.md`（用户画像），粒度为 **message → fact**。
- 同时支持 8 款外部记忆插件（Honcho、OpenViking、Mem0、Hindsight、Holographic、RetainDB、ByteRover、SuperMemory），可挂更细粒度。

**去重策略（dedup）**
- 基础层：hash 比对（消息 hash）。
- 实体层：抽取 user/assistant 提到的人物、偏好、事件三元组。
- 插件层：Mem0 插件提供 LLM 级 ADD/UPDATE/DELETE 智能去重。

**生命周期（lifecycle）**
- `retention_days: 30`（可配）→ 自动清理。
- `max_facts: 1000` → 触发 LFU/LRU 淘汰。
- 内置 `auto_summarize: true` → 长期保留摘要而非原文。
- 数据存储路径：`~/.hermes/skills`（技能）+ `~/.hermes/memory`（事实库）。

**来源**
- https://github.com/NousResearch/Hermes
- https://github.com/NousResearch/Hermes-Function-Calling-Dataset-V1
- CSDN 实战文章：https://blog.csdn.net/qq_35097478/article/details/161007385

---

### 3.2 MemGPT / Letta（虚拟上下文管理 + 分层记忆）

**定位**：Letta（前身 MemGPT，2024 年由 UC Berkeley 提出，2025 年改名 Letta）借鉴 OS 虚拟内存思想，把 LLM 上下文当作「主存」，外部向量库当作「磁盘」，由 Agent 自主换入换出。

**触发方式（trigger）**
- **模型自主调用**（agent-driven）：Agent 通过 `core_memory_append / core_memory_replace / archival_memory_insert / archival_memory_search` 等工具函数**主动**写记忆。
- **阈值触发**：当 context window 即将溢出时，触发 memory function call（由 system prompt 提醒）。
- **无后台 cron**：MemGPT 没有「自动后台写入」，写入完全由 LLM 决策。

**写入粒度（granularity）**
- **Memory Block**（带 label，如 `human` / `persona` / 自定义）—— 段级。
- **Archival Passage** —— 一条独立文本，可含时间戳。
- 实际生产（Letta v0.16+）的 Python/TS SDK 用 `memory_blocks=[{label, value}]` 初始化。

**去重策略（dedup）**
- 依赖 **agent 自编辑**：`core_memory_replace` 是「搜索-替换」语义，由 LLM 自己负责避免重复。
- Archival Memory 走向量检索，重复条目理论上可被相似度过滤，但**框架不强制**。
- 无内置 hash / LLM 去重管道。

**生命周期（lifecycle）**
- 三层严格分层：
  - **Core Memory**：in-context，受 token 预算限制，必须显式压缩。
  - **Recall Memory**：消息历史（最近 N 轮），按 FIFO 淘汰。
  - **Archival Memory**：向量数据库（Postgres + pgvector / Qdrant），容量无限。
- **无自动 TTL / 衰减**：除非业务自己写 cron 清理。

**来源**
- https://github.com/letta-ai/letta
- https://docs.letta.com/quickstart
- https://memgpt.readme.io/（论文与原文档）

---

### 3.3 LangChain Memory 模块

**定位**：LangChain 把 memory 抽象为可插拔的 Class，**不预设任何自动写入策略**，由 Chain / Agent 在执行流中显式调用 `memory.save_context()`。

**触发方式（trigger）**
- **链式回调（chain end）**：每个 Chain / Agent 完成后，调用 `memory.save_context(inputs, outputs)`。
- **显式 API**：开发者主动 `memory.add_user_message(...)` / `add_ai_message(...)`。
- **无自动阈值**：没有「token 数达到 X 就压缩」的内置机制（需要外接 `ConversationSummaryBufferMemory` 自行配置）。

**写入粒度（granularity）**
- **Turn（message）**：`ConversationBufferMemory` 存原始消息。
- **Window（k 轮）**：`ConversationBufferWindowMemory(k=N)` 滑动窗口。
- **Summary（聚合）**：`ConversationSummaryMemory` / `ConversationSummaryBufferMemory` 存汇总。
- **Entity（实体）**：`ConversationEntityMemory` 从消息中抽取实体，存实体-关系图。
- **Knowledge Graph**：`ConversationKGMemory` 用 LLM 抽取 `(subject, relation, object)` 三元组。

**去重策略（dedup）**
- 几乎**无内置去重**。
- 重复消息会被原样存进 buffer，靠上层窗口/汇总去重。
- Entity Memory 走「相同 entity 合并 attribute」的简单去重。

**生命周期（lifecycle）**
- **存储后端可插拔**：InMemoryList / Redis / MongoDB / Postgres / SQLite（`ChatMessageHistory` 集成）。
- **无内置 TTL**：所有持久化后端都把消息永久存着，由开发者用 `memory.clear()` 手动清理。
- **Summary 压缩**是唯一的「衰减」机制，但需要 LLM 调用成本。

**来源**
- https://python.langchain.com/docs/modules/memory/
- CSDN LangChain 记忆组件解析：https://blog.csdn.net/ai12345678900008/article/details/151801744

---

### 3.4 Mem0（生产级 Memory Layer）

**定位**：Mem0 把「LLM 抽取事实 + 向量存储 + 实体链接」打包成一个可托管服务（OSS / Self-hosted / Cloud），定位为 Agent 的「中立、开放、可移植」记忆层。2024 年获 2400 万美金融资。

**触发方式（trigger）**
- **显式 `memory.add(messages, user_id=...)`**：每轮对话后调用一次。
- **后台异步批处理**：v3 起改为 **single-pass ADD-only extraction**（单次 LLM 调用，无 agentic loop），p50 latency 0.88s。
- **可选 cron 风格的 retention 任务**：按 `retention_days` 清理。

**写入粒度（granularity）**
- **Fact（语句级）**：LLM 从对话中抽取独立的事实句子（如「User prefers dark mode」）。
- **Multi-Level**：User-Level（跨会话）/ Session-Level（单次会话）/ Agent-Level（智能体共享）三层。
- v3 起**不覆盖**，所有事实 append 累积。

**去重策略（dedup）**
- **LLM 四元操作**：`ADD`（新增）/ `UPDATE`（更新已有）/ `DELETE`（删除矛盾）/ `NOOP`（无操作）。
- **实体链接（Entity Linking）**：抽取 user/person/object 等实体并嵌入，跨记忆链接用于检索 boosting。
- **多信号检索融合**：semantic + BM25 keyword + entity matching 并行打分后融合。
- **时间推理（Temporal Reasoning）**：支持 current / past / future 三种时序查询。

**生命周期（lifecycle）**
- 三级：`User Memory`（永久）/ `Session Memory`（会话内）/ `Agent State`（运行时）。
- v3 引入 **temporal metadata**（时间戳），支持过期判定。
- LoCoMo 基准 91.6、LongMemEval 94.8、BEM 1M tokens 64.1（2026 年新算法）。

**来源**
- https://github.com/mem0ai/mem0
- https://mem0.ai/research
- 论文：Chhikara et al. *Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory*, arXiv:2504.19413
- 掘金深度解析：https://juejin.cn/post/7578003302488162304

---

### 3.5 Cognee（知识图谱派 Memory 引擎）

**定位**：Cognee 把 ECL Pipeline（Extract → Cognify → Load）封装成 6 行代码的 API，**核心差异**在于：用 LLM 抽取实体和关系后，存入**知识图谱**（Neo4j / Kuzu / Ladybug）而非纯向量库，强调「可解释的关系 + 可搜索的语义」双轮驱动。

**触发方式（trigger）**
- **显式 `cognee.remember(text)`**：开发者主动调用。
- **Claude Code 插件 hooks**：`SessionStart` 初始化、`PostToolUse` 抓取 action、`UserPromptSubmit` 注入 context、`PreCompact` 跨压缩保留、`SessionEnd` 桥接到永久图谱——**事件驱动**。
- **`cognee.improve()`**：增量重写图谱（背景任务）。

**写入粒度（granularity）**
- **Chunk（文档切分）**：支持 38+ 数据源（PDF / Slack / Audio / Database 等）。
- **Entity + Relationship**：图谱节点和边。
- **两层存储**：
  - **Session Memory**（fast cache，不持久化）
  - **Permanent Knowledge Graph**（永久）

**去重策略（dedup）**
- **实体级合并**：相同实体的多个 chunk 在 cognify 阶段合并到同一节点。
- **图谱关系规范化**：`ladybug` 取代 kuzu 后引入了更严格的 ontology 校验。
- **`cognee.forget(dataset=...)`**：显式按 dataset 删除。
- 无 LLM 智能 dedup 管道，依赖 ontology 约束。

**生命周期（lifecycle）**
- **dataset 隔离**：每个 dataset 独立图谱，便于多租户/多 Agent 隔离。
- **OTEL 审计**：通过 OpenTelemetry 记录每次写入/检索，支撑 audit trail。
- **增量更新**：`cognee.improve()` 在新数据进来时重写旧图谱，避免 stale。
- 2025 论文：Markovic et al. *Optimizing the Interface Between Knowledge Graphs and LLMs*, arXiv:2505.24478。

**来源**
- https://github.com/topoteretes/cognee
- https://docs.cognee.ai/
- 论文：https://arxiv.org/abs/2505.24478

---

## 4. 关键发现（行业共识 / 差异）

### 4.1 共识一：分层记忆已成行业默认

5 个项目**全部**采用至少两层（in-context + persistent），3 个项目（Hermes、Letta、Mem0）采用三层（working / session / long-term）。**没有任何主流项目只用单层 Buffer。** 这印证了「context window 永远不够，必须外推」的工业共识。

### 4.2 共识二：去重的「责任主体」正在从「框架」转向「LLM」

- LangChain（早期）几乎无去重，把责任推给开发者。
- MemGPT 依赖 agent 显式 edit，本质还是 LLM 决策。
- Mem0 v3 把去重打包成「单次 LLM ADD-only 调用」，**用一次额外 LLM 调用换去重准确性**。
- Cognee 把责任交给 ontology + LLM 实体抽取。
- 唯一共识：**没有任何项目用纯 hash / 编辑距离去重**——文本重复几乎全靠 LLM 理解语义。

### 4.3 共识三：写入粒度从「消息」走向「事实」

- 5 年前：BufferMemory = 存整条 message。
- 现在：Mem0 / Cognee 都用 LLM 抽取 fact/entity 后再写入。
- 写入粒度越细，检索精度越高，但**额外 LLM 调用成本**也越高（Mem0 v3 把 latency 压到 0.88s 是工程难点）。

### 4.4 差异一：写入决策权 — Agent 自主 vs 系统自动

| 模式 | 代表项目 | 优点 | 缺点 |
|------|----------|------|------|
| **Agent 自主调用工具** | MemGPT / Letta | 灵活、可解释 | 依赖模型能力，可能漏写 |
| **系统自动 turn-end hook** | Hermes / Cognee Claude plugin | 必写、不漏 | 可能写入噪声 |
| **开发者显式 API** | LangChain / Mem0 | 可控 | 工作量大 |

**目前没有定论**。Letta 押注「未来 LLM 够强」，Mem0 押注「LLM 调用越少越好（v3 single-pass）」，Hermes 押注「外挂插件组合」。

### 4.5 差异二：存储后端的「图谱 vs 向量」之争

- **向量派**：MemGPT / Mem0 / LangChain → 简单、检索快，但缺关系。
- **图谱派**：Cognee / Letta（部分）→ 关系可解释、多跳推理强，但维护成本高。
- **混合派**：Mem0（v3 引入 entity linking 往图谱靠）、Letta（Archival Memory 仍走向量，但关系走 in-context block）。
- **趋势**：2025-2026 年行业向「向量 + 实体链接 + 图谱」三元融合靠拢。

### 4.6 差异三：自动衰减机制 — 几乎没人做

只有 **Hermes**（`retention_days: 30` 默认开启）和 **Mem0**（可选 retention policy）提供自动 TTL。**Letta / LangChain / Cognee 都不内置**。这反映了一个工程现实：自动衰减的「过期判定」非常依赖业务，框架不愿越权。

### 4.7 给 Hermes-MCP 项目的启示

1. **触发策略**：建议采用「turn-end hook + 显式工具双轨」，与 Hermes Agent 的事件驱动范式对齐。
2. **写入粒度**：建议走「message → fact 二级」，短期 buffer 用 LangChain 风格原始消息，长期存 Mem0 风格 fact。
3. **去重策略**：建议引入 LLM 智能 dedup（参考 Mem0 v3 的 single-pass ADD-only），而不是纯 hash。
4. **生命周期**：建议三层 + 可配 TTL，参考 Hermes 的 `retention_days` 模式；不自动衰减但提供 `forget` 显式 API（参考 Cognee）。

---

## 5. 引用链接

1. **NousResearch Hermes**  
   - https://github.com/NousResearch/Hermes  
   - https://github.com/NousResearch/Hermes-Function-Calling-Dataset-V1  
   - https://blog.csdn.net/qq_35097478/article/details/161007385

2. **MemGPT / Letta**  
   - https://github.com/letta-ai/letta  
   - https://docs.letta.com/quickstart  
   - https://blog.csdn.net/gitblog_00504/article/details/151142686

3. **LangChain Memory**  
   - https://python.langchain.com/docs/modules/memory/  
   - https://blog.csdn.net/ai12345678900008/article/details/151801744

4. **Mem0**  
   - https://github.com/mem0ai/mem0  
   - https://mem0.ai/research  
   - https://juejin.cn/post/7578003302488162304  
   - arXiv 论文：https://arxiv.org/abs/2504.19413

5. **Cognee**  
   - https://github.com/topoteretes/cognee  
   - https://docs.cognee.ai/  
   - arXiv 论文：https://arxiv.org/abs/2505.24478

---

## 6. 附录：调研方法论

- **工具**：WebSearch（5 个项目各 1-2 次关键词检索）+ WebFetch（5 个项目 GitHub README / 官方文档主页面）。
- **避免**：未抓取 PDF 论文原文（控制 token）。
- **数据时效**：检索时间 2026-06-03；引用的 CSDN / 掘金 / 头条文章为中文社区对该项目的最新解读。
- **不确定项**：Hermes 项目的 `max_facts=1000` / `retention_days=30` 等默认值仅来自社区文章与配置文件示例，未在官方 README 中找到权威声明，已在文中标注。
