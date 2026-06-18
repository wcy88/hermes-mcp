# Checklist

## P0-1 多信号融合检索
- [ ] `orchestrator/multisignal.py` 实现 Mem0 `score_and_rank` 公式
- [ ] `_bm25_score` / `_entity_boost` 子函数可独立调用
- [ ] `MemoryManager.recall()` 接入 3 路融合
- [ ] e2e: 3 路融合后 avg_relevance ≥ 0.75
- [ ] `multi_signal_recall` MCP Tool 注册成功

## P0-2 三层 System Prompt
- [ ] `orchestrator/system_prompt.py` 实现 3 段 builder
- [ ] `FrozenSnapshot` 持久化到 `system_prompt_snapshots` 表
- [ ] `startup_recall` 输出含 3 段
- [ ] e2e: 同一会话 stable 段字节相同（snapshot 一致）
- [ ] `build_system_prompt` MCP Tool 注册成功

## P0-3 on_pre_compress + anti-injection
- [ ] `orchestrator/pre_compress.py` 阈值 0.8 触发
- [ ] `orchestrator/streaming_sanitizer.py` 清洗 3 类标记
- [ ] `MemoryManager.retain()` 加 7-day rule 降级
- [ ] e2e: 压缩前捕获 3 条决策 / injection 替换占位符 / 时效性降级
- [ ] audit_log 含 `pre_compress_triggered` / `injection_blocked` 事件

## P1-4 Linked Memory
- [ ] `metadata_store.py` schema 加 `related_memory_ids`
- [ ] 迁移逻辑兼容 v2.1 老数据（ALTER TABLE 不破坏）
- [ ] `MemoryManager.retain()` 写入时算关联（cosine > 0.7 视为关联）
- [ ] `recall_linked(memory_id)` 工具返回关联集合
- [ ] e2e: 写入自动关联 ≥ 1 条 + recall_linked 拉取

## P1-5 self-healing fallback
- [ ] `vector_store.py` ChromaDB 异常 → SQL LIKE fallback
- [ ] `vector_health_check()` 返回 {chroma: ok|down, sqlite: ok, mode: normal|fallback}
- [ ] `MemoryManager.recall()` 末尾自愈
- [ ] e2e: mock ChromaDB 抛异常 → 仍能返回结果
- [ ] audit_log 含 `vector_fallback=true` 事件

## 部署与回归
- [ ] v2.1 23 个 e2e 全部维持绿色
- [ ] v2.2 新增 ≥ 7 个 e2e 全部通过
- [ ] 22 个 MCP Tool 注册成功
- [ ] `deployment_report.md` 更新到 v2.2
- [ ] `skills/hermes-auto-orchestrator/SKILL.md` 中 v2.2 借鉴点状态更新为「✅ 已实现」

## 不破坏 v2.1
- [ ] `auto_retain_if_important` / `startup_recall` / `summarize_session` 行为不变
- [ ] `recall_memory` 旧调用方式仍工作（多信号是可选增强）
- [ ] 数据目录 `.hermes_data/` 兼容升级
