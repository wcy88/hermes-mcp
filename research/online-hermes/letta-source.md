# Letta 项目源码深度分析（基于 main 分支 2026-06-04）

> 调研范围：`https://github.com/letta-ai/letta`（main 分支）
> 调研日期：2026-06-04
> 文件来源：`https://raw.githubusercontent.com/letta-ai/letta/main/...`
> 注：`main` 分支已迁移到 v1 agent + sleeptime / git-backed memory 体系，老的 `letta/memory.py`（MemGPT 时代的 `summarize_messages`）已被重写/迁移到 `letta/services/summarizer/` 目录中。

---

## 1. 项目结构概览

### 1.1 顶层布局（`letta/` 目录核心子包）
| 子包 / 目录 | 角色 | 关键文件 |
| --- | --- | --- |
| `letta/agent.py` | **主循环 + Agent 实例**（`BaseAgent` / `Agent`） | `agent.py`（1571 行） |
| `letta/schemas/memory.py` | Core Memory 的 Pydantic 模型（`Memory` / `ContextWindowOverview`），含 core memory 渲染逻辑 | `schemas_memory.py` |
| `letta/services/agent_manager.py` | Agent / 消息 / passage 生命周期管理 | `agent_manager.py` |
| `letta/services/message_manager.py` | recall 存储（消息库） CRUD + 检索 | `message_manager.py` |
| `letta/services/passage_manager.py` | 段落/向量 passage 的写库（pgvector padding、TPUF 双写） | `passage_manager.py` |
| `letta/services/archive_manager.py` | Archival Memory 抽象（Archive + Passage） | `archive_manager.py` |
| `letta/services/summarizer/` | 新版对话压缩 / 反思（`Summarizer` 类 + `EphemeralSummaryAgent`） | `summarizer.py` |
| `letta/prompts/prompt_generator.py` | System Prompt 模板与 `<memory_metadata>` 块生成 | `prompt_generator.py` |
| `letta/llm_api/llm_api_tools.py` | 直接调用 LLM 的 `create()` 入口（已逐步被 LLMClient 替代） | `llm_api_tools.py` |
| `letta/server/rest_api/app.py` | FastAPI HTTP / SSE 服务入口（API routes） | `app.py` |

### 1.2 三层记忆模型（Letta v1 视角）
| 层 | 数据载体 | 写入触发点 | 检索触发点 | 物理后端 |
| --- | --- | --- | --- | --- |
| **Core Memory** | `Memory` 模型（`List[Block]` 标签块：persona / human / …） | LLM 通过 `core_memory_*` tool 调，`Agent._handle_ai_response` → `update_memory_if_changed` | 直接渲染进 system prompt（`Memory._render_memory_blocks_*`） | Postgres `Block` 表 |
| **Recall Memory** | `Message`（in-context messages + 持久化） | 每次 `inner_step` 末尾 `append_to_in_context_messages` | `conversation_search` tool → `MessageManager.search_messages_async` | Postgres `Message` 表 + 可选 Turbopuffer |
| **Archival Memory** | `Archive` + `ArchivalPassage`（带 embedding） | `archival_memory_insert` tool → `ArchiveManager.create_passage_in_archive_async` | `archival_memory_search` tool → 向量/文本混合 | Postgres + pgvector，**或** Turbopuffer（向量后端可插拔） |

---

## 2. Agent Loop 核心代码

> 文件：`letta/agent.py`（main 分支最新版本）
> 核心入口：`Agent.step`（外层 chained loop）→ `Agent.inner_step`（单步）→ `Agent._get_ai_reply` + `Agent._handle_ai_response`

### 2.1 外层 chain loop（`Agent.step`，第 752–855 行）

```python
@trace_method
def step(
    self,
    input_messages: List[MessageCreate],
    chaining: bool = True,
    max_chaining_steps: Optional[int] = None,
    put_inner_thoughts_first: bool = True,
    **kwargs,
) -> LettaUsageStatistics:
    """Run Agent.step in a loop, handling chaining via heartbeat requests and function failures"""
    # 清空 tool rule 求解器历史（每个 send_message 重新加载 agent）
    self.tool_rules_solver.clear_tool_history()
    # 把 SDK 传入的 MessageCreate 转成 DB Message
    next_input_messages = convert_message_creates_to_messages(input_messages, self.agent_state.id, self.agent_state.timezone)
    counter = 0
    total_usage = UsageStatistics()
    step_count = 0
    function_failed = False
    steps_messages = []
    while True:                                          # ① 核心外层循环
        kwargs["first_message"] = False
        kwargs["step_count"] = step_count
        kwargs["last_function_failed"] = function_failed
        step_response = self.inner_step(                  # ② 真正执行一步
            messages=next_input_messages,
            put_inner_thoughts_first=put_inner_thoughts_first,
            **kwargs,
        )
        # 收集返回：是否心跳 / 是否失败 / token 警告 / 用量
        heartbeat_request = step_response.heartbeat_request
        function_failed    = step_response.function_failed
        token_warning      = step_response.in_context_memory_warning
        usage              = step_response.usage
        steps_messages.append(step_response.messages)

        step_count += 1
        total_usage += usage
        counter += 1
        self.interface.step_complete()
        save_agent(self)                                  # ③ 每步都把 agent_state 落库

        # —— 停止条件 ——
        if not chaining:                                  # 单步模式
            break
        elif max_chaining_steps is not None and counter > max_chaining_steps:
            break
        # —— 链式触发条件 ——
        elif token_warning and summarizer_settings.send_memory_warning_message:
            next_input_messages = [Message.dict_to_message(agent_id=..., role="user", content=get_token_limit_warning())]
            continue
        elif function_failed:
            next_input_messages = [Message.dict_to_message(agent_id=..., role="user", content=get_heartbeat(..., FUNC_FAILED_HEARTBEAT_MESSAGE))]
            continue
        elif heartbeat_request:                           # 子代理结束 + 还想继续干活
            next_input_messages = [Message.dict_to_message(agent_id=..., role="user", content=get_heartbeat(..., REQ_HEARTBEAT_MESSAGE))]
            continue
        else:
            break                                         # 默认 send_message 终止

    if self.agent_state.message_buffer_autoclear:
        self.agent_state = self.agent_manager.trim_all_in_context_messages_except_system(self.agent_state.id, actor=self.user)
    return LettaUsageStatistics(**total_usage.model_dump(), step_count=step_count, steps_messages=steps_messages)
```

**中文解读**：`step()` 是一个用 `while True` 包裹的"链式循环"，每次只发一次 LLM 调用（`inner_step`），由 LLM 通过 tool 调用的 `request_heartbeat` 参数决定是否继续。如果 LLM 调用 `send_message`（terminal tool）则循环退出；如果调用了 `request_heartbeat=true` 的非终止 tool，则把一条 heartbeat user message 塞回去再调一次 `inner_step`。`function_failed` 与 `token_warning` 是另外两条继续/重试信号。

### 2.2 内层单步（`Agent.inner_step`，第 857–1020 行）

```python
def inner_step(self, messages, first_message=False, ...):
    """Runs a single step in the agent loop (generates at most one LLM call)"""
    try:
        job_id = metadata.get("job_id") if metadata else None
        step_id = generate_step_id()

        # Step 0: 把 core memory 重新装载到 agent_state
        current_persisted_memory = Memory(
            blocks=[self.block_manager.get_block_by_id(block.id, actor=self.user) for block in self.agent_state.memory.get_blocks()],
            file_blocks=self.agent_state.memory.file_blocks,
            agent_type=self.agent_state.agent_type,
        )
        self.update_memory_if_changed(current_persisted_memory)   # 比较并落库

        # Step 1: 拼装 in-context messages = DB 现存 + 本轮新增
        in_context_messages = self.agent_manager.get_in_context_messages(agent_id=self.agent_state.id, actor=self.user)
        input_message_sequence = in_context_messages + messages

        # Step 2: 调 LLM
        response = self._get_ai_reply(
            message_sequence=input_message_sequence,
            first_message=first_message, stream=stream,
            step_count=step_count, last_function_failed=last_function_failed,
            put_inner_thoughts_first=put_inner_thoughts_first, step_id=step_id,
        )
        response_message = response.choices[0].message

        # Step 3-5: 解析 → 调 tool → 拼装 tool 响应
        all_response_messages, heartbeat_request, function_failed = self._handle_ai_response(
            response_message, response_message_id=response.id if stream else None,
            group_id=input_message_sequence[-1].group_id,
        )
        all_new_messages = (messages + all_response_messages) if messages else all_response_messages

        # 记忆压力监控
        current_total_tokens = response.usage.total_tokens
        if current_total_tokens > summarizer_settings.memory_warning_threshold * int(self.agent_state.llm_config.context_window):
            if not self.agent_alerted_about_memory_pressure:
                active_memory_warning = True
                self.agent_alerted_about_memory_pressure = True

        # 落库 step / messages
        step = self.step_manager.log_step(...)
        for m in all_new_messages:
            m.step_id = step.id
        self.agent_state = self.agent_manager.append_to_in_context_messages(
            all_new_messages, agent_id=self.agent_state.id, actor=self.user,
        )
        return AgentStepResponse(messages=all_new_messages, heartbeat_request=..., ...)
    except Exception as e:
        # 上下文溢出：尝试自动 summarize
        if is_context_overflow_error(e):
            if summarize_attempt_count <= summarizer_settings.max_summarizer_retries:
                self.summarize_messages_inplace()             # ← 反思/压缩入口
                return self.inner_step(messages=messages, ..., summarize_attempt_count=summarize_attempt_count + 1)
            raise ContextWindowExceededError(...)
```

**中文解读**：一次 `inner_step` = （同步 core memory 状态）→ （拼装消息序列）→ （调 LLM）→ （执行 tool call）→ （写 step 日志 + 写消息库 + 更新 message_ids）。上下文超限时自动重试 `summarize_messages_inplace` 最多 N 次（默认 3）。

### 2.3 LLM 调用与 tool 执行（`_get_ai_reply` + `_handle_ai_response`）

```python
@trace_method
def _get_ai_reply(self, message_sequence, function_call=None, first_message=False,
                  stream=False, empty_response_retry_limit=3, backoff_factor=0.5,
                  max_delay=10.0, step_count=None, last_function_failed=False,
                  put_inner_thoughts_first=True, step_id=None):
    # 用 tool rule solver 计算当前允许调用的 tool 集合
    available_tools = set([t.name for t in self.agent_state.tools])
    allowed_tool_names = self.tool_rules_solver.get_allowed_tool_names(
        available_tools=available_tools, last_function_response=self.last_function_response
    ) or list(available_tools)
    if last_function_failed and self.tool_rules_solver.tool_call_history:
        # 防止重试同一个失败的 tool
        allowed_tool_names = [f for f in allowed_tool_names if f != self.tool_rules_solver.tool_call_history[-1]]
    allowed_functions = [func for func in agent_state_tool_jsons if func["name"] in allowed_tool_names]
    # 首步强制调 init tool / 工具集只剩一个时也强制
    force_tool_call = self.tool_rules_solver.init_tool_rules[0].tool_name \
        if (step_count==0 and not self.supports_structured_output and self.tool_rules_solver.init_tool_rules) \
        else (allowed_tool_names[0] if (step_count and len(allowed_tool_names)==1) else None)
    for attempt in range(1, empty_response_retry_limit+1):
        llm_client = LLMClient.create(provider_type=self.agent_state.llm_config.model_endpoint_type, ...)
        response = llm_client.send_llm_request(messages=message_sequence, llm_config=..., tools=allowed_functions,
                                                force_tool_call=force_tool_call, step_id=step_id)
        # 校验 finish_reason
        if response.choices[0].finish_reason not in ["stop","function_call","tool_calls"]:
            if response.choices[0].finish_reason == "length":
                raise RuntimeError("Finish reason was length (maximum context length)")
            else:
                raise ValueError(...)
        if response.usage.total_tokens > self.agent_state.llm_config.context_window:
            self.summarize_messages_inplace()           # ← 触发压缩
        return response
```

`_handle_ai_response`（第 445–750 行）负责：
1. 解析 tool call（`response_message.tool_calls[0]`）；
2. 通过 `ToolManager().get_tool_by_name` 拿到目标 tool 元数据；
3. 用 `ToolExecutionSandbox` 真正执行 tool（在 `execute_tool_and_persist_state` 中），把 tool 返回值打包成 `Message(role="tool", name=fn_name, content=[...])`；
4. 错误路径统一走 `_handle_function_error_response`，强制把 `request_heartbeat=True` 返回给外层；
5. 调 `rebuild_system_prompt` 把 system message 用最新 core memory 重写一次。

---

## 3. Memory 写入实现

### 3.1 Core Memory 写入（`Agent.update_memory_if_changed`，`agent.py:200-234`）

```python
def update_memory_if_changed(self, new_memory: Memory) -> bool:
    """比较 DB 中的 system message 内容，如果 LLM 改了 core memory blocks，就落库并重建 system prompt"""
    system_message = self.message_manager.get_message_by_id(message_id=self.agent_state.message_ids[0], actor=self.user)
    if new_memory.compile() not in system_message.content[0].text:    # 仅在 system message 中已不包含最新 memory 字符串时才写
        for label in self.agent_state.memory.list_block_labels():
            updated_value = new_memory.get_block(label).value
            if updated_value != self.agent_state.memory.get_block(label).value:
                block_id = self.agent_state.memory.get_block(label).id
                # 直接 UPDATE blocks 表（LRW：left-right-write）
                self.block_manager.update_block(block_id=block_id, block_update=BlockUpdate(value=updated_value), actor=self.user)
        # 从 DB 重新 load block（保证拿到的 timestamp 跟其他进程一致）
        self.agent_state.memory = Memory(
            blocks=[self.block_manager.get_block_by_id(block.id, actor=self.user) for block in self.agent_state.memory.get_blocks()],
            file_blocks=self.agent_state.memory.file_blocks,
            agent_type=self.agent_state.agent_type,
        )
        # 触发 system message 重建（生成新 Message 写入 recall 库）
        self.agent_state = self.agent_manager.rebuild_system_prompt(agent_id=self.agent_state.id, actor=self.user)
        return True
    return False
```

**中文解读**：core memory 的写入是被动的——`Memory` 对象由 LLM 通过 `core_memory_replace / core_memory_append / core_memory_insert` 等 tool 修改之后，下一次 `inner_step` 入口处 `update_memory_if_changed` 把它和 DB 里的 system message 做字符串比较，不一致就 `UPDATE blocks` 表 + 重建 system message（rebuild 会产生一条新的 system Message 落 recall 库）。`ensure_read_only_block_not_modified` 会在写之前做一次 `read_only` 校验。

### 3.2 Recall Memory 写入（`AgentManager.append_to_in_context_messages`，`agent_manager.py:1650-1654`）

```python
@enforce_types
@trace_method
def append_to_in_context_messages(self, messages: List[PydanticMessage], agent_id: str, actor: PydanticUser) -> PydanticAgentState:
    """把本轮新产生的 assistant / tool 消息写库，并把它们追加到 agent 的 in-context 消息 ID 列表尾部"""
    messages = self.message_manager.create_many_messages(messages, actor=actor)  # 真正写 messages 表
    message_ids = self.get_agent_by_id(agent_id=agent_id, actor=actor).message_ids or []
    message_ids += [m.id for m in messages]
    return self.set_in_context_messages(agent_id=agent_id, message_ids=message_ids, actor=actor)  # 更新 AgentModel.message_ids
```

**中文解读**：每个 `inner_step` 结束都会 `append_to_in_context_messages`——先 `INSERT INTO messages`（recall 存储），再把新消息 ID 追加到 `agents.message_ids` 列表尾部。Recall = Postgres `messages` 表全部历史 + `agents.message_ids` 决定哪些进当前上下文窗口。

### 3.3 Archival Memory 写入（`ArchiveManager.create_passage_in_archive_async`，`archive_manager.py:284-372`）

```python
@enforce_types
@raise_on_invalid_id(param_name="archive_id", expected_prefix=PrimitiveType.ARCHIVE)
@trace_method
async def create_passage_in_archive_async(
    self, archive_id: str, text: str,
    metadata: Optional[Dict]=None, tags: Optional[List[str]]=None,
    created_at: Optional[str]=None, actor: PydanticUser=None,
) -> PydanticPassage:
    """把一条 passage（archival 记忆单元）写进 Archive"""
    from letta.llm_api.llm_client import LLMClient
    from letta.services.passage_manager import PassageManager

    archive = await self.get_archive_by_id_async(archive_id=archive_id, actor=actor)   # 校验 archive 存在

    # 1) 在线调用 embedding API 把 text 编码成向量
    embedding = None
    if archive.embedding_config is not None:
        embedding_client = LLMClient.create(provider_type=archive.embedding_config.embedding_endpoint_type, actor=actor)
        embeddings = await embedding_client.request_embeddings([text], archive.embedding_config)
        embedding = embeddings[0] if embeddings else None

    parsed_created_at = datetime.fromisoformat(created_at) if created_at else None

    # 2) 拼装 PydanticPassage
    passage = PydanticPassage(
        text=text, archive_id=archive_id, organization_id=actor.organization_id,
        metadata=metadata or {}, tags=tags, embedding_config=archive.embedding_config,
        embedding=embedding, created_at=parsed_created_at,
    )

    # 3) 通过 PassageManager 落 SQL（处理 pgvector 维度 padding / 去 null byte / 双写 tags junction）
    passage_manager = PassageManager()
    created_passage = await passage_manager.create_agent_passage_async(pydantic_passage=passage, actor=actor)

    # 4) 可选双写 Turbopuffer（向量库）
    if archive.vector_db_provider == VectorDBProvider.TPUF:
        try:
            from letta.helpers.tpuf_client import TurbopufferClient
            tpuf_client = TurbopufferClient()
            await tpuf_client.insert_archival_memories(
                archive_id=archive.id, text_chunks=[created_passage.text],
                passage_ids=[created_passage.id], organization_id=actor.organization_id,
                actor=actor, embeddings=[created_passage.embedding],
            )
        except Exception as e:
            logger.error(f"Failed to upload passage to Turbopuffer: {e}")  # SQL 写成功就不抛错
    return created_passage
```

**中文解读**：archival 写入分四步——(a) 取 archive 元数据（含 embedding_config）；(b) 调 embedding API 编码文本；(c) 走 `PassageManager.create_agent_passage_async` 写 SQL，自动 `numpy.pad` 到 `MAX_EMBEDDING_DIM`（pgvector 维度对齐）+ 单独写 `passage_tag` 联结表（`PassageManager._create_tags_for_passage`，第 49–85 行）+ 去 `\x00`；(d) 后端若为 TPUF，则再向 Turbopuffer 写一次，失败不回滚（best-effort dual-write）。

### 3.4 Embedding 维度对齐（`PassageManager.create_agent_passage_async`，`passage_manager.py:134-195`）

```python
@enforce_types
@trace_method
async def create_agent_passage_async(self, pydantic_passage: PydanticPassage, actor: PydanticUser) -> PydanticPassage:
    """Create a new agent passage."""
    if not pydantic_passage.archive_id: raise ValueError("Agent passage must have archive_id")
    if pydantic_passage.source_id:    raise ValueError("Agent passage cannot have source_id")
    data = pydantic_passage.model_dump(to_orm=True)

    # ① 标签去重：JSON 列 + 联结表保持一致
    tags = data.get("tags")
    if tags:
        tags = list(set(tags))

    # ② pgvector 维度对齐：所有 embedding 都被 pad 到 MAX_EMBEDDING_DIM（Postgres 共享列宽）
    embedding = data["embedding"]
    if embedding:
        import numpy as np
        from letta.helpers.tpuf_client import should_use_tpuf
        if not should_use_tpuf():           # TPUF 不需要 pad
            np_embedding = np.array(embedding)
            if np_embedding.shape[0] != MAX_EMBEDDING_DIM:
                embedding = np.pad(np_embedding, (0, MAX_EMBEDDING_DIM - np_embedding.shape[0]), mode="constant").tolist()

    # ③ PostgreSQL 拒绝 \x00，主动去掉
    text = data["text"]
    if text and "\x00" in text:
        text = text.replace("\x00", "")
        logger.warning(f"Removed null bytes from passage text ...")

    common_fields = {"id": data.get("id"), "text": text, "embedding": embedding, ...}
    agent_fields = {"archive_id": data["archive_id"]}
    passage = ArchivalPassage(**common_fields, **agent_fields)
    async with db_registry.async_session() as session:
        passage = await passage.create_async(session, actor=actor)
        # ④ 双写 tag 联结表（保证 DISTINCT / WHERE tag=? 高效查询）
        if tags:
            await self._create_tags_for_passage(session=session, passage_id=passage.id, archive_id=passage.archive_id,
                                                organization_id=passage.organization_id, tags=tags, actor=actor)
        return passage.to_pydantic()
```

**中文解读**：去重 = `list(set(tags))`；维度对齐 = `np.pad(..., (0, MAX_EMBEDDING_DIM - len))`；TPUF 时跳过 padding，因为 TPUF 自带列存；tag 同时写 JSON 列 + `passage_tag` 联结表（junction table 加速 `DISTINCT` / `WHERE tag=?`）。

---

## 4. Memory 检索实现

### 4.1 Core Memory 检索（直接渲染到 system prompt）

`Memory` 模型本身就是检索产物——`Agent._get_ai_reply` 把 `agent_state.memory.compile()` 拼进 system message 即可。核心渲染器（`schemas_memory.py:142-203`）：

```python
@trace_method
def _render_memory_blocks_standard(self, s: StringIO):
    renderable = self._get_renderable_blocks()                 # git-enabled 时仅 system/* 块
    if len(renderable) == 0: s.write(""); return
    s.write("<memory_blocks>\nThe following memory blocks are currently engaged in your core memory unit:\n\n")
    for idx, block in enumerate(renderable):
        label = self._display_label(block.label or "block")    # 去掉 git 模式下的 system/ 前缀
        value = block.value or ""
        desc  = block.description or ""
        chars_current = len(value)
        limit = block.limit if block.limit is not None else 0
        s.write(f"<{label}>\n")
        s.write("<description>\n" f"{desc}\n" "</description>\n")
        s.write("<metadata>")
        if getattr(block, "read_only", False):
            s.write("\n- read_only=true")
        s.write(f"\n- chars_current={chars_current}\n- chars_limit={limit}\n</metadata>\n")
        s.write("<value>\n" f"{value}\n" "</value>\n" f"</{label}>\n")
        if idx != len(renderable) - 1: s.write("\n")
    s.write("\n</memory_blocks>")
```

**中文解读**：core memory 没有"查询"——它**永远在 system prompt 顶部**完整呈现。每个 block 暴露 `value`（当前内容）、`chars_current/limit`（防止 LLM 写超）、`read_only` 标记以及 `description`（让 LLM 知道这个块是干什么的）。git 模式支持把 block label 当成路径渲染成嵌套 XML（`system/human` → `<human>`）。

### 4.2 Recall Memory 检索（`MessageManager.search_messages_async`，`message_manager.py:1142-1260`）

```python
@enforce_types
@trace_method
async def search_messages_async(
    self, agent_id: str, actor: PydanticUser,
    query_text: Optional[str]=None, search_mode: str="hybrid",
    roles: Optional[List[MessageRole]]=None,
    project_id: Optional[str]=None, template_id: Optional[str]=None,
    limit: int=50, start_date: Optional[datetime]=None, end_date: Optional[datetime]=None,
) -> List[Tuple[PydanticMessage, dict]]:
    """Search messages using Turbopuffer if enabled, otherwise fall back to SQL search."""
    from letta.helpers.tpuf_client import TurbopufferClient, should_use_tpuf_for_messages
    if should_use_tpuf_for_messages():                          # ① TPUF 路径（生产默认）
        try:
            tpuf_client = TurbopufferClient()
            results = await tpuf_client.query_messages_by_agent_id(
                agent_id=agent_id, organization_id=actor.organization_id, actor=actor,
                query_text=query_text, search_mode=search_mode,        # "vector" | "fts" | "hybrid" | "timestamp"
                top_k=limit, roles=roles, project_id=project_id, template_id=template_id,
                start_date=start_date, end_date=end_date,
            )
            message_tuples = []
            for msg_dict, score, metadata in results:
                message = PydanticMessage(
                    id=msg_dict["id"], agent_id=agent_id, role=MessageRole(msg_dict["role"]),
                    content=[TextContent(text=msg_dict["text"])],
                    created_at=msg_dict["created_at"], updated_at=msg_dict["created_at"],
                    created_by_id=actor.id, last_updated_by_id=actor.id,
                )
                message_tuples.append((message, metadata))
            return message_tuples
        except Exception as e:
            logger.error(f"Failed to search messages with Turbopuffer, falling back to SQL: {e}")
            # 失败回落到 SQL（self-healing）
    # ② SQL 回退（local-dev / TPUF 关）
    messages = await self.list_messages(
        agent_id=agent_id, actor=actor, query_text=query_text, roles=roles,
        limit=limit, ascending=False,
    )
    combined_messages = self._combine_assistant_tool_messages(messages)   # 把 assistant + tool 配对
    message_tuples = [(m, {"search_mode": "sql", "combined_score": None}) for m in combined_messages]
    return message_tuples
```

**中文解读**：recall 检索是 `conversation_search` tool 的后端。TPUF 启用时走向量/FTS/混合检索（`TurbopufferClient.query_messages_by_agent_id`，自动生成 embedding），TPUF 异常时自动回落到 `list_messages` SQL 查询。`_combine_assistant_tool_messages`（`message_manager.py:229-...`）把 `assistant(tool_call) + tool(return)` 两两配对成一个语义单元，避免 LLM 看到"有调用没结果"。

### 4.3 Recall 内存压力查询（`MessageManager.size_async`，`message_manager.py:854-866`）

```python
@enforce_types
@trace_method
async def size_async(self, actor: PydanticUser, role: Optional[MessageRole]=None, agent_id: Optional[str]=None) -> int:
    """Get the total count of messages with optional filters."""
    async with db_registry.async_session() as session:
        return await MessageModel.size_async(db_session=session, actor=actor, role=role, agent_id=agent_id)
```

**中文解读**：`size_async` 给 system prompt 渲染 `<memory_metadata>` 用——告诉 LLM "recall 里有 N 条历史消息、archival 里有 M 条记忆"（`PromptGenerator.compile_memory_metadata_block`，见下）。

### 4.4 System Prompt 注入（`PromptGenerator.get_system_message_from_compiled_memory`，`prompt_generator.py:106-177`）

```python
@trace_method
@staticmethod
def get_system_message_from_compiled_memory(
    system_prompt: str, memory_with_sources: str, agent_id: str,
    in_context_memory_last_edit: datetime, timezone: str,
    user_defined_variables: Optional[dict]=None, append_icm_if_missing: bool=True,
    template_format: Literal["f-string","mustache"]="f-string",
    previous_message_count: int=0, archival_memory_size: int=0,
    archive_tags: Optional[List[str]]=None, conversation_id: str="default",
) -> str:
    """把 ICM（in-context memory = core memory）字符串 + <memory_metadata> 注入 system prompt"""
    variables = {}
    memory_metadata_string = PromptGenerator.compile_memory_metadata_block(   # ← 写死结构
        memory_edit_timestamp=in_context_memory_last_edit, agent_id=agent_id,
        conversation_id=conversation_id, previous_message_count=previous_message_count,
        archival_memory_size=archival_memory_size, timezone=timezone, archive_tags=archive_tags,
    )
    full_memory_string = memory_with_sources + "\n\n" + memory_metadata_string
    variables[IN_CONTEXT_MEMORY_KEYWORD] = full_memory_string
    memory_variable_string = "{" + IN_CONTEXT_MEMORY_KEYWORD + "}"
    if append_icm_if_missing and memory_variable_string not in system_prompt:
        system_prompt += "\n\n" + memory_variable_string                  # 老 prompt 没 {CORE_MEMORY} 占位时自动追加
    try:
        formatted_prompt = system_prompt.replace(memory_variable_string, full_memory_string) if not user_defined_variables \
            else PromptGenerator.safe_format(system_prompt, variables)
    except Exception as e:
        raise ValueError(f"Failed to format system prompt - {str(e)} ...")
    return formatted_prompt
```

`compile_memory_metadata_block` 的输出长这样（`prompt_generator.py:25-89`）：

```
<memory_metadata>
- AGENT_ID: agent-...
- CONVERSATION_ID: default
- System prompt last recompiled: 2026-06-04 09:00 AM PST
- 42 previous messages between you and the user are stored in recall memory
- 156 total memories you created are stored in archival memory (use tools to access them)
- Available archival memory tags: project_x, meeting_notes, research
</memory_metadata>
```

**中文解读**：这是 Letta 把"记忆可观测性"塞进 LLM 视野的关键设计——LLM 在 system prompt 顶部直接看到"我有 N 条 recall、M 条 archival"，于是知道该不该去主动查；不需要 LLM 自己记住有没有旧消息。

---

## 5. 反思 / Compaction 实现

### 5.1 入口：`Agent.summarize_messages_inplace`（`agent.py:1107-1187`）

```python
def summarize_messages_inplace(self):
    """检测到上下文超限 / memory pressure 时把 in-context 消息的"前段"压缩成一个 summary message"""
    in_context_messages = self.agent_manager.get_in_context_messages(agent_id=self.agent_state.id, actor=self.user)
    in_context_messages_openai = Message.to_openai_dicts_from_list(in_context_messages)
    in_context_messages_openai_no_system = in_context_messages_openai[1:]        # 去掉 system
    token_counts = get_token_counts_for_messages(in_context_messages)
    if in_context_messages_openai[0]["role"] != "system":
        raise RuntimeError(f"in_context_messages_openai[0] should be system ...")
    if len(in_context_messages_openai_no_system) == 0:
        raise ContextWindowExceededError("Not enough messages to compress for summarization", ...)
    # ① 计算 cutoff：找到"前面 N 条消息"超过 token 限制的位置
    cutoff = calculate_summarizer_cutoff(in_context_messages=in_context_messages, token_counts=token_counts, logger=logger)
    message_sequence_to_summarize = in_context_messages[1:cutoff]                 # 不动 system message
    # ② 调 LLM 压缩
    summary = summarize_messages(
        agent_state=self.agent_state, message_sequence_to_summarize=message_sequence_to_summarize, actor=self.user,
    )
    # ③ 拼装成"summary 假消息"（带统计元数据）
    all_time_message_count = self.message_manager.size(agent_id=self.agent_state.id, actor=self.user)
    remaining_message_count = 1 + len(in_context_messages) - cutoff
    hidden_message_count = all_time_message_count - remaining_message_count
    summary_message = package_summarize_message(summary, summary_message_count, hidden_message_count, all_time_message_count, self.agent_state.timezone)
    # ④ 从 in_context 删掉被压缩的消息，把 summary 假消息 prepend 到 system 之后
    prior_len = len(in_context_messages_openai)
    self.agent_state = self.agent_manager.trim_older_in_context_messages(num=cutoff, agent_id=self.agent_state.id, actor=self.user)
    self.agent_state = self.agent_manager.prepend_to_in_context_messages(
        messages=[Message.dict_to_message(agent_id=..., model=..., openai_message_dict={"role":"user","content":summary_message})],
        agent_id=self.agent_state.id, actor=self.user,
    )
    # ⑤ 复位 memory pressure 告警标记
    self.agent_alerted_about_memory_pressure = False
    curr_in_context_messages = self.agent_manager.get_in_context_messages(agent_id=self.agent_state.id, actor=self.user)
    current_token_count = sum(get_token_counts_for_messages(curr_in_context_messages))
    log_event(name="summarization", attributes={"prior_length":prior_len, "current_length":len(curr_in_context_messages),
                                                 "prior_token_count":sum(token_counts), "current_token_count":current_token_count,
                                                 "context_window_limit":self.agent_state.llm_config.context_window})
```

**中文解读**：`summarize_messages_inplace` 是 Letta 唯一的同步反思入口，触发条件有两条：
1. 显式：`Agent.inner_step` catch 到 `is_context_overflow_error(e)`，自动 `self.summarize_messages_inplace()` 后重试；
2. 隐式：`_get_ai_reply` 检测到 `response.usage.total_tokens > llm_config.context_window`，同样调 `summarize_messages_inplace()`。

关键技巧：**被压缩的消息不删**（`Message` 表里还在），只是从 `agents.message_ids` 列表中 `trim_older_in_context_messages(num=cutoff)`，并 prepend 一条伪造的"summary user message"，其文本形如 "The following is a summary of the previous 12 messages between you and the user: ..."。下一次 `get_in_context_messages` 拿到的就是 `system + summary_fake_msg + 剩余 N 条`——总 token 立刻降下来。

### 5.2 Trim/Prepend 原语（`AgentManager`，`agent_manager.py:1627-1667`）

```python
@enforce_types
@trace_method
def trim_older_in_context_messages(self, num: int, agent_id: str, actor: PydanticUser) -> PydanticAgentState:
    """从 in-context 消息列表中删掉前面 num 条（保留 system message[0]）"""
    message_ids = self.get_agent_by_id(agent_id=agent_id, actor=actor).message_ids
    new_messages = [message_ids[0], *message_ids[num:]]               # 0 是 system，永远保留
    return self.set_in_context_messages(agent_id=agent_id, message_ids=new_messages, actor=actor)

@enforce_types
@trace_method
def trim_all_in_context_messages_except_system(self, agent_id: str, actor: PydanticUser) -> PydanticAgentState:
    """把 in-context 只留 system message（一次清空，等下次 tool 返回再补回）"""
    message_ids = self.get_agent_by_id(agent_id=agent_id, actor=actor).message_ids
    new_messages = [message_ids[0]]                                  # 只剩 system
    return self.set_in_context_messages(agent_id=agent_id, message_ids=new_messages, actor=actor)

@enforce_types
@trace_method
def prepend_to_in_context_messages(self, messages: List[PydanticMessage], agent_id: str, actor: PydanticUser) -> PydanticAgentState:
    """在 system 之后（index=1）插入新消息（典型用法：插入 summary 假消息）"""
    message_ids = self.get_agent_by_id(agent_id=agent_id, actor=actor).message_ids
    new_messages = self.message_manager.create_many_messages(messages, actor=actor)  # 写库
    message_ids = [message_ids[0]] + [m.id for m in new_messages] + message_ids[1:]  # 注意插入位置
    return self.set_in_context_messages(agent_id=agent_id, message_ids=message_ids, actor=actor)

@enforce_types
@trace_method
def append_to_in_context_messages(self, messages: List[PydanticMessage], agent_id: str, actor: PydanticUser) -> PydanticAgentState:
    """把消息追加到 in-context 尾部（普通 step 的常规路径）"""
    messages = self.message_manager.create_many_messages(messages, actor=actor)       # 写库
    message_ids = self.get_agent_by_id(agent_id=agent_id, actor=actor).message_ids or []
    message_ids += [m.id for m in messages]
    return self.set_in_context_messages(agent_id=agent_id, message_ids=message_ids, actor=actor)
```

**中文解读**：四个原语构成了"compaction 即指针操作"的极简实现——`messages` 表只 append-only，`agents.message_ids` 列表才是真正的"当前窗口"。压缩 = `trim_older + prepend(summary_fake)`；清空 = `trim_all_in_context_messages_except_system`（`message_buffer_autoclear=True` 时启用，节省 token）。

### 5.3 新版 `Summarizer`（`letta/services/summarizer/summarizer.py:36-100`）

```python
class Summarizer:
    """
    Handles summarization or trimming of conversation messages based on
    the specified SummarizationMode. For now, we demonstrate a simple
    static buffer approach but leave room for more advanced strategies.
    """
    def __init__(self, mode: SummarizationMode,
                 summarizer_agent: Optional[Union[EphemeralSummaryAgent, "VoiceSleeptimeAgent"]]=None,
                 message_buffer_limit: int=10, message_buffer_min: int=3,
                 partial_evict_summarizer_percentage: float=0.30,
                 agent_manager: Optional[AgentManager]=None,
                 message_manager: Optional[MessageManager]=None,
                 actor: Optional[User]=None, agent_id: Optional[str]=None,
                 run_id: Optional[str]=None, step_id: Optional[str]=None):
        self.mode = mode
        self.message_buffer_limit = message_buffer_limit
        self.message_buffer_min = message_buffer_min
        self.summarizer_agent = summarizer_agent
        self.partial_evict_summarizer_percentage = partial_evict_summarizer_percentage
        ...
    @trace_method
    async def summarize(self, in_context_messages: List[Message], new_letta_messages: List[Message],
                        force: bool=False, clear: bool=False,
                        run_id: Optional[str]=None, step_id: Optional[str]=None) -> Tuple[List[Message], bool]:
        """根据 mode 压缩或裁剪 in_context_messages，返回 (updated_messages, summary_message_created)"""
        ...
```

**中文解读**：v1 体系的反思是模块化的 `Summarizer` 类，支持 `SummarizationMode`（静态 buffer / partial evict / 全量压缩）以及一个独立的 `summarizer_agent`（通常是 `EphemeralSummaryAgent` 或 `VoiceSleeptimeAgent`，都是"后置反思代理"）。`message_buffer_limit=10` / `message_buffer_min=3` / `partial_evict_summarizer_percentage=0.30` 是 v1 的可调超参——比 v0（永远保留最后 50%）更可控。

### 5.4 System Prompt 重建（`AgentManager.rebuild_system_prompt`，`agent_manager.py:1445-1522`）

```python
@enforce_types
@trace_method
def rebuild_system_prompt(self, agent_id: str, actor: PydanticUser, force=False, update_timestamp=True) -> PydanticAgentState:
    """Rebuilds the system message with the latest memory object and any shared memory block updates
    Updates to core memory blocks should trigger a 'rebuild', which itself will create a new message object
    Updates to the memory header should *not* trigger a rebuild, since that will simply flood recall storage with excess messages
    """
    agent_state = self.get_agent_by_id(agent_id=agent_id, actor=actor)
    curr_system_message = self.get_system_message(agent_id=agent_id, actor=actor)
    if curr_system_message is None:
        logger.warning(f"No system message found for agent {agent_state.id} and user {actor}")
        return agent_state
    curr_system_message_openai = curr_system_message.to_openai_dict()
    # 关键：只有当 core memory 字符串变化时才 rebuild（避免 recall 库被 system message 噪声淹没）
    curr_memory_str = agent_state.memory.compile(sources=agent_state.sources, llm_config=agent_state.llm_config)
    if curr_memory_str in curr_system_message_openai["content"] and not force:
        logger.debug(f"Memory hasn't changed for agent id={agent_id} and actor=({actor.id}, {actor.name}), skipping system prompt rebuild")
        return agent_state
    # 否则 prepend 一条新 system message（旧的 system message 不删除，继续躺在 recall 库）
    new_system_message = self.message_manager.create_many_messages([...], actor=actor)
    ...
    return agent_state
```

**中文解读**：`rebuild_system_prompt` 是"core memory 改 → recall 库增 1 条 system message"的钩子。重要细节：只有在 `curr_memory_str` 真的变化时才插入新 system message；如果只是 memory header（archival/recall 统计）变了，就**不**rebuild，避免 recall 库被无意义的 system message 灌爆。

---

## 6. 关键算法总结

### 6.1 记忆分层与触发
| 操作 | 触发方 | 写入 API | 读取方式 |
| --- | --- | --- | --- |
| 改 core memory | LLM 调 `core_memory_*` tool | `BlockManager.update_block` + `rebuild_system_prompt` | `Memory.compile()` 渲染进 system prompt（无需检索） |
| 记 recall | 每个 `inner_step` 末尾 | `MessageManager.create_many_messages` + `append_to_in_context_messages` | 上下文窗口：`get_in_context_messages`；按需查询：`search_messages_async`（TPUF vector/fts/hybrid） |
| 记 archival | LLM 调 `archival_memory_insert` tool | `ArchiveManager.create_passage_in_archive_async`（含 embedding）→ `PassageManager.create_agent_passage_async`（pgvector / TPUF 双写） | LLM 调 `archival_memory_search` tool → `search_messages` / `passage_size` |

### 6.2 压缩 / 反思算法
1. **Token 预算感知**：`summarizer_settings.memory_warning_threshold`（默认 ~70%）触发 user 警告消息；`response.usage.total_tokens > context_window` 触发 `summarize_messages_inplace`。
2. **Cutoff 计算**：`calculate_summarizer_cutoff` 从前往后数消息，直到累计 token 超过阈值，返回索引 `cutoff`。
3. **旧消息保留**：`in_context_messages[1:cutoff]` 被压缩成 summary，但**不删**——`Message` 表只增不减。
4. **Summary 假消息**：`package_summarize_message` 生成 "The following is a summary of the previous N messages between you and the user: ..."，作为 `role=user` 消息 prepend。
5. **指针操作**：`trim_older_in_context_messages(num=cutoff)` 删 `agents.message_ids` 前段；`prepend_to_in_context_messages` 在 `index=1` 插入 summary 假消息。
6. **告警复位**：`summarize_messages_inplace` 末尾把 `agent_alerted_about_memory_pressure = False`，避免重复警告。
7. **Buffer 模式**：`message_buffer_autoclear=True` 的 agent 不走 summary，直接 `trim_all_in_context_messages_except_system`，单步更省 token。

### 6.3 去重 / 维度对齐
- **tag 去重**：`list(set(tags))`（`PassageManager.create_agent_passage_async`），JSON 列 + 联结表保持一致。
- **embedding 维度**：`np.pad(..., (0, MAX_EMBEDDING_DIM - len))` 把所有 embedding 都填充到固定维度（TPUF 时跳过）。
- **null byte**：`text.replace("\x00", "")` 避免 Postgres 报错。
- **file_blocks 去重**：`Memory.validate_file_blocks_no_duplicates`（`schemas_memory.py:82-104`）用 `seen_labels` 集合去重。

### 6.4 向量检索后端可插拔
- `VectorDBProvider` 枚举：`NATIVE`（pgvector） / `TPUF`（Turbopuffer） / `PINECONE`。
- 写入：`ArchiveManager.create_passage_in_archive_async` 根据 `archive.vector_db_provider` 决定是否双写。
- 读取：`MessageManager.search_messages_async` 用 `should_use_tpuf_for_messages()` 决定走 TPUF 还是 SQL；TPUF 异常时自动回退 SQL（self-healing）。

---

## 7. 与 v2.1（Letta v0 / MemGPT 时代）对比要点

> v2.1 = `letta-code` 时代（MemGPT 论文版本）
> 当前 = Letta v1 + sleeptime / git-backed memory 时代

| 维度 | v2.1 (MemGPT) | v1 (当前 main) |
| --- | --- | --- |
| **架构** | 单文件 `Memory` + 显式 `core_memory` / `archival_memory` / `recall_memory` 三个 manager | 三层抽象一致，但 manager 拆得更细：`AgentManager` / `MessageManager` / `PassageManager` / `ArchiveManager` / `BlockManager` |
| **Core Memory 工具** | 固定 `core_memory_append / replace / insert` | 同名工具，支持 git 模式（`system/persona`, `system/human` 等路径化 label） |
| **持久化** | 单一 Postgres + pgvector | **Postgres + 可选 Turbopuffer**（双写 best-effort），向量后端可插拔 |
| **Recall 检索** | `recall_memory_search`（PG FTS / 简单相似度） | `conversation_search` 走 TPUF vector / fts / hybrid 混合（自动 embedding），失败回退 SQL |
| **Archival 检索** | 简单 pgvector cosine | 同上 + TPUF 加速 + tag 联结表 `passage_tag` 支持高效 `WHERE tag=?` |
| **压缩** | 单一 `summarize_messages` 函数 + 静态 `SUMMARIZER_CHAINS` 触发 | `Summarizer` 类 + 多种 `SummarizationMode` + `message_buffer_limit / min` 可调；`EphemeralSummaryAgent` 独立反思代理 |
| **Sub-agent** | `MultiAgent` + 主-子 `send_message` | 同名 + `sleeptime_agent`（后台反思）+ 多 agent group（`GroupManager`） |
| **Memory 渲染** | 单一 `Memory.compile()` 字符串 | `_render_memory_blocks_standard / line_numbered / git` 三种渲染器，按 agent_type 切换 |
| **观测性** | 日志为主 | OpenTelemetry 全面集成（`log_event`, `trace_method`），`ContextWindowOverview` 详细 token 拆解 |
| **API 入口** | FastAPI REST | FastAPI REST + SSE 流式（`StreamingRefreshCLIInterface`）+ 异步 SQLAlchemy 全面 async 化 |
| **数据去重** | 无 | passage `list(set(tags))`；embedding `np.pad`；null byte 清洗；file_blocks 去重 |
| **错误恢复** | try/except 简单重试 | `summarize_messages_inplace` 自动重试最多 `max_summarizer_retries` 次（默认 3）；context overflow 自动触发 |

### v1 的主要演进
1. **向量后端解耦**——`VectorDBProvider` + 双写 + 自动回退，让用户可以选 pgvector 也能选 Turbopuffer。
2. **反思代理化**——`EphemeralSummaryAgent` / `VoiceSleeptimeAgent` / `SleeptimeAgent` 都是"独立 agent 进程跑反思"，与主 agent 解耦。
3. **Git-backed memory**——`git_enabled=True` 时 block label 变路径，core memory 渲染成嵌套 XML，可被外部 git 工具直接编辑。
4. **观测性大幅增强**——`ContextWindowOverview` 把 system / core / summary / messages / function defs 的 token 数全部量化，配合 OTel 事件可以画 dashboard。
5. **pointer-only compaction**——把"压缩"从"删旧消息"变成"调整 `agents.message_ids` 指针"，recall 库保持 append-only，便于审计和回滚。

---

## 8. 引用（GitHub 文件路径 + 行号）

> 所有行号基于 `https://raw.githubusercontent.com/letta-ai/letta/main/...` 抓取的 2026-06-04 版本。
> Commit SHA：本调研未固定到具体 commit，但 main 分支 HEAD 文件 hash 可通过 `https://api.github.com/repos/letta-ai/letta/commits/main` 查到。

| 主题 | 文件 | 行号 |
| --- | --- | --- |
| `BaseAgent` / `Agent` 类 | `letta/agent.py` | 79–175 |
| `update_memory_if_changed` | `letta/agent.py` | 200–234 |
| `_get_ai_reply`（含 retry + force_tool_call） | `letta/agent.py` | 300–442 |
| `_handle_ai_response`（tool 执行 + error path） | `letta/agent.py` | 445–750 |
| `Agent.step`（外层 chain loop） | `letta/agent.py` | 752–855 |
| `Agent.inner_step`（单步 + step 落库） | `letta/agent.py` | 857–1072 |
| `summarize_messages_inplace` | `letta/agent.py` | 1107–1187 |
| `get_context_window` / `_async`（token 拆解） | `letta/agent.py` | 1204–1399 |
| `ContextWindowOverview` / `Memory` schema | `letta/schemas/memory.py` | 23–65 / 68–203 |
| `compile_memory_metadata_block` | `letta/prompts/prompt_generator.py` | 25–89 |
| `get_system_message_from_compiled_memory` | `letta/prompts/prompt_generator.py` | 106–177 |
| `AgentManager` 构造 + tool resolve | `letta/services/agent_manager.py` | 116–209 |
| `append_to_in_context_messages` / `trim_older_in_context_messages` | `letta/services/agent_manager.py` | 1627–1667 |
| `rebuild_system_prompt` | `letta/services/agent_manager.py` | 1445–1522 |
| `passage_size_async` / `get_agent_archive_ids_async` | `letta/services/agent_manager.py` | 2674–2725 / 1288–1297 |
| `search_messages_async`（TPUF + SQL 回退） | `letta/services/message_manager.py` | 1142–1260 |
| `_combine_assistant_tool_messages` | `letta/services/message_manager.py` | 229–(后续行) |
| `size_async` | `letta/services/message_manager.py` | 854–866 |
| `get_messages_by_ids_async` + `backfill_missing_tool_call_ids` | `letta/services/message_manager.py` | 30–119 / 367–396 |
| `ArchiveManager.create_archive_async` | `letta/services/archive_manager.py` | 29–54 |
| `ArchiveManager.create_passage_in_archive_async`（含双写 TPUF） | `letta/services/archive_manager.py` | 284–372 |
| `PassageManager.create_agent_passage_async`（tag 去重 + dim padding） | `letta/services/passage_manager.py` | 134–195 |
| `PassageManager._create_tags_for_passage`（junction table） | `letta/services/passage_manager.py` | 49–85 |
| `Summarizer` 类 | `letta/services/summarizer/summarizer.py` | 36–100 |
| `LLMClient.send_llm_request` | `letta/llm_api/llm_client.py` | （同 main 分支，未直接抓取） |

> **可重现性**：上述所有代码片段都从 `https://raw.githubusercontent.com/letta-ai/letta/main/...` 抓取，可重复验证。

---

## 附：核心发现速览

1. **三层记忆模型 = 三种 Manager + 三张表**——`Block`（core，LRW）/ `Message`（recall，append-only）/ `ArchivalPassage`（archival，向量）。
2. **Agent Loop = `step` 套 `inner_step`**——单步 = 同步 core memory → 拼消息 → 调 LLM → 执行 tool → 写 step 日志 + 写 message_ids；外层用 `request_heartbeat` / `function_failed` / `token_warning` 决定是否继续。
3. **压缩 = 指针操作**——`agents.message_ids` 是"当前上下文窗口"的真值，`trim_older + prepend(summary_fake)` 即可压下 token，旧消息永远不删。
4. **向量后端可插拔**——`VectorDBProvider.NATIVE / TPUF / PINECONE`，写时双写，读时自动 fallback，**best-effort 一致性**。
5. **观测性内嵌**——`<memory_metadata>` 块直接进 system prompt，让 LLM 知道 recall/archival 的大小，避免 LLM 盲目调用检索 tool。
6. **反思代理独立**——`EphemeralSummaryAgent` / `SleeptimeAgent` 是"另一个 agent 跑压缩 / 反思"，与主 agent 解耦。
7. **Git-backed memory 是 v1 的新方向**——block label 路径化（`system/persona`），core memory 可被外部 git 工具直接编辑。
8. **OpenTelemetry 深度集成**——`trace_method` / `log_event` 装饰器把每次 tool call、memory pressure、summarization 都上报到 OTel，可观测性远超 v0。
