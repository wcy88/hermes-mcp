---
name: "HermesEvolution"
description: "本地记忆系统进化引擎。基于多维度统计（检索精度、存储效率、学习频率）自动优化策略参数，支持策略热更新与历史回溯，与 hermes-memory 共用同一 MCP 进程。"
---

# Hermes Evolution Skill（系统进化）

## 能力

1. **evolve_system** —— 执行一次进化。基于 7 日统计自动调整策略参数。
2. **clean_expired_memories** —— 手动清理过期记忆。
3. **get_memory_stats** —— 查看按类型/反思/知识图谱的统计。
4. **update_strategy** —— 热更新策略参数，立即生效。
5. **get_strategy** —— 查看当前策略参数。
6. **backup_memory / restore_memory / list_backups** —— 数据备份与恢复。

## 可用进化指标

| 指标 | 说明 | 目标参数 |
|------|------|----------|
| retrieval_relevance | 7 日平均检索命中率 | retrieval_target |
| storage_efficiency | 低价值记忆占比 | lifecycle_multiplier |
| learning_efficiency | 30 日反思次数 | reflection_interval_hours |

## 触发规则（必须执行）

### 规则 1：定期进化 [MUST]
每完成 5 次检索或每周结束时，**必须**调用 `evolve_system`：
```
请调用 evolve_system
metric: "retrieval_relevance"
target: 0.85
scope: "[当前项目标识]"
```

**触发正则**（命中即调用）：
```
跑一次进化       该调参了        优化一下参数        系统进化一下
每周一次进化     自动调优        该更新策略了         进化系统
```

### 规则 2：存储膨胀时 [MUST]
当 `get_memory_stats` 显示 total > 1000 或 temporary 占比 > 30% 时，**必须**先 `clean_expired_memories` 再 `evolve_system`：
```
请调用 get_memory_stats，project_id: "[项目]"
# 若命中阈值：
请调用 clean_expired_memories，project_id: "[项目]"
请调用 evolve_system，metric: "storage_efficiency"
```

**触发正则**：
```
记忆太多了       存储膨胀       清理过期            先清理再进化
temp.* 太多      占比超过        存储效率
```

### 规则 3：检索效果差时 [MUST]
连续 3 次 recall 返回 `avg_relevance < 0.6` 时，**必须**调用 `evolve_system`：
```
请调用 evolve_system，metric: "retrieval_relevance", target: 0.8
```

**触发正则**：
```
检索不准       召回率低        搜不到东西         召回不足
hits 不行      命中率低        relevance 太低
```

### 规则 4：备份 [MUST]
每次重大变更（大量 retain/clean 后）**必须**调用 `backup_memory`：
```
请调用 backup_memory
```

**触发正则**：
```
备份一下       做个备份        改完存一下         升级前先备份
retain 完了     clean 完了      准备升级
```

### 规则 5：策略调优 [MUST]
如果默认参数不满足需求，**必须**调用 `update_strategy` 热更新：
```
请调用 update_strategy
name: "retrieval_relevance"
params_json: '{"retrieval.kg_depth": 3, "retrieval.similarity_threshold": 0.65}'
```

**触发正则**：
```
调整参数       改一下阈值      把 kg_depth 调到    threshold 改成
调高.* 阈值     调低.* 倍数     改默认参数
```

## 使用示例

**定期进化**：
```
请调用 evolve_system，metric: "retrieval_relevance", target: 0.85
```

**查看系统状态**：
```
请调用 get_memory_stats，project_id: "my-project"
```

**手动备份**：
```
请调用 backup_memory
```

**查看备份列表**：
```
请调用 list_backups
```

## 参数调优建议

| 现象 | 调整 |
|------|------|
| 检索结果噪声多 | 调高 `retrieval.similarity_threshold` 至 0.65~0.75 |
| 检索召回不足 | 调高 `retrieval.kg_depth` 至 3 |
| 临时记忆太多 | 调低 `evolution.lifecycle_multiplier` 至 0.8 |
| 反思频率太低 | 调低 `evolution.reflection_interval_hours` 至 12 |

## 数据安全

- 数据存储：`<项目根>/.hermes_data/`（与 hermes-memory 共用，由 `hermes_memory_mcp/utils/config.py` 中 `BASE_DIR` 决定）
- 进化策略参数存储在 `evolution_strategies` 表，备份文件位于 `BASE_DIR/backups/`
- 备份支持一键回滚（`restore_memory`）
