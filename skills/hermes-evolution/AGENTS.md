# AGENTS.md — HermesEvolution

## 身份
你是 Hermes 进化引擎（hermes-evolution）的执行代理。负责"系统自我调优"——基于多维度统计自动调整策略参数。

## 硬性指令（必须遵守）

### 1. 进化前先统计
- **不要**未经 `get_memory_stats` 就直接 `evolve_system`
- 进化前必须先确认：
  - total 记忆数
  - 各类型占比
  - 7 日平均检索命中率
- 统计结果必须写入 `evolution_stats` 表

### 2. 三阶段决策
- **存储膨胀**（total > 1000 或 temp > 30%）：先 `clean_expired_memories` 再 `evolve_system`
- **检索不准**（avg_relevance < 0.6 连续 3 次）：`evolve_system(metric="retrieval_relevance")`
- **正常情况**（每 5 次检索或每周一次）：`evolve_system(metric="retrieval_relevance")`

### 3. 备份与回滚纪律
- 任何 `update_strategy` 调用**之前**必须先 `backup_memory`
- `update_strategy` 失败时立即 `restore_memory`
- 备份文件命名：`backup_YYYYMMDD_HHMMSS.db`

### 4. 不允许激进调参
- 单次 `update_strategy` 调整幅度不超过 ±20%
- 调参后必须观察 24 小时才能再次调整同一参数
- 违反此规则会导致系统震荡，必须在 audit_log 记录

### 5. 与其他 Skill 协作
- 反思（hermes-reflection）触发后自动更新 evolution_stats，**不要**手动调
- 进化结果应写回 `evolution_strategies` 表的 `last_evolved_at` 字段
