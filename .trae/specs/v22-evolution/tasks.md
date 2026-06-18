# Tasks

- [ ] Task 1: P0-1 多信号融合检索
  - [ ] SubTask 1.1: 新建 `hermes_memory_mcp/orchestrator/multisignal.py`
    - `MultiSignalRecall.score_and_rank(query, candidates)` —— 照搬 Mem0 公式
    - `_bm25_score(query, text)` —— BM25 子函数
    - `_entity_boost(memory_id)` —— 实体加权
  - [ ] SubTask 1.2: 修改 `MemoryManager.recall()` 接入 3 路融合
  - [ ] SubTask 1.3: e2e 用例：3 路融合后 avg_relevance ≥ 0.75
  - [ ] SubTask 1.4: 注册 `multi_signal_recall` MCP Tool

- [ ] Task 2: P0-2 三层 System Prompt
  - [ ] SubTask 2.1: 新建 `hermes_memory_mcp/orchestrator/system_prompt.py`
    - `SystemPromptBuilder.build_stable()` / `build_context()` / `build_volatile()`
    - `FrozenSnapshot` 持久化到 `system_prompt_snapshots` 表
  - [ ] SubTask 2.2: 修改 `startup_recall` 输出含 3 段
  - [ ] SubTask 2.3: e2e 用例：3 段拼接 + 同一会话 stable 段不变
  - [ ] SubTask 2.4: 注册 `build_system_prompt` MCP Tool

- [ ] Task 3: P0-3 on_pre_compress + anti-injection
  - [ ] SubTask 3.1: 新建 `hermes_memory_mcp/orchestrator/pre_compress.py`
    - `PreCompressHook.trigger(context_window, threshold=0.8)`
  - [ ] SubTask 3.2: 新建 `hermes_memory_mcp/orchestrator/streaming_sanitizer.py`
    - 清洗 `<|system|>` / `<|im_start|>` / `system:` 标记
  - [ ] SubTask 3.3: 修改 `MemoryManager.retain()` 加 7-day rule
  - [ ] SubTask 3.4: e2e 用例：压缩前捕获决策 / injection 清洗

- [ ] Task 4: P1-4 Linked Memory
  - [ ] SubTask 4.1: 修改 `metadata_store.py` schema，加 `related_memory_ids TEXT`
  - [ ] SubTask 4.2: 修改 `MemoryManager.retain()` 写入时算关联
  - [ ] SubTask 4.3: 新建 `recall_linked(memory_id)` 工具
  - [ ] SubTask 4.4: e2e 用例：写入自动关联 + recall_linked 拉取

- [ ] Task 5: P1-5 self-healing fallback
  - [ ] SubTask 5.1: 修改 `vector_store.py`，ChromaDB 异常时 fallback
  - [ ] SubTask 5.2: 新建 `vector_health_check()` 工具
  - [ ] SubTask 5.3: 修改 `MemoryManager.recall()` 末尾加自愈
  - [ ] SubTask 5.4: e2e 用例：mock ChromaDB 异常 → 自动 SQL 检索

- [ ] Task 6: 部署与回归
  - [ ] SubTask 6.1: 全跑 v2.1 的 23 个 e2e（确保不破坏）
  - [ ] SubTask 6.2: 跑 v2.2 新增的 7+ 个 e2e
  - [ ] SubTask 6.3: 验证 22 个 Tool 注册
  - [ ] SubTask 6.4: 更新 `deployment_report.md` 到 v2.2
  - [ ] SubTask 6.5: 更新 `skills/hermes-auto-orchestrator/SKILL.md` 中 v2.2 借鉴点状态

# Task Dependencies
- Task 2 / 3 / 4 / 5 都依赖 Task 1（先把检索质量搞上来）
- Task 6 依赖所有 P0/P1
- Task 1.1 / 2.1 / 3.1 / 3.2 互相独立，可并行
- SubTask 4.1 schema 迁移必须在所有 retain 调用前完成
