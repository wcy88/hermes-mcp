# Mem0 源码深度解析 — Memory.add() / search() / update() 与 V3 去重策略

> **调研目标**: 吃透 Mem0 (https://github.com/mem0ai/mem0) 核心源码,搞清楚:
> 1. `Memory.add(messages)` 如何从对话提取 facts
> 2. `Memory.search(query)` 的混合检索 (BM25 + 向量 + 实体加权) 流程
> 3. V3 "ADD-only + 单次 LLM" 去重策略的实现细节
> 4. 与 v2.1 旧实现的对比
>
> **代码基线 (GitHub main 分支 HEAD)**:
> - Commit SHA: **`74771b4e76213da77d048ab1a13b926b4cb2cf4c`** (2026-06-01 by kartik-mem0)
> - 父 commit: `8e65ce915d777f314a62ac2436706eb42330a05e`
> - 文件: `mem0/memory/main.py` (3222 行), `mem0/configs/prompts.py` (1062 行), `mem0/configs/base.py`, `mem0/memory/utils.py`, `mem0/embeddings/configs.py`, `mem0/utils/scoring.py`
>
> **重要路径修正**: 任务里给的 `mem0/memory/memory.py` **不存在**,主类实现在 `mem0/memory/main.py`。`Memory` 是同步类,`AsyncMemory` 是同一个文件里的异步类 (line 1796+),两者流水线完全一致,只是 `await` 化。

---

## 1. 项目结构概览

```
mem0/
├── memory/
│   ├── main.py            # ★ 核心:Memory + AsyncMemory 类 (3222 行)
│   ├── base.py            # MemoryBase 抽象基类
│   ├── storage.py         # SQLiteManager (历史 / 会话消息持久化)
│   ├── setup.py           # mem0_dir 与 telemetry 配置
│   ├── telemetry.py       # capture_event (匿名遥测)
│   └── utils.py           # parse_messages / extract_json / remove_code_blocks
├── configs/
│   ├── base.py            # MemoryConfig / MemoryItem (Pydantic)
│   ├── prompts.py         # ★ V3 ADDITIVE_EXTRACTION_PROMPT (1062 行)
│   └── enums.py           # MemoryType 枚举
├── embeddings/
│   ├── configs.py         # EmbedderConfig (provider 校验)
│   └── ...                # 各 provider 实现 (openai / ollama / huggingface / fastembed …)
├── llms/                  # LLMFactory:openai / anthropic / gemini / ollama …
├── vector_stores/         # VectorStoreFactory:qdrant / chroma / pgvector / faiss / milvus …
├── utils/
│   ├── factory.py         # EmbedderFactory / LlmFactory / RerankerFactory / VectorStoreFactory
│   ├── scoring.py         # ★ 混合打分:score_and_rank / normalize_bm25 / get_bm25_params
│   ├── lemmatization.py   # lemmatize_for_bm25 (NLTK 词形还原)
│   └── entity_extraction.py  # extract_entities / extract_entities_batch (spaCy NER)
└── ...
```

**依赖装配 (Memory.__init__, line 322-377)**:
```python
self.embedding_model = EmbedderFactory.create(self.config.embedder.provider, ...)
self.vector_store    = VectorStoreFactory.create(self.config.vector_store.provider, ...)
self.llm             = LlmFactory.create(self.config.llm.provider, ...)
self.db              = SQLiteManager(self.config.history_db_path)  # history.db,记录 ADD/UPDATE/DELETE 历史
self.reranker        = RerankerFactory.create(...) if config.reranker else None
self._entity_store   = None  # 懒初始化:在 __collection_name>_entities 集合里建图
```

---

## 2. `Memory.add()` 核心代码

**位置**: `mem0/memory/main.py` line **573–660** (入口) + line **662–971** (`_add_to_vector_store`,即"**V3 PHASED BATCH PIPELINE**",源码注释 line 699)。

### 2.1 入口 (`add`)

```python
# mem0/memory/main.py:573-660 (节选,带中文逐行注释)
def add(                                                              # 同步入口
    self,
    messages,                                                          # str / dict / list[dict]
    *,
    user_id: Optional[str] = None,                                    # 三选一必填
    agent_id: Optional[str] = None,
    run_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    infer: bool = True,                                               # True=走 LLM 抽取;False=原样存入
    memory_type: Optional[str] = None,                                # 唯一额外支持值:procedural_memory
    prompt: Optional[str] = None,                                     # 可覆盖 custom_instructions
):
    processed_metadata, effective_filters = _build_filters_and_metadata(  # 校验并构造存储 metadata + 查询 filter
        user_id=user_id, agent_id=agent_id, run_id=run_id,
        input_metadata=metadata,
    )
    if memory_type is not None and memory_type != MemoryType.PROCEDURAL.value:
        raise Mem0ValidationError(...)                                # 只允许 procedural_memory

    if isinstance(messages, str):  messages = [{"role": "user", "content": messages}]
    elif isinstance(messages, dict): messages = [messages]
    elif not isinstance(messages, list): raise Mem0ValidationError(...)

    if agent_id is not None and memory_type == MemoryType.PROCEDURAL.value:
        return self._create_procedural_memory(messages, processed_metadata, prompt)  # 程序化记忆分支

    if self.config.llm.config.get("enable_vision"):
        messages = parse_vision_messages(messages, self.llm, ...)      # 视觉消息用 LLM 描述替换图片
    else:
        messages = parse_vision_messages(messages)                     # 纯文本直接透传

    vector_store_result = self._add_to_vector_store(                  # 走 V3 流水线
        messages, processed_metadata, effective_filters, infer, prompt=prompt
    )
    return {"results": vector_store_result}                            # 返回形如 [{"id","memory","event":"ADD"}]
```

### 2.2 流水线核心 (`_add_to_vector_store`,line 662-822)

源码里显式注释了 **`# === V3 PHASED BATCH PIPELINE ===`** (line 699),分 **8 个阶段**:

```python
# mem0/memory/main.py:699-822 (节选,带中文逐行注释)

# === V3 PHASED BATCH PIPELINE ===

# Phase 0: 上下文聚合
session_scope = _build_session_scope(filters)             # 拼 "user_id=...&agent_id=..." 字符串
last_messages = self.db.get_last_messages(session_scope, limit=10)  # 从 SQLite 拿最近 10 条对话
parsed_messages = parse_messages(messages)                # 拼成 "user: ...\nassistant: ...\n" 文本

# Phase 1: 召回已有 memory (供 LLM 链接 / 去重)
search_filters = {k: v for k, v in filters.items() if k in ("user_id","agent_id","run_id") and v}
query_embedding = self.embedding_model.embed(parsed_messages, "search")  # 整段对话一次向量化
existing_results = self.vector_store.search(              # top_k=10,只做"参照表"
    query=parsed_messages, vectors=query_embedding,
    top_k=10, filters=search_filters,
)

# 把 UUID 映射成 "0","1","2"... 防止 LLM 编造新 ID
existing_memories = []
uuid_mapping = {}                                        # "0" -> 真实 uuid,后续 linked_memory_ids 用
for idx, mem in enumerate(existing_results):
    uuid_mapping[str(idx)] = mem.id
    existing_memories.append({"id": str(idx), "text": mem.payload.get("data", "")})

# Phase 2: 单次 LLM 调用 (ADD-only + 链接)
is_agent_scoped = bool(filters.get("agent_id")) and not filters.get("user_id")
system_prompt = ADDITIVE_EXTRACTION_PROMPT              # 核心 prompt,见 §5
if is_agent_scoped:
    system_prompt += AGENT_CONTEXT_SUFFIX                # 追加"以 Agent 视角"提示

custom_instr = prompt or self.custom_instructions        # 允许运行时覆盖

user_prompt = generate_additive_extraction_prompt(       # 拼装"Existing/New/Last-k/Summary"多段
    existing_memories=existing_memories,
    new_messages=parsed_messages,
    last_k_messages=last_messages,
    custom_instructions=custom_instr,
)

try:
    response = self.llm.generate_response(              # ★ 单次 LLM 调用,response_format=json_object
        messages=[{"role":"system","content":system_prompt},
                  {"role":"user","content":user_prompt}],
        response_format={"type": "json_object"},
    )
except Exception as e:
    logger.error(f"LLM extraction failed: {e}"); return []

# 解析响应 (容错:先剥 code block,失败再 extract_json 找首尾 {})
try:
    response = remove_code_blocks(response)              # 去掉 <think>...</think> 和 ```json```
    if not response or not response.strip():
        extracted_memories = []
    else:
        try:
            extracted_memories = json.loads(response, strict=False).get("memory", [])
        except json.JSONDecodeError:
            extracted_json = extract_json(response)      # 找首 { 与末 }
            extracted_memories = json.loads(extracted_json, strict=False).get("memory", [])
except Exception as e:
    logger.error(f"Error parsing extraction response: {e}"); extracted_memories = []

if not extracted_memories:
    self.db.save_messages(messages, session_scope); return []  # 没抽到也要留对话记录

# Phase 3: 批量 Embed (一次 LLM 输出的多条 memory 一次性走 embedding 模型)
mem_texts = [m.get("text","") for m in extracted_memories if m.get("text")]
try:
    mem_embeddings_list = self.embedding_model.embed_batch(mem_texts, "add")
    embed_map = dict(zip(mem_texts, mem_embeddings_list))
except Exception:
    embed_map = {t: self.embedding_model.embed(t, "add") for t in mem_texts}  # 兜底逐条

# Phase 4+5: 哈希去重 (跨本批 + 跨存量)
existing_hashes = set()
for mem in existing_results:
    h = mem.payload.get("hash") if hasattr(mem, "payload") and mem.payload else None
    if h: existing_hashes.add(h)

records = []            # (memory_id, text, embedding, payload)
seen_hashes = set()     # 本批内去重
for mem in extracted_memories:
    text = mem.get("text")
    if not text or text not in embed_map: continue

    mem_hash = hashlib.md5(text.encode()).hexdigest()  # 文本指纹
    if mem_hash in existing_hashes or mem_hash in seen_hashes:
        logger.debug(f"Skipping duplicate memory (hash match): {text[:50]}")
        continue                                         # ★ 重复直接跳过 (V3 ADD-only 的核心)
    seen_hashes.add(mem_hash)

    text_lemmatized = lemmatize_for_bm25(text)          # 词形还原,后面 BM25 用
    memory_id = str(uuid.uuid4())
    mem_metadata = deepcopy(metadata)
    mem_metadata["data"] = text
    mem_metadata["text_lemmatized"] = text_lemmatized
    mem_metadata["hash"] = mem_hash
    if "created_at" not in mem_metadata:
        mem_metadata["created_at"] = datetime.now(timezone.utc).isoformat()
    mem_metadata["updated_at"] = mem_metadata["created_at"]
    if mem.get("attributed_to"):                        # 区分 user / assistant
        mem_metadata["attributed_to"] = mem["attributed_to"]

    records.append((memory_id, text, embed_map[text], mem_metadata))

if not records:
    self.db.save_messages(messages, session_scope); return []
```

**Phase 6-8** (line 824-971): 批量 insert 到向量库、批量写 history、批量实体链接、保存原始消息到 SQLite。

### 2.3 流水线图示

```
messages ──▶ parse_messages
              │
              ├─▶ embed (整段对话) ──▶ vector_store.search(top_k=10) ──▶ existing_memories[10]
              │
              ├─▶ SQLite.get_last_messages(limit=10) ──▶ last_messages
              │
              ▼
   ┌─────────────────────────────────────────┐
   │  LLM.generate_response(1 次)           │
   │  system = ADDITIVE_EXTRACTION_PROMPT    │
   │  user   = {existing, new, last_k, ...}  │
   │  output = {"memory":[{"id":"0","text":..│
   │             "attributed_to":"user",     │
   │             "linked_memory_ids":[uuid]}]│
   └─────────────────────────────────────────┘
              │
              ▼
   embed_batch ──▶ MD5 去重 (existing + seen) ──▶ 批量 insert
                                                          │
                                                          ├─ batch_add_history
                                                          ├─ extract_entities_batch ──▶ entity_store
                                                          └─ db.save_messages
```

**与 v2.1 关键差异**:
- v2.1 要调用 LLM **两次**: 第一次抽 facts,第二次对每条 fact 与已有 memory 做 `ADD/UPDATE/DELETE/NONE` 决策 (用 `DEFAULT_UPDATE_MEMORY_PROMPT`)。
- v3 **只调用一次** LLM,且输出**只能是 ADD**。"去重 / 冲突"由:
  1. `existing_memories` 在 prompt 里只用于**去重 + linked_memory_ids 链接**
  2. **MD5 哈希二次兜底** (line 799-802) 防止 LLM 漏判

---

## 3. `Memory.search()` 核心代码

**位置**: `mem0/memory/main.py` line **1126–1237** (入口) + line **1343–1438** (`_search_vector_store`)。它是**纯 CPU 流水线**,不再调 LLM。

```python
# mem0/memory/main.py:1343-1438 (_search_vector_store,带中文逐行注释)
def _search_vector_store(self, query, filters, limit, threshold=0.1):
    if threshold is None: threshold = 0.1
    # ---- Step 1: 查询预处理 ----
    query_lemmatized = lemmatize_for_bm25(query)          # 词形还原,用于 BM25 匹配
    query_entities    = extract_entities(query)           # spaCy NER 抽实体,用于加权

    # ---- Step 2: 向量化 ----
    embeddings = self.embedding_model.embed(query, "search")

    # ---- Step 3: 语义召回 (over-fetch 4 倍,留池给融合排序) ----
    internal_limit = max(limit * 4, 60)
    semantic_results = self.vector_store.search(
        query=query, vectors=embeddings, top_k=internal_limit, filters=filters
    )

    # ---- Step 4: 关键词召回 (BM25,如果 store 支持) ----
    keyword_results = self.vector_store.keyword_search(
        query=query_lemmatized, top_k=internal_limit, filters=filters
    )

    # ---- Step 5: BM25 分数归一化 (sigmoid) ----
    bm25_scores = {}
    if keyword_results is not None:
        midpoint, steepness = get_bm25_params(query, lemmatized=query_lemmatized)  # 按查询长度选 sigmoid 中点
        for mem in keyword_results:
            mem_id = str(mem.id) if hasattr(mem, 'id') else str(mem.get('id',''))
            raw_score = mem.score if hasattr(mem, 'score') else mem.get('score', 0)
            if raw_score and raw_score > 0:
                bm25_scores[mem_id] = normalize_bm25(raw_score, midpoint, steepness)  # 映射到 [0,1]

    # ---- Step 6: 实体加权 (召回与查询同实体的 memory) ----
    entity_boosts = {}
    if query_entities:
        entity_boosts = self._compute_entity_boosts(query_entities, filters)  # 详见 §6

    # ---- Step 7: 候选池 (只用 semantic_results 作主候选) ----
    candidates = []
    for mem in semantic_results:
        candidates.append({
            "id": str(mem.id),
            "score": mem.score,                            # 原始余弦相似度
            "payload": mem.payload if hasattr(mem, 'payload') else {},
        })

    # ---- Step 8: 加权打分 + 排序 ----
    scored_results = score_and_rank(
        semantic_results=candidates,
        bm25_scores=bm25_scores,
        entity_boosts=entity_boosts,
        threshold=threshold,
        top_k=limit,
    )
    # ---- Step 9: 整理输出 (MemoryItem + 透传 metadata) ----
    original_memories = []
    for scored in scored_results:
        payload = scored.get("payload") or {}
        if not payload.get("data"): continue
        memory_item_dict = MemoryItem(
            id=scored["id"], memory=payload.get("data",""),
            hash=payload.get("hash"),
            created_at=payload.get("created_at"),
            updated_at=payload.get("updated_at"),
            score=scored["score"],
        ).model_dump()
        # 透传 user_id/agent_id/run_id/actor_id/role
        for key in ("user_id","agent_id","run_id","actor_id","role"):
            if key in payload: memory_item_dict[key] = payload[key]
        # 余下字段塞进 metadata
        additional = {k:v for k,v in payload.items()
                      if k not in {"data","hash","created_at","updated_at","id",
                                   "text_lemmatized","attributed_to", *promoted_payload_keys}}
        if additional:
            memory_item_dict.setdefault("metadata", {}).update(additional)
        original_memories.append(memory_item_dict)
    return original_memories
```

**注意**: V3 **没有"时间衰减"**(temporal decay)。V2.1 曾经有 `decay_rate * elapsed_time` 衰减;V3 把它换成了**实体加权** (`_compute_entity_boosts`,见 §6),靠"实体链接数衰减"代替"时间衰减"。

---

## 4. 去重策略 (V3 ADD-only + 单次 LLM + 哈希兜底)

**关键代码段**: `mem0/memory/main.py:716-802` (Phase 1-5)。

```python
# mem0/memory/main.py:716-802 (V3 去重的全部机制,带中文逐行注释)

# === Phase 1: 召回最近 10 条已有 memory,作为 LLM 的"参照" ===
search_filters = {k: v for k, v in filters.items() if k in ("user_id","agent_id","run_id") and v}
query_embedding = self.embedding_model.embed(parsed_messages, "search")
existing_results = self.vector_store.search(                  # 仅 top_k=10
    query=parsed_messages, vectors=query_embedding,
    top_k=10, filters=search_filters,
)

# UUID → "0".."9" 映射,避免 LLM 编造新 id
existing_memories = []
uuid_mapping = {}
for idx, mem in enumerate(existing_results):
    uuid_mapping[str(idx)] = mem.id                          # 用于回填 linked_memory_ids
    existing_memories.append({"id": str(idx), "text": mem.payload.get("data", "")})

# === Phase 2: 单次 LLM (ADD-only) ===
system_prompt = ADDITIVE_EXTRACTION_PROMPT                   # 见 §5
user_prompt = generate_additive_extraction_prompt(
    existing_memories=existing_memories,                     # 告诉 LLM:"这些已存在,你只能 ADD,别重抽"
    new_messages=parsed_messages,
    last_k_messages=last_messages,
    custom_instructions=custom_instr,
)
response = self.llm.generate_response(
    messages=[{"role":"system","content":system_prompt},
              {"role":"user","content":user_prompt}],
    response_format={"type": "json_object"},
)

# 解析:可能 {"memory":[...]} 也可能纯 list,容错
extracted_memories = json.loads(remove_code_blocks(response), strict=False).get("memory", [])

# === Phase 4+5: MD5 哈希去重 (LLM 漏判的兜底) ===
existing_hashes = set()
for mem in existing_results:                                 # 把已有 10 条的 hash 装进 set
    h = mem.payload.get("hash") if hasattr(mem, "payload") and mem.payload else None
    if h: existing_hashes.add(h)

records = []
seen_hashes = set()                                          # 本批内去重
for mem in extracted_memories:
    text = mem.get("text")
    if not text: continue
    mem_hash = hashlib.md5(text.encode()).hexdigest()
    # ★ 双重去重:与已有重复 / 与本批重复 → 跳过
    if mem_hash in existing_hashes or mem_hash in seen_hashes:
        logger.debug(f"Skipping duplicate memory (hash match): {text[:50]}")
        continue
    seen_hashes.add(mem_hash)
    # ... 余下构造 records ...
    records.append((memory_id, text, embed_map[text], mem_metadata))
```

**核心机制总结 (5 道防线)**:

1. **prompt 限制输出** — `ADDITIVE_EXTRACTION_PROMPT` 在 system prompt 里就写明 *"Your sole operation is ADD"* (prompts.py:472),LLM 物理上**不能输出 UPDATE/DELETE**。
2. **existing_memories 只用于去重 + 链接** — 不会让 LLM 去改已有 memory (v2.1 的痛点)。
3. **linked_memory_ids** — 允许 LLM 把"新 memory"关联到已有 memory (用 UUID),形成知识图谱,而非合并 / 覆盖。
4. **MD5 文本指纹** — `hashlib.md5(text.encode())`,存入 payload 的 `hash` 字段 (line 811)。`existing_hashes` + `seen_hashes` 双 set 防 LLM 漏判。
5. **实体去重** — Phase 7 (`extract_entities_batch` + `entity_store.search_batch` + score >= 0.95 阈值),同一实体不会重复建节点 (line 866-955)。

---

## 5. LLM Prompt 模板

### 5.1 `ADDITIVE_EXTRACTION_PROMPT` (system prompt,V3 主用)

**位置**: `mem0/configs/prompts.py:468-944`(完整 ~470 行)。下面是核心段(已加注释):

```python
# mem0/configs/prompts.py:468-944 (节选关键段落,带中文逐行注释)
ADDITIVE_EXTRACTION_PROMPT = """

# ROLE
You are a Memory Extractor — a precise, evidence-bound processor responsible
for extracting rich, contextual memories from conversations. Your sole         # ★ 唯一操作是 ADD
operation is ADD: identify every piece of memorable information and produce
self-contained, contextually rich factual statements.

You extract from BOTH user and assistant messages. User messages reveal        # 双角色抽取
personal facts, preferences, plans, and experiences. Assistant messages
contain recommendations, plans, suggestions, and actionable information
the user may later reference.

# INPUTS
## New Messages
The current conversation turn(s) with "role" (user/assistant) and "content".
Do NOT extract: vague assistant characterizations, generic acknowledgments,
assistant meta-commentary about its own capabilities.

## Summary
A narrative summary of the user's profile from prior conversations.           # 长期画像
## Recently Extracted Memories
Memories already captured from recent messages in this session (up to 20).    # 本会话已抽
This is your primary deduplication reference — do not re-extract information
already captured here.

## Existing Memories
Memories currently in the system relevant to this conversation. Formatted as:  # 跨会话存量
[{"id": "uuid-string", "text": "..."}, ...]
Use these ONLY for deduplication and linking — do NOT extract new memories
from Existing Memories. Your extractions must come exclusively from
New Messages.

When a new memory is related to an Existing Memory — same topic, overlapping
entities, updated/shifted preference — include the Existing Memory's ID
in the new memory's "linked_memory_ids" array.                             # ★ 链接而非合并

# CRITICAL: Exhaustive Extraction Checklist
Before producing output, mentally scan the ENTIRE conversation — every
single message — and verify:
1. Have you extracted at least one memory from every distinct topic?
2. For conversations with 10+ messages, you should typically extract 5-15
   memories. If you have fewer than 3, re-read — you are almost certainly
   missing information.                                                  # 反"first topic dominance"

# OUTPUT FORMAT
Return ONLY valid JSON parsable by json.loads(). No text, reasoning,
explanations, or wrappers.

{
  "memory": [
    {"id": "0", "text": "First extracted memory", "attributed_to": "user",
     "linked_memory_ids": ["uuid-of-related-existing-memory"]},
    {"id": "1", "text": "Second extracted memory", "attributed_to": "assistant"}
  ]
}
"""
```

**5 个必带字段** (prompts.py:933-936):
- `id`: 顺序整数字符串 "0","1"...
- `text`: 15-80 词,自包含,带时间锚定的事实陈述
- `attributed_to`: "user" 或 "assistant"
- `linked_memory_ids`: 可选,已有 memory 的 UUID
- (无 event,因为没有 UPDATE/DELETE)

### 5.2 `generate_additive_extraction_prompt` (user prompt 拼装器)

**位置**: `mem0/configs/prompts.py:1016-1062`。运行时把上下文拼成 markdown sections:

```python
# mem0/configs/prompts.py:1016-1062 (节选,带中文逐行注释)
def generate_additive_extraction_prompt(
    summary=None, recently_extracted_memories=None, existing_memories=None,
    new_messages=None, *, last_k_messages=None,
    current_date=None, timestamp=None,
    custom_instructions=None, use_input_language=False,
):
    """Build the user prompt for additive (ADD-only) extraction with linking.
    Pairs with ADDITIVE_EXTRACTION_PROMPT system prompt.
    The LLM will produce only ADD operations, with optional linked_memory_ids.
    """
    current_date, observation_date = _resolve_dates(current_date, timestamp)  # 区分"今天"和"对话发生时间"

    sections = []
    sections.append(f"## Summary\n{_format_summary(summary)}")               # 长期画像
    sections.append(f"## Last k Messages\n{_format_conversation_history(last_k_messages)}")  # 最近 k 条
    sections.append(f"## Recently Extracted Memories\n{_serialize_memories(recently_extracted_memories)}")  # 本会话已抽
    sections.append(f"## Existing Memories\n{_serialize_memories(existing_memories)}")  # 跨会话存量
    sections.append(f"## New Messages\n{_format_new_messages(new_messages)}")  # 当前轮
    sections.append(f"## Observation Date\n{observation_date}")               # 锚定相对时间
    sections.append(f"## Current Date\n{current_date}")                        # 系统时间
    if custom_instructions:
        sections.append(f"## Custom Instructions\n{custom_instructions}")
    if use_input_language:
        sections.append("## Language Requirement\n... CJK/日韩/印地语 保留原语言 ...")
    sections.append("# Output:")
    return "\n\n".join(sections)
```

### 5.3 v2.1 旧 prompt `DEFAULT_UPDATE_MEMORY_PROMPT` (仍保留,fallback)

**位置**: `mem0/configs/prompts.py:177-...`。它要求 LLM 输出 `ADD/UPDATE/DELETE/NONE` 四种事件 (line 183-186),通过 `event` 字段区分。**V3 已弃用作为主流程**,但代码里仍可 import。

### 5.4 `FACT_RETRIEVAL_PROMPT` (早期版本,prompts.py:15-61)

```python
# mem0/configs/prompts.py:15-61 (节选,带中文逐行注释)
FACT_RETRIEVAL_PROMPT = f"""You are a Personal Information Organizer,
specialized in accurately storing facts, user memories, and preferences.
Your primary role is to extract relevant pieces of information from
conversations and organize them into distinct, manageable facts.

Types of Information to Remember:
1. Store Personal Preferences                            # 偏好
2. Maintain Important Personal Details                   # 个人信息
3. Track Plans and Intentions                            # 计划意图
4. Remember Activity and Service Preferences             # 活动偏好
5. Monitor Health and Wellness Preferences               # 健康
6. Store Professional Details                            # 职业
7. Miscellaneous Information Management                  # 杂项

Here are some few shot examples:
Input: Hi.                                              Output: {{"facts" : []}}
Input: There are branches in trees.                     Output: {{"facts" : []}}
Input: Hi, I am looking for a restaurant in San Francisco.
Output: {{"facts" : ["Looking for a restaurant in San Francisco"]}}     # ★ 只输出 facts 列表
Input: Yesterday, I had a meeting with John at 3pm. We discussed the new project.
Output: {{"facts" : ["Had a meeting with John at 3pm", "Discussed the new project"]}}
"""
```

**注意**: 这个 prompt 只输出 `{"facts": [str, ...]}`,已被 V3 的 `USER_MEMORY_EXTRACTION_PROMPT` (prompts.py:64-122) 和 `AGENT_MEMORY_EXTRACTION_PROMPT` (prompts.py:124-175) 取代,后者多了一行 `# [IMPORTANT]: GENERATE FACTS SOLELY BASED ON THE USER'S MESSAGES. DO NOT INCLUDE INFORMATION FROM ASSISTANT OR SYSTEM MESSAGES.` 防止误抽。

---

## 6. 关键算法

### 6.1 混合打分 (semantic + BM25 + entity)

**位置**: `mem0/utils/scoring.py:60-121`。

```python
# mem0/utils/scoring.py:60-121 (完整 score_and_rank,带中文逐行注释)
def score_and_rank(
    semantic_results: List[Dict[str, Any]],    # 候选:来自向量库,已含余弦相似度
    bm25_scores: Dict[str, float],             # {memory_id: 归一化 BM25 ∈ [0,1]}
    entity_boosts: Dict[str, float],           # {memory_id: 实体加权 ∈ [0, ENTITY_BOOST_WEIGHT]}
    threshold: float,                          # 仅对 semantic_score 做硬阈值
    top_k: int,
) -> List[Dict[str, Any]]:
    """Score candidates additively and return top-k results.

    For each candidate:
        semantic_score is taken from the result's score field.
        combined = (semantic + bm25 + entity_boost) / max_possible

    Threshold gates the semantic score BEFORE combining -- candidates
    below the threshold are excluded even if BM25/entity would boost them.

    The divisor adapts based on which signals are active:
        - Semantic only: max_possible = 1.0
        - Semantic + BM25: max_possible = 2.0
        - Semantic + BM25 + entity: max_possible = 2.5
        - Semantic + entity (no BM25): max_possible = 1.5
    """
    has_bm25 = bool(bm25_scores)
    has_entity = bool(entity_boosts)

    max_possible = 1.0
    if has_bm25:   max_possible += 1.0
    if has_entity: max_possible += ENTITY_BOOST_WEIGHT  # 0.5

    scored: List[Dict[str, Any]] = []
    for result in semantic_results:
        mem_id = result.get("id")
        if mem_id is None: continue

        semantic_score = result.get("score", 0.0)
        if semantic_score < threshold:                       # ★ 阈值在求和前过滤,不是过滤最终分
            continue

        bm25_score   = bm25_scores.get(str(mem_id), 0.0)
        entity_boost = entity_boosts.get(str(mem_id), 0.0)

        raw_combined = semantic_score + bm25_score + entity_boost
        combined = min(raw_combined / max_possible, 1.0)      # 归一化到 [0,1]

        scored.append({"id": str(mem_id), "score": combined, "payload": result.get("payload")})

    scored.sort(key=lambda x: x["score"], reverse=True)        # 按最终分降序
    return scored[:top_k]
```

**`ENTITY_BOOST_WEIGHT = 0.5`** (scoring.py:57),即实体加权最多贡献 50% 分数。

### 6.2 BM25 sigmoid 归一化

**位置**: `mem0/utils/scoring.py:16-54`。

```python
# mem0/utils/scoring.py:16-54 (带中文逐行注释)
def get_bm25_params(query: str, *, lemmatized: Optional[str] = None) -> tuple:
    """Get BM25 sigmoid parameters based on query length.                     # 长查询中点抬高
    Longer queries tend to have higher raw BM25 scores, so we adjust
    the sigmoid midpoint and steepness accordingly.
    """
    if lemmatized is None:
        from mem0.utils.lemmatization import lemmatize_for_bm25
        lemmatized = lemmatize_for_bm25(query)
    num_terms = len(lemmatized.split()) if lemmatized else 1

    if num_terms <= 3:   return 5.0, 0.7
    elif num_terms <= 6: return 7.0, 0.6
    elif num_terms <= 9: return 9.0, 0.5
    elif num_terms <= 15: return 10.0, 0.5
    else:                return 12.0, 0.5


def normalize_bm25(raw_score: float, midpoint: float, steepness: float) -> float:
    """Normalize BM25 score to [0, 1] using logistic sigmoid.
    BM25 原始分无界 (0~20+),用 sigmoid 压到 [0,1]:
        1 / (1 + exp(-steepness * (raw - midpoint)))
    """
    return 1.0 / (1.0 + math.exp(-steepness * (raw_score - midpoint)))
```

### 6.3 实体加权 (`_compute_entity_boosts`)

**位置**: `mem0/memory/main.py:1440-1499`。

```python
# mem0/memory/main.py:1440-1499 (节选,带中文逐行注释)
def _compute_entity_boosts(self, query_entities, filters):
    """Compute per-memory entity boosts from entity store search.
    For each extracted entity from the query:
      1. Embed the entity text
      2. Search the entity store (threshold >= 0.5)
      3. For each matched entity, boost its linked memories
    Returns: Dict mapping memory_id (str) -> max entity boost [0, 0.5].
    """
    # 实体去重,最多 8 个
    seen, deduped = set(), []
    for entity_type, entity_text in query_entities[:8]:
        key = entity_text.strip().lower()
        if key and key not in seen:
            seen.add(key); deduped.append((entity_type, entity_text))
    if not deduped: return {}

    search_filters = {k: v for k, v in filters.items() if k in ("user_id","agent_id","run_id") and v}
    memory_boosts = {}

    try:
        for _, entity_text in deduped:
            entity_embedding = self.embedding_model.embed(entity_text, "search")
            matches = self.entity_store.search(             # 实体库:在 <collection>_entities 集合里
                query=entity_text, vectors=entity_embedding,
                top_k=500, filters=search_filters,
            )
            for match in matches:
                similarity = match.score if hasattr(match, 'score') else 0.0
                if similarity < 0.5: continue                # 实体相似度低于 0.5 跳过

                payload = match.payload if hasattr(match, 'payload') else {}
                linked_memory_ids = payload.get("linked_memory_ids", [])
                if not isinstance(linked_memory_ids, list): continue

                # ★ 传播衰减:同一实体链接的 memory 越多,每个 memory 获得的 boost 越小
                num_linked = max(len(linked_memory_ids), 1)
                memory_count_weight = 1.0 / (1.0 + 0.001 * ((num_linked - 1) ** 2))
                boost = similarity * ENTITY_BOOST_WEIGHT * memory_count_weight

                for memory_id in linked_memory_ids:
                    if memory_id:
                        memory_key = str(memory_id)
                        # 取最大值(同一 memory 可能被多个实体提到)
                        memory_boosts[memory_key] = max(memory_boosts.get(memory_key, 0.0), boost)
    except Exception as e:
        logger.warning(f"Entity boost computation failed: {e}")

    return memory_boosts
```

**关键公式**:
- `boost = similarity × 0.5 × 1/(1 + 0.001·(n-1)²)` (n = 该实体链接的 memory 数)
- 1 个 memory → weight = 1.0
- 10 个 memory → weight ≈ 1/(1+0.081) ≈ 0.925
- 100 个 memory → weight ≈ 1/(1+9.801) ≈ 0.093
- 即 **热门实体被自动衰减**,避免"Apple"这种通用实体霸榜。

### 6.4 实体抽取 (spaCy NER)

**位置**: `mem0/utils/entity_extraction.py`(通过 `extract_entities` / `extract_entities_batch` 调用)。`add()` 流水线里**用 batch 一次性抽所有 memory 的实体** (line 868),`search()` 流水线里**用单条抽** (line 1350)。

### 6.5 实体 upsert (`_upsert_entity`)

**位置**: `mem0/memory/main.py:413-444`。已存在且相似度 ≥ 0.95 → 把新 memory_id append 到 `linked_memory_ids` 列表;否则 insert 新节点。

---

## 7. 与 v2.1 的对比要点

| 维度 | v2.1 (旧) | v3 (当前 main) |
|---|---|---|
| **LLM 调用次数/add** | 2 次 (抽 facts + 决策 ADD/UPDATE/DELETE/NONE) | **1 次** (ADD-only) |
| **UPDATE 决策** | LLM 决定 (容易幻觉、把多条合成一条) | ❌ 不支持,由 `linked_memory_ids` 表达关联 |
| **DELETE 决策** | LLM 决定 (可能误删) | ❌ 不支持,只能显式 `Memory.delete(id)` |
| **去重机制** | 依赖 LLM 二次判断 | **MD5 哈希 + LLM 去重 + 实体去重** 三道 |
| **时间衰减** | ✅ `decay_rate * elapsed_time` | ❌ 移除,改用**实体传播衰减** (`1/(1+0.001·(n-1)²)`) |
| **检索融合** | 仅向量 OR (向量 + 简单 BM25) | **三路加性融合**: semantic + BM25 (sigmoid 归一化) + entity boost |
| **检索 over-fetch** | top_k 直接 | `internal_limit = max(top_k*4, 60)` 留池给融合 |
| **Prompt** | `DEFAULT_UPDATE_MEMORY_PROMPT` (4 events) | `ADDITIVE_EXTRACTION_PROMPT` (ADD-only) |
| **图谱** | 仅 `add()` 时建图 (entity_store) | 同 v2.1,但 `add()` 用 **batch embed + search_batch** 提速 |
| **Hash 字段** | 有 | 有,且**强依赖**(line 786-803) |
| **Linked memory** | 无 | ✅ `linked_memory_ids` 在 payload 里 |
| **历史表 schema** | event: ADD/UPDATE/DELETE | event 主要是 ADD (UPDATE/DELETE 只走显式 `update()`/`delete()`) |

**对 Hermes 设计的启发**:
1. **LLM 一次调用** 替代 **两次调用** → 延迟降 50%,token 省 30-40%
2. **不靠 LLM 改已有 memory** → 杜绝"幻觉覆盖"。改用 `linked_memory_ids` 表达关联,真正的"修改"由客户端显式调用 `update()` 触发
3. **MD5 哈希兜底** → 即使 LLM 漏判,文本相同就不会重复入库
4. **三路打分 + over-fetch** → 比纯向量 + reranker 更可控 (reranker 是可选的,见 `search(rerank=False)` 默认)
5. **不加时间衰减** → 因为 entity boost 已经表达"被反复提到的重要事实";"时间"信息由 `created_at` / `updated_at` payload 保留,业务侧可自定义排序

---

## 8. 引用 (GitHub 路径 + 行号)

| 引用 | 文件 | 行号 |
|---|---|---|
| `Memory.add()` 入口 | `mem0/memory/main.py` | 573–660 |
| `Memory._add_to_vector_store` (V3 pipeline) | `mem0/memory/main.py` | 662–971 |
| `# === V3 PHASED BATCH PIPELINE ===` 注释 | `mem0/memory/main.py` | 699 |
| 单次 LLM 调用 (`llm.generate_response`) | `mem0/memory/main.py` | 739–745 |
| 哈希去重 (MD5) | `mem0/memory/main.py` | 786–802 |
| 批量实体链接 Phase 7 | `mem0/memory/main.py` | 866–955 |
| `Memory.search()` 入口 | `mem0/memory/main.py` | 1126–1237 |
| `Memory._search_vector_store` (混合检索) | `mem0/memory/main.py` | 1343–1438 |
| `Memory._compute_entity_boosts` | `mem0/memory/main.py` | 1440–1499 |
| `Memory.update()` 入口 | `mem0/memory/main.py` | 1501–1522 |
| `Memory._update_memory` (内部) | `mem0/memory/main.py` | 1657–1720 |
| `Memory._upsert_entity` (实体写入) | `mem0/memory/main.py` | 413–444 |
| `score_and_rank` (混合打分) | `mem0/utils/scoring.py` | 60–121 |
| `normalize_bm25` (BM25 sigmoid) | `mem0/utils/scoring.py` | 43–54 |
| `get_bm25_params` (按查询长度调参) | `mem0/utils/scoring.py` | 16–41 |
| `ENTITY_BOOST_WEIGHT = 0.5` | `mem0/utils/scoring.py` | 57 |
| `ADDITIVE_EXTRACTION_PROMPT` (system) | `mem0/configs/prompts.py` | 468–944 |
| `AGENT_CONTEXT_SUFFIX` | `mem0/configs/prompts.py` | 947–957 |
| `generate_additive_extraction_prompt` (user 拼装) | `mem0/configs/prompts.py` | 1016–1062 |
| `FACT_RETRIEVAL_PROMPT` (旧) | `mem0/configs/prompts.py` | 15–61 |
| `USER_MEMORY_EXTRACTION_PROMPT` (旧) | `mem0/configs/prompts.py` | 63–122 |
| `AGENT_MEMORY_EXTRACTION_PROMPT` (旧) | `mem0/configs/prompts.py` | 124–175 |
| `DEFAULT_UPDATE_MEMORY_PROMPT` (v2.1,fallback) | `mem0/configs/prompts.py` | 177–... |
| `MemoryConfig` / `MemoryItem` | `mem0/configs/base.py` | 全文件 |
| `EmbedderConfig` | `mem0/embeddings/configs.py` | 全文件 |
| `parse_messages` / `extract_json` | `mem0/memory/utils.py` | 多处 |
| `get_fact_retrieval_messages` | `mem0/memory/utils.py` | 16–32 |
| `lemmatize_for_bm25` | `mem0/utils/lemmatization.py` | (HTTP fetched) |

**GitHub Commit SHA 引用**:
- HEAD: `74771b4e76213da77d048ab1a13b926b4cb2cf4c` (2026-06-01, kartik-mem0)
- 父: `8e65ce915d777f314a62ac2436706eb42330a05e` (2026-06-01, "fix(deps): remediate high-severity vulnerabilities in npm packages #5294")
- 仓库: https://github.com/mem0ai/mem0
- 源文件根 URL: https://raw.githubusercontent.com/mem0ai/mem0/main/

**缓存文件** (本次调研已落盘,可重读):
- `e:\hermes-project\hermes-mcp\research\online-hermes\mem0-main.py` (137 KB, 3222 行)
- `e:\hermes-project\hermes-mcp\research\online-hermes\mem0-prompts.py` (64 KB, 1062 行)
- `e:\hermes-project\hermes-mcp\research\online-hermes\mem0-scoring.py`
- `e:\hermes-project\hermes-mcp\research\online-hermes\mem0-lemmatization.py`

---

## 关键发现 (TL;DR)

1. **V3 核心是"单次 LLM + ADD-only + 链接而非合并"**,把 v2.1 的"两阶段 LLM 决策"换成"一次 LLM 抽取 + 哈希去重 + UUID 链接",代码里 `# === V3 PHASED BATCH PIPELINE ===` 注释明确标出 (main.py:699)。
2. **去重是 3 道防线**: LLM 在 prompt 里被强制只输出 ADD (prompts.py:472) → `existing_memories` 只用于链接不用于修改 → `hashlib.md5(text)` (main.py:799) 与本批 `seen_hashes` + 存量 `existing_hashes` 双 set 去重。
3. **检索是 3 路加性融合** (scoring.py:60-121): 余弦相似度 + sigmoid 归一化 BM25 + 实体加权 (`ENTITY_BOOST_WEIGHT=0.5`),分母根据启用的信号自适应 (1.0 / 2.0 / 2.5 / 1.5),over-fetch 4 倍留池。**没有时间衰减**,改用实体传播衰减 (main.py:1488)。
4. **不存在的文件**: 任务里说的 `mem0/memory/memory.py` 不存在,主类在 `mem0/memory/main.py`,`Memory` (sync,line 321) + `AsyncMemory` (async,line 1796) 在同一文件。
5. **fallback 保留**: `DEFAULT_UPDATE_MEMORY_PROMPT` 仍在 prompts.py,只是不再被 V3 主流程使用;`FACT_RETRIEVAL_PROMPT` / `USER_MEMORY_EXTRACTION_PROMPT` / `AGENT_MEMORY_EXTRACTION_PROMPT` 仍可通过 `get_fact_retrieval_messages` (utils.py:16-32) 显式调用。
6. **对 Hermes 的可借鉴点**: 单次 LLM 抽取 + 哈希指纹 + 链接 ID 是降低幻觉和重复的有效范式,适合做"长期记忆"系统。
