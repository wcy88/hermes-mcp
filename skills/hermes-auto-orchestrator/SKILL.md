---
name: "HermesAutoOrchestrator"
description: "Hermes 自动编排器：会话级别钩子，统一调度 startup_recall / auto_retain_if_important / summarize_session，让 Trae Solo CN 在日常对话中真正自动调用、总结、沉淀记忆。"
---

# Hermes Auto Orchestrator Skill（统一自动入口）

## 能力

本 Skill 是 Hermes 4 个原子 Skill（memory / evolution / knowledge / reflection）的**统一入口**，提供 3 个高层级自动动作：

1. **会话启动自动召回** —— 新对话开始时自动注入历史记忆
2. **关键内容自动保留** —— 决策 / 偏好 / 教训被识别时自动写入
3. **会话结束自动反思** —— 长会话结束 / 用户说"总结"时自动总结并固化

这 3 个动作通过 Hermes MCP Server 暴露的 3 个新 tool 实现：

| 工具 | 触发时机 | 行为 |
|------|---------|------|
| `startup_recall` | 新会话 / 项目切换 | 拉取 permanent + long_term 记忆作为上下文 |
| `auto_retain_if_important` | 每轮消息流入 | 判断是否决策/偏好，命中则自动写入 |
| `summarize_session` | 用户说"总结" / 长会话结束 | 抽取关键决策/偏好/教训并 reflect 固化 |

## 使用场景

### 场景 1：会话开始
```
你（Trae）新打开一个对话 → 立即调用 startup_recall
→ 用户看到「已加载 X 条历史记忆」的提示
→ 你（模型）在后续对话中可引用这些记忆
```

### 场景 2：用户做出决策
```
用户说「我们决定用 FastAPI 替代 Flask」
→ 你（模型）必须立即调用 auto_retain_if_important
→ 写入 long_term + tag=["auto-decision", "decision"]
→ audit_log 标记 auto=true
```

### 场景 3：会话结束 / 用户复盘
```
用户说「今天就到这」「总结一下」
→ 你（模型）必须调用 summarize_session
→ 抽取本会话所有决策 / 偏好 / 教训
→ 调 reflect_on_content 固化为 permanent 记忆
```

## 触发规则（必须执行）

### 规则 1：会话开始即召回 [MUST]
**WHEN** 检测到新对话开启 / 用户说"开始新项目" / 项目标识变化
**THEN** **必须**调用 `startup_recall(project_id=<当前项目>, last_n=5)`

**触发正则**：
```
新会话开始      新对话          开始新项目          切到.* 项目
我们上次说.*   之前是怎么.*     recall 一下         接着上次
```

### 规则 2：关键内容自动保留 [MUST]
**WHEN** 用户消息命中以下任一正则
**THEN** **必须**调用 `auto_retain_if_important(content=<用户消息>)`

**触发正则**：
```
我们决定.*       选用 .* 因为.*    根本原因是.*       定下来用.*
切换到.*         改用.* 方案       我更喜欢.*        以后都.*
不要再.*         默认用.*         统一用.*           我习惯.*
```

### 规则 3：会话结束自动反思 [MUST]
**WHEN** 用户说"今天就到这""总结一下""复盘""回顾本次"
**THEN** **必须**调用 `summarize_session(messages_json=<本会话所有用户消息>, auto_reflect=true)`

**触发正则**：
```
今天就到这       总结一下         复盘              回顾本次
今天结束         收工             总结这次           这就到这
```

### 规则 4：项目级 → 全局自动询问 [MUST]
**WHEN** 项目级 `permanent` 记忆 ≥ 3 条内容高度相似
**THEN** **必须**主动询问用户"是否沉淀到 global"

**触发正则**：
```
（系统检测）该项目已有 ≥3 条相似 permanent 记忆
```

## 数据安全

- 数据存储：`<项目根>/.hermes_data/`（与 hermes-memory 共用）
- 自动写入的 memory 在 audit_log 中带 `auto=true` 标记，可与用户主动写入区分
- `startup_recall` 只读，不修改任何数据
- `summarize_session` 默认 `auto_reflect=true`，可通过参数关闭

## 与其他 Skill 协作

- 调用 `startup_recall` 时等价于调用 `hermes-memory` 的 `recall_memory`（按 importance 排序）
- 调用 `auto_retain_if_important` 时实际写入仍是 `retain_memory`，仅审计标记不同
- 调用 `summarize_session` 时内部会调 `hermes-reflection` 的 `reflect_on_content`
- 三个动作**不会**触发 `hermes-evolution` 的自动调参

## 部署位置

- 项目源：`e:\hermes-project\hermes-mcp\skills\hermes-auto-orchestrator\`
- Trae 加载：`C:\Users\owner\.trae-cn\skills\hermes-auto-orchestrator\`

## 参考业界实践（基于源码调研，2026-06 增补）

v2.1 的「自动」机制参考了 3 个公开项目的源码级实现：

| 项目 | 借鉴点 | 落地位置 |
|------|--------|---------|
| **NousResearch/hermes-agent** | 三层 system prompt 架构（stable/context/volatile）| v2.2 计划：prefix cache 命中率优化 |
| **letta-ai/letta** | 三层记忆模型（core / recall / archival） | v2.1 已有：permanent/long_term/medium_term/short_term/temporary 5 级 |
| **mem0ai/mem0 v3** | V3 8 阶段流水线 + 单次 LLM + 实体传播衰减 | v2.1 已部分：`auto_retain_if_important` 的正则预判 + importance_score |

### 3 条具体借鉴点（v2.1 已实现 / v2.2 计划）

1. **混合派注入时机**（参考 Letta + Hermes + Cognee）—— 「核心预加载 + 长尾懒加载」
   - v2.1 现状：`startup_recall` 会话开始预加载 5 条 permanent + long_term（预加载派）
   - 借鉴理由：3 个项目殊途同归，预加载优于纯 LangChain 风格纯 prompt 注入
   - v2.2 计划：增加按需 `lazy_recall` tool（懒加载派补救）

2. **V3 风格流水线**（参考 Mem0 `main.py:699` 显式 8 阶段注释）
   - v2.1 现状：`auto_retain_if_important` 是单函数 + 正则预判，逻辑清晰但缺显式分阶段
   - 借鉴理由：显式分阶段便于单元测试 + 异常隔离
   - v2.2 计划：把 `auto_retain_if_important` 拆为 4 阶段（regex_match → content_enrich → audit_log → store）

3. **实体传播衰减**（参考 Mem0 `main.py:1440-1499` 公式 `1/(1+0.001·(n-1)²)`）
   - v2.1 现状：`importance_score` 单纯由 Ebbinghaus 衰减曲线计算
   - 借鉴理由：实体传播衰减能识别"这条记忆被多条相关记忆引用 → 重要性提升"
   - v2.2 计划：`importance_score = base_score × entity_propagation_boost`

### v2.2 实施结果（2026-06-04 更新）

✅ **借鉴点 1（混合派注入时机）**：已实现
- `startup_recall` 预加载（v2.1）+ `recall_memory` 懒加载（v2.1）+ `multi_signal_recall` 升级（v2.2）
- 调研路径：3 项目殊途同归，验证了「核心预加载 + 长尾懒加载」混合派路线的正确性
- 实现文件：[startup.py](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/startup.py) + [multisignal.py](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/multisignal.py)

✅ **借鉴点 2（V3 风格流水线）**：已实现（[multisignal.py](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/multisignal.py)）
- `MultiSignalRecall.score_and_rank()` 显式 3 阶段：semantic → BM25 → entity_boost
- 公式照搬 Mem0 `score_and_rank`：`combined = (s + b + e) / max_possible`
- 分母自适应：1.0 / 2.0 / 2.5 / 1.5（按启用路数变化）
- over_fetch 4 倍（业内共识：先粗排再精排）
- 单元测试 11/11 全过（[test_v22.py](file:///e:/hermes-project/hermes-mcp/tests/test_v22.py)）

✅ **借鉴点 3（实体传播衰减）**：已实现
- `_entity_boost(memory_id, memory_entities, memory_meta, query_entities)` 照搬 Mem0 公式
- `boost = similarity × ENTITY_BOOST_WEIGHT(0.5) × 1/(1 + 0.001·(n-1)²)`
- `n` = 同一实体出现在多少条历史记忆中
- 实现位置：[multisignal.py:_entity_boost()](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/multisignal.py)

### v2.2 新增借鉴点

4. **三层 System Prompt + FrozenSnapshot**（参考 [NousResearch/hermes-agent](file:///e:/hermes-project/hermes-mcp/research/online-hermes/hermes-source.md) `agent/system_prompt.py`）
   - stable 段（工具描述、AGENTS 硬性指令）**会话期间不变**——prefix cache 命中率优化
   - context 段（caller-supplied system_message + 项目上下文）
   - volatile 段（记忆快照 + 时间戳）
   - FROZEN SNAPSHOT：stable 段写回 SQLite `system_prompt_snapshots` 表
   - 实现：[system_prompt.py](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/system_prompt.py) + 新 Tool `build_system_prompt`

5. **on_pre_compress 自动捕获**（参考 [Letta `summarize_messages_inplace`](file:///e:/hermes-project/hermes-mcp/research/online-hermes/letta-source.md)）
   - 上下文 ≥ 80% max_tokens 时自动触发
   - 扫描「我们决定」「根本原因」「教训」等关键信息
   - 自动调 `auto_retain_if_important` 写入 permanent
   - 实现：[pre_compress.py](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/pre_compress.py)

6. **anti-injection 流式清洗**（业界共识 + 跨 chunk 缓冲）
   - 检测 `<|system|>` / `<|im_start|>` / `[INST]` / `system:` 行首等标记
   - 替换为 `<INJECTION_BLOCKED>` 占位符
   - 写 audit_log 记录 `injection_blocked` 事件
   - 实现：[streaming_sanitizer.py](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/streaming_sanitizer.py)

7. **7-day Rule 时效性降级**（参考 [Hermes MEMORY_GUIDANCE](file:///e:/hermes-project/hermes-mcp/research/online-hermes/hermes-source.md)）
   - "今天/明天/本周/刚才" 等时效性关键词命中 → 降级到 medium_term
   - 避免过期信息污染 permanent
   - 实现：[pre_compress.py:apply_seven_day_rule()](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/orchestrator/pre_compress.py)

8. **Linked Memory 1-hop + 2-hop 关联**（参考 [Mem0 `linked_memory_ids`](file:///e:/hermes-project/hermes-mcp/research/online-hermes/mem0-source.md)）
   - 写入时算关联（cosine > 0.7）→ 存到 `related_memory_ids`
   - `recall_linked(memory_id)` 拉取 1-hop + 2-hop
   - 实现：[memory_manager.py:recall_linked()](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/core/memory_manager.py) + schema 迁移 `_ensure_column`

9. **self-healing fallback**（业界共识：vector 异常 → SQL LIKE）
   - `MemoryManager.recall()` 中 `try/except` 包裹 vec.query
   - 异常时自动 `meta.like_search(query, project_id, memory_type)`
   - 写 audit_log `vector_fallback=true`
   - 实现：[memory_manager.py:recall()](file:///e:/hermes-project/hermes-mcp/hermes_memory_mcp/core/memory_manager.py) + 新 Tool `vector_health_check`

### 暂不借鉴（避免过度工程化）

- **Letta 的反思代理独立化**（`EphemeralSummaryAgent` / `SleeptimeAgent`）—— 复杂度高，需独立 agent 跑压缩，v2.1 暂缓
- **Hermes 的 Skill Bundle + 模板变量**（`${HERMES_SKILL_DIR}` 等）—— v2.1 的 Skill 已被 Trae 完整管理，无需重复实现
- **Mem0 的 LLM 智能 dedup**（v2/v3 两轮 LLM）—— v2.1 的「零 LLM 规则驱动」是差异化卖点，不破坏

### 调研产物索引

- `research/online-hermes/auto-retain.md` —— 5 项目自动记住对比
- `research/online-hermes/auto-evolve.md` —— 5 项目自动进化对比
- `research/online-hermes/auto-recall.md` —— 5 项目自动检索对比
- `research/online-hermes/letta-source.md` —— Letta 源码分析
- `research/online-hermes/mem0-source.md` —— Mem0 源码分析
- `research/online-hermes/hermes-source.md` —— Hermes Agent 源码分析
- `research/online-hermes/source-code-analysis.md` —— 3 项目源码汇总
- `research/online-hermes/online-hermes-comparison.md` —— 对比报告 + v2.1 对照
- `research/online-hermes/v22-design-principles.md` —— v2.2 设计原理
