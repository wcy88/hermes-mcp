# 会话时自动读取记忆（Context Injection / Memory Recall）调研报告

> 调研范围：5 个公开项目 × 4 个核心维度 + 注入时机区分
> 调研时间：2026-06-03
> 调研目的：横向对比不同 LLM 记忆系统如何把"历史信息"送回 prompt，明确预加载派、懒加载派、混合派的差异，为 hermes-mcp v2.x 的 startup_recall / auto_retain 设计提供参考。

---

## 1. 调研概述

### 1.1 问题定义
"会话时自动读取记忆"（Context Injection / Memory Recall）指：当一个新会话开始、或当前会话的某一次 LLM 调用发生时，系统如何把**跨会话 / 长期 / 历史** 的相关记忆，**自动**送入 LLM 的上下文窗口。

它包含三个子问题：
1. **送什么**（检索算法 / 摘要策略 / 实体关系抽取）
2. **送多少**（上下文窗口管理：截断 / 压缩 / 分层）
3. **何时送**（预加载 / 懒加载 / 混合）

### 1.2 调研对象

| # | 项目 | 仓库 / 论文 | 核心定位 |
|---|---|---|---|
| 1 | **NousResearch Hermes** | nousresearch/hermes-agent | 自进化 Agent 框架，内置三层记忆（v0.7+） |
| 2 | **MemGPT / Letta** | letta-ai/letta（arxiv 2310.08560） | 受 OS 虚拟内存启发的分层记忆系统 |
| 3 | **LangChain Memory** | langchain-ai/langchain | 工业级 LLM 应用框架，多种 Memory 类 |
| 4 | **Mem0** | mem0ai/mem0（arxiv 2504.19413） | 生产级长期记忆层，单次检索多信号融合 |
| 5 | **Cognee** | topoteretes/cognee | ECL Pipeline + 三层混合存储 + 知识图谱 |

### 1.3 调研维度
- **D1. 上下文窗口管理**：如何避免溢出（截断 / 压缩 / 分层 / 字符硬上限）
- **D2. 检索算法**：向量 / 关键词 / 混合 / 知识图谱
- **D3. 长期记忆压缩**：如何把历史压进 prompt（摘要 / 实体 / 关系图）
- **D4. 注入时机**：**预加载（preload）** vs **懒加载（lazy / on-demand）** vs **混合**

---

## 2. 项目对比矩阵

> **关键区分列**：D4 注入时机——这是本调研的核心区分点。
> - **预加载派**：会话开始时一次性注入，之后只读快照。
> - **懒加载派**：不在 system prompt 注入，由 Agent 通过工具调用按需查询。
> - **混合派**：核心静态信息预加载 + 大量历史懒加载检索。

| 项目 | D1 上下文窗口管理 | D2 检索算法 | D3 长期记忆压缩 | D4 注入时机 | 派别 |
|---|---|---|---|---|---|
| **NousResearch Hermes** | L1 字符硬上限（MEMORY.md ≤2200 / USER.md ≤1375）+ L3 异步摘要 | L2 八大 Provider（向量 / 知识图谱 / HRR / FTS5 等可插拔） | L3 SQLite FTS5 + Gemini Flash 摘要，存储结构化压缩摘要而非原文 | **L1 预加载**（会话开始冻结快照到 system prompt）+ **L2/L3 懒加载**（工具调用检索） | **混合派** |
| **MemGPT / Letta** | 操作系统式分层：Main Context（in-context）+ Recursive Summary + FIFO Queue 警告/驱逐 | 向量检索（archival）+ 全文检索（recall）+ 函数工具检索 | Recursive Summary（驱逐时对被驱逐消息递归生成摘要） | **懒加载**（core memory 在上下文内，archival/recall 通过工具调用按需 query） | **混合派**（偏懒加载） |
| **LangChain Memory** | 多种：buffer（截断）/ buffer_window（最近 N）/ summary（LLM 摘要）/ token_buffer（按 token 限） | 取决于具体类：VectorStoreRetrieverMemory 用向量；KG 用知识图谱 | ConversationSummaryMemory、ConversationSummaryBufferMemory（LLM 摘要） | **预加载**（Memory 变量在每次 chain.invoke 注入 prompt 模板） | **预加载派** |
| **Mem0** | 独立 Memory 层，由调用方控制注入量；新算法 7K tokens 平均召回 | 混合检索：语义向量 + BM25 关键词 + 实体匹配 + 时间推理 + 融合 | LLM 提取 ADD-only 事实，实体链接到多记忆 | **懒加载**（每轮 chat 前 search() 一次，调用方手动拼入 system prompt） | **懒加载派** |
| **Cognee** | 知识图谱 + 向量 + 关系型三层存储；自适应学习，可纠正/扩展 | 混合图检索（graph_completion）+ 向量检索 + 关系查询；ECL Pipeline | ECL：Cognify 阶段将原始数据编码为节点+边+embedding | **混合**（cognee.recall() 按需检索 + Claude Code 插件的 SessionStart/UserPromptSubmit 钩子自动注入） | **混合派** |

### 2.1 注入时机分布（关键对比）

| 派别 | 代表项目 | 核心特征 | 优点 | 缺点 |
|---|---|---|---|---|
| **预加载派** | LangChain Memory | Memory 变量在每次 chain.invoke 时自动拼进 prompt | 实现最简单，对开发者心智友好 | 受 prompt 长度限制，记忆量小 |
| **懒加载派** | Mem0 | 每次 chat 前 search() 一次，调用方决定拼入位置 | 检索可任意大，灵活度高 | 需要调用方主动管理注入逻辑 |
| **混合派** | MemGPT/Letta、Hermes、Cognee | 关键静态信息预加载（system prompt）+ 海量历史懒加载 | 既能零成本访问关键事实，又能覆盖无限历史 | 架构最复杂，需分层设计 |

---

## 3. 各项目详细调研

### 3.1 NousResearch Hermes（Hermes Agent）

#### 3.1.1 上下文窗口管理
Hermes Agent 采用**三层架构 + 字符硬上限**：

```
Layer 1: Built-in Memory（预加载，始终激活）
  - MEMORY.md（≤2200 字符）Agent 个人笔记
  - USER.md（≤1375 字符）用户画像
  → 会话开始时直接注入 system prompt

Layer 2: External Memory Providers（懒加载，可插拔）
  - 8 种后端（向量、知识图谱、HRR、ByteRover、Holographic 等）
  - 同时只激活 1 个（避免工具膨胀 + 记忆不一致）

Layer 3: Session Search（懒加载，异步）
  - SQLite + FTS5 全文索引
  - Gemini Flash 摘要
  → 无限容量历史回溯
```

**关键工程取舍：冻结快照（Frozen Snapshot）**
- 会话开始时把 L1 的 MEMORY.md/USER.md 渲染成快照注入 system prompt。
- 整个会话期间，**system prompt 永远不变**——无论 Agent 写入多少新记忆。
- 写入操作正常持久化，但**不修改当前会话**的 prompt；下次会话启动时刷新快照。
- **目的**：保护 LLM API 的 Prefix Cache（系统提示前缀缓存）——一次会话中可能调用 100 次 LLM，命中缓存时 token 成本仅 10%。
- 写入前 hook（on_pre_compress）：在上下文压缩前就提取关键洞察（ByteRover Provider），避免压缩后精华丢失。

#### 3.1.2 检索算法
- **L2 外部 Provider 可插拔**，根据场景选型：
  - 向量检索类（标准 Embedding）
  - 知识图谱类
  - Holographic：FTS5 全文 + Jaccard 重排 + HRR（复值向量代数）三路检索
  - ByteRover：压缩前钩子提取
- **L3 Session Search**：SQLite FTS5 + LLM 摘要

#### 3.1.3 长期记忆压缩
- L3 层"摘要"非常关键：存储经 LLM 压缩的"结构化摘要"而非原文。
- 信息密度优先，不存细节原文。
- 字符硬上限的"记忆卫生"机制：写满时强制 Agent 整理 / 清理 / 删除过时信息。

#### 3.1.4 注入时机 → **混合派**
- **预加载部分**：L1 MEMORY.md + USER.md 在会话开始冻结注入 system prompt。
- **懒加载部分**：L2 外部 Provider 通过工具调用检索；L3 Session Search 异步按需检索。
- 这是"零成本关键事实 + 高精度深度记忆 + 无限历史回溯"的三层模型。

---

### 3.2 MemGPT / Letta（受 OS 启发的虚拟上下文）

#### 3.2.1 上下文窗口管理
MemGPT 把 LLM 上下文窗口类比为操作系统的"主内存/物理内存/RAM"，把外部存储类比为"磁盘"：

- **Main Context（主上下文）** = LLM 的 prompt tokens，由三部分组成：
  1. **System Instructions**（只读静态指令）
  2. **Working Context**（可读写的非结构化文本块，存关键事实/偏好）
  3. **FIFO Queue**（消息滚动历史 + 递归摘要）
- **External Context（外部上下文）**：
  1. **Recall Storage**：消息数据库，存所有历史消息
  2. **Archival Storage**：向量数据库，存任意长度文本对象

**队列管理器（Queue Manager）防溢出机制**：
- 警告标记（70% 上下文窗口）：插入"内存压力"系统消息，提示 LLM 用函数把重要信息存到 working context 或 archival。
- 刷新标记（100% 上下文窗口）：驱逐 50% 消息 + 生成新的递归摘要。
- 所有被驱逐消息无限期存在 Recall Storage，可通过函数调用读取。

#### 3.2.2 检索算法
- **Recall Storage**：通常是 PostgreSQL，存原始消息。
- **Archival Storage**：向量数据库（pgvector 等），按 query 检索相关文档。
- **核心创新：自编辑记忆（Self-editing Memory）**——LLM 通过函数调用自主决定读写时机。

#### 3.2.3 长期记忆压缩
- **Recursive Summary**（递归摘要）：当 FIFO Queue 驱逐消息时，对被驱逐的消息生成摘要，写入 System Instructions 后的"递归摘要"位置。
- 这种压缩是**有损的**，但核心信息（实体、偏好、关系）被保留。
- 函数链式调用（function chaining）：通过 `request.heartbeat=true` 标志，LLM 可以在一次推理中连续多次调用检索函数，再返回用户。

#### 3.2.4 注入时机 → **混合派（偏懒加载）**
- **预加载部分**：Core Memory（System Instructions + Working Context）始终在 prompt 头部。
- **懒加载部分**：Recall Storage（按 query 检索）+ Archival Storage（按 query 检索）都通过 LLM 的工具调用（`archival_memory_search`、`conversation_search`）按需触发。
- **与 Hermes 的区别**：MemGPT 的 LLM 必须**自主判断**何时调用工具，没有"system prompt 注入"式的预加载；Hermes 则是核心 L1 固定预加载。

---

### 3.3 LangChain Memory

#### 3.3.1 上下文窗口管理
LangChain 提供多种 Memory 实现，覆盖不同的窗口管理策略：

| Memory 类 | 上下文窗口管理策略 |
|---|---|
| `ConversationBufferMemory` | 完整保存所有对话历史（无截断） |
| `ConversationBufferWindowMemory` | 仅保留最近 N 条对话（滑动窗口） |
| `ConversationTokenBufferMemory` | 按 token 数限制（如最近 2000 token） |
| `ConversationSummaryMemory` | LLM 摘要旧历史（节省 token） |
| `ConversationSummaryBufferMemory` | 混合：最近 N 条原文 + 更早的 LLM 摘要 |
| `VectorStoreRetrieverMemory` | 存到向量库，每次按相似度检索注入 |
| `ConversationKGMemory` | 提取对话中的实体-关系三元组建知识图谱 |

#### 3.3.2 检索算法
- **VectorStoreRetrieverMemory**：基于相似度（cosine / dot product）检索 top-k 相关历史。
- **ConversationKGMemory**：基于知识图谱的实体-关系网络。
- 与外部向量库（FAISS / Chroma / Pinecone / Weaviate）解耦，可插拔。

#### 3.3.3 长期记忆压缩
- `ConversationSummaryMemory` 和 `ConversationSummaryBufferMemory` 通过 LLM 对历史生成摘要。
- 摘要会随对话增长持续更新（每次新 turn 触发一次摘要刷新）。
- 可与外部持久化（Redis、SQLite、PostgreSQL）结合实现跨会话长期记忆。

#### 3.3.4 注入时机 → **预加载派（典型代表）**
- **核心机制**：Memory 在每次 `chain.invoke()` 时**自动**通过 prompt 模板注入。
- 使用方式：在 PromptTemplate 里加 `{history}` 变量，LangChain 自动把 memory.load_memory_variables() 的输出填入。
- 这种"自动预加载"是 LangChain 的设计哲学——**对开发者透明**，但记忆量受 prompt 长度硬约束。
- `VectorStoreRetrieverMemory` 提供了一种"半懒加载"：相关历史通过相似度检索后注入，但仍是预加载模式（每次 chain 调用都查一次再注入）。

---

### 3.4 Mem0

#### 3.4.1 上下文窗口管理
Mem0 是**独立 Memory 层**，不直接管理 prompt 注入，而是由调用方（agent 框架）决定如何把检索结果拼入 prompt。

**新算法（v3，2026-04 发布）的 token 效率**：
- LoCoMo: 7.0K tokens 平均召回（91.6 分）
- LongMemEval: 6.8K tokens（94.8 分）
- BEAM (1M): 6.7K tokens
- BEAM (10M): 6.9K tokens

这个 token 量正好适合塞进 system prompt。

#### 3.4.2 检索算法（多信号融合）
v3 新算法采用**多信号并行检索 + 融合**：

1. **语义检索**：Embedding 向量相似度
2. **BM25 关键词检索**：精确匹配专有名词、错误代码
3. **实体匹配（Entity Linking）**：抽取实体并跨记忆链接
4. **时间推理（Temporal Reasoning）**：时间感知排序，正确区分"现在/过去/将来"
5. **并行打分 + 融合**：multi-signal retrieval scored in parallel and fused

**新增能力**：
- **Single-pass ADD-only extraction**：单次 LLM 调用提取事实，只增不删（记忆累积，不覆盖）。
- **Agent-generated facts first-class**：Agent 确认的动作信息平等存储。
- **Entity linking**：实体跨记忆链接，提升检索召回。

#### 3.4.3 长期记忆压缩
- 通过 LLM 从对话中提取**结构化事实**（不是原文摘要，而是 fact 列表）。
- 提取后写入存储；事实粒度更细，检索更准。
- 支持 Graph Memory（可选），把事实建为图（实体-关系）。

#### 3.4.4 注入时机 → **懒加载派**
- 典型用法（README 官方示例）：

```python
def chat_with_memories(message: str, user_id: str = "default_user") -> str:
    # 每次 chat 前主动 search 一次
    relevant_memories = memory.search(query=message, filters={"user_id": user_id}, top_k=3)
    memories_str = "\n".join(f"- {entry['memory']}" for entry in relevant_memories["results"])
    
    # 调用方手动拼入 system prompt
    system_prompt = f"You are a helpful AI. Answer the question based on query and memories.\nUser Memories:\n{memories_str}"
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": message}]
    response = openai_client.chat.completions.create(model="gpt-5-mini", messages=messages)
    ...
```

- Mem0 **不自动**注入 prompt，调用方负责"搜什么 + 怎么拼"——这是懒加载派的典型代表。
- 优点：灵活、可控、检索量任意大。
- 缺点：调用方需手动管理 search 逻辑、注入位置、token 预算。

---

### 3.5 Cognee

#### 3.5.1 上下文窗口管理
Cognee 不是单一记忆层，而是 **AI Agent 记忆控制平面**。它通过 ECL Pipeline 把原始数据编码为知识图谱 + 向量 + 关系型三层。

**三层混合存储**：

| 层 | 用途 | 特点 |
|---|---|---|
| Relational（关系型） | 结构化元数据 | 支持复杂 SQL 查询 |
| Vector（向量） | 语义相似性 | Embedding 匹配 |
| Graph（图） | 实体关系 | 知识图谱推理 |

通过混合图+向量检索，Cognee 声称达到 92.5% 的响应准确率。

#### 3.5.2 检索算法
- **ECL Pipeline**（Extract, Cognify, Load）：
  - Extract：从 38+ 数据源提取（文档、PDF、Slack、音频、图片…）
  - Cognify：结构化为可查询的知识图谱（节点+关系+embedding）
  - Load：加载到混合存储层

- **检索类型**：
  - `graph_completion`：图遍历 + 实体关系推理
  - 向量相似度检索
  - 自适应路由（auto-routing）：根据 query 自动选最佳检索策略
  - Session-aware 检索：先查 session memory（快速缓存），fall through 到 graph

#### 3.5.3 长期记忆压缩
- Cognify 阶段把原始数据**编码**为节点+边，不是简单摘要。
- 支持概念更新、同义词扩展——Agent 可纠正记忆中的误解。
- 多步骤推理带解释——执行轨迹可回溯。

#### 3.5.4 注入时机 → **混合派**
- **API 层（懒加载）**：`cognee.recall(query)` 按需检索。
- **Claude Code 插件层（混合）**：通过 Claude Code 的生命周期钩子自动注入：
  - `SessionStart`：初始化记忆
  - `PostToolUse`：捕获动作
  - **`UserPromptSubmit`：注入相关上下文**（关键自动注入时机）
  - `PreCompact`：跨压缩保留记忆
  - `SessionEnd`：session 数据桥接到永久图
- 在 Hermes Agent 生态中，Cognee 作为 memory provider 提供 session-aware 知识图谱记忆 + 自动路由召回。
- **典型应用场景**：客户支持 Agent 跨会话追踪用户偏好和历史工单。

---

## 4. 关键发现

### 4.1 三大派别划分（与 v2.x 现状对比的关键）

#### 4.1.1 预加载派（Preload School）
**代表**：LangChain Memory（典型）、VectorStoreRetrieverMemory
**特征**：
- Memory 变量在每次 chain.invoke() 时自动拼进 prompt
- 零工具调用延迟、零运行时代价
- 受 prompt 长度硬约束（适合 8K-32K context）
- 实现最简单，对开发者透明

**与 hermes-mcp v2.1 现状对比**：
如果 v2.1 是"会话开始时把 memory 块整体注入 prompt"，那它走的是预加载派路线（与 LangChain BufferMemory 同型）。

#### 4.1.2 懒加载派（Lazy / On-Demand School）
**代表**：Mem0、原始 MemGPT
**特征**：
- 不在 system prompt 注入，由 Agent 通过工具调用按需 query
- 检索量任意大（Mem0 7K tokens，BEAM 10M tokens）
- 灵活、可控、token 预算可调
- 调用方需手动管理 search + 拼装逻辑

**典型 case**：Mem0 的 search() 必须由调用方主动调用，不自动注入。

#### 4.1.3 混合派（Hybrid School）——当前主流
**代表**：MemGPT/Letta（偏懒加载）、Hermes Agent（预+懒均衡）、Cognee（API 懒+插件混）
**特征**：
- **核心静态信息预加载**（system prompt 头部固定块）
- **大量历史懒加载**（工具调用 / 检索 / 图查询）
- 架构复杂，但兼顾"零成本高频访问"和"无限容量历史"
- 越来越多项目选择此路线

**Hermes 的三层模型是混合派的典型工程实现**：
- L1 = 预加载（MEMORY.md/USER.md 注入 system prompt）
- L2 = 懒加载（外部 Provider 工具调用）
- L3 = 懒加载 + 异步（Session Search）

### 4.2 关键发现（≥ 3 条）

#### 发现 1：单纯预加载派（LangChain）已不足以应对生产级 Agent 需求
- 当对话轮次 > 50 或跨会话时，纯预加载必然爆 prompt。
- 行业共识：纯 buffer memory 仅适合短会话；生产级必须配合摘要 / 检索 / 知识图谱。
- **对 hermes-mcp 的启示**：如果只走预加载路线，必须设计**主动 compact** 机制（参考 Hermes 的"字符硬上限 + 强制整理"）。

#### 发现 2：Mem0 的多信号融合 + ADD-only 累积是懒加载派的当前最优解
- 7K tokens 平均召回，BEAM 10M tokens 仍可达 48.6 分。
- 实体链接 + 时间推理把"简单相似度"升级为"语义+精确+时间"的多维检索。
- **对 hermes-mcp 的启示**：startup_recall 可以参考 Mem0 的"单次检索多信号融合"模式，把语义、关键词、实体、时间一次性召回，再按 v2.1 的规则挑 top-K 注入。

#### 发现 3：混合派已成行业标杆，MemGPT/Hermes/Cognee 三家殊途同归
- **MemGPT/Letta**：Core 在上下文（预加载）+ Recall/Archival 工具调用（懒加载）。
- **Hermes Agent**：L1 预加载（字符硬上限）+ L2 外部 Provider（懒加载，可插拔）+ L3 Session Search（懒加载异步）。
- **Cognee**：cognee.recall() 懒加载 + Claude Code 插件的 UserPromptSubmit 钩子自动注入（半自动混合）。
- **共同点**：都把"高频关键信息"放预加载（system prompt），把"长尾信息"放懒加载（按需检索）。
- **对 hermes-mcp 的启示**：v2.x 的 auto_retain_if_important + startup_recall 模式天然就是混合派——关键事实进 core memory（预加载），详细历史进 session search（懒加载）。这与 Hermes 官方设计方向一致。

#### 发现 4：上下文压缩（Compression）是混合派的隐藏难点
- 三个项目都强调：**压缩必须在信息丢失之前主动捕获**（Hermes 的 on_pre_compress 钩子、MemGPT 的递归摘要、Cognee 的 Cognify 编码）。
- 行业不信任"等压缩完再去提取"——压缩算法会丢信息。
- **对 hermes-mcp 的启示**：auto_retain_if_important 应在 LLM 上下文 compact 之前触发，而不是之后。

#### 发现 5：Prefix Cache 保护是 Hermes 提出的工程级优化
- 冻结快照（Frozen Snapshot）模式：system prompt 在会话期间不变，保护 LLM API 的 prefix cache（成本降至 10%）。
- 这是**纯工程判断**而非算法创新，但对生产级 Agent 至关重要。
- **对 hermes-mcp 的启示**：v2.x 的 startup_recall 如果会修改 system prompt，会导致 prefix cache 失效；可考虑参考 Hermes 的"快照+延迟满足"模式。

### 4.3 派别项目清单（汇总）

| 派别 | 项目 | 注入特征 |
|---|---|---|
| 预加载派 | LangChain Memory | Memory 变量在 prompt 模板中，每次 invoke 自动注入 |
| 懒加载派 | Mem0、原始 MemGPT | 调用方主动 search() / 工具调用，system prompt 手动拼装 |
| 混合派 | MemGPT/Letta、Hermes Agent、Cognee | 核心预加载 + 长尾懒加载 |

---

## 5. 与 hermes-mcp v2.1 现状对比（建议）

| 维度 | v2.1 现状 | 调研发现 | 建议 |
|---|---|---|---|
| 注入时机 | startup_recall 启动时一次性预加载 | 混合派已成行业标杆 | 维持混合（预加载核心 + 懒加载长尾） |
| 检索算法 | 待确认（需看具体实现） | Mem0 多信号融合（语义+BM25+实体+时间）是当前最优 | 考虑引入 BM25 / 实体抽取 |
| 压缩机制 | auto_retain_if_important | Hermes / MemGPT / Cognee 都强调"压缩前主动捕获" | 在 LLM compact 前触发 retain |
| 上下文窗口 | 待确认 | 字符硬上限（Hermes）比 token 硬上限更稳定 | 建议用字符硬上限 |
| Prefix Cache | 未考虑 | Hermes 的冻结快照可降至 10% 成本 | 考虑会话期间不修改 system prompt |

---

## 6. 引用链接

### 6.1 项目主仓库 / 论文
- **Hermes Agent**（NousResearch）: <https://github.com/nousresearch/hermes-agent>（"the agent that grows with you"，三层记忆 v0.7+）
- **Letta（MemGPT 继任）**: <https://github.com/letta-ai/letta>
- **MemGPT 论文**: <https://arxiv.org/pdf/2310.08560>（Towards LLMs as Operating Systems）
- **LangChain**: <https://github.com/langchain-ai/langchain>
- **Mem0**: <https://github.com/mem0ai/mem0>（v3 算法，2026-04 发布）
- **Mem0 论文**: <https://arxiv.org/abs/2504.19413>（Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory）
- **Cognee**: <https://github.com/topoteretes/cognee>
- **Cognee 论文**: <https://arxiv.org/abs/2505.24478>（Optimizing the Interface Between Knowledge Graphs and LLMs for Complex Reasoning）

### 6.2 中文技术资料（Hermes Agent / MemGPT 拆解）
- Hermes Agent 记忆系统深度解读: <https://m.toutiao.com/group/7640043624352334376/>（三层架构、冻结快照、双轨记忆、八大 Provider）
- MemGPT 论文笔记: <https://blog.csdn.net/yjw123456/article/details/139348757>（主上下文 / 外部上下文 / 队列管理 / 函数链式调用）
- Letta（MemGPT）项目拆解: <https://juejin.cn/post/7583507286318399488>（Core Memory / Archival / Recall）
- LangChain 记忆系统设计解析: <https://blog.csdn.net/yonggeit/article/details/145440773>（BaseMemory / BaseChatMessageMemory）
- Cognee 知识引擎: <https://m.toutiao.com/group/7636568640380240399/>（ECL Pipeline / 三层混合 / 92.5% 准确率）

### 6.3 混合检索 / 多信号融合
- BM25 + Vectors 真实 RAG: <https://m.toutiao.com/group/7634539091412943411/>
- AI-Ready 企业知识库混合检索: <https://m.toutiao.com/group/7632206399174361640/>（BM25 + 向量 + RRF 融合）
- Mem0 论文 / 基准测试: <https://mem0.ai/research>

---

## 7. 结论

5 个项目的"会话时自动读取记忆"机制可清晰归为**三大派别**：

1. **预加载派**（LangChain Memory）：实现最简单，但记忆量受 prompt 长度硬约束。
2. **懒加载派**（Mem0）：灵活、可控，但需调用方主动管理。
3. **混合派**（MemGPT/Letta、Hermes Agent、Cognee）：核心预加载 + 长尾懒加载，已成为生产级 Agent 的**行业共识**。

**对 hermes-mcp v2.x 的关键建议**：
- 继续走混合派路线（startup_recall + auto_retain_if_important 已符合此方向）。
- 引入**多信号检索**（参考 Mem0 v3：语义+BM25+实体+时间）。
- 引入**压缩前捕获**（参考 Hermes on_pre_compress）。
- 考虑**冻结快照**模式保护 prefix cache。
- 引入**字符硬上限**（参考 Hermes 2200/1375 chars 限制）。

---

> 报告字数：约 5500 字 / ~250 行
> 调研时间：2026-06-03
> 调研人：hermes-mcp research sub-agent
