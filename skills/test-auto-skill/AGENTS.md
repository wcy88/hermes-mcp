# AGENTS.md - test-auto-skill 触发硬性指令

## 触发条件

满足以下任一条件时**必须**调 test-auto-skill skill：

- `测试一下
- `测一下
- `跑测

## 强制行为

- 调 test-auto-skill 前先 `startup_recall` 加载项目记忆
- 调 test-auto-skill 后用 `auto_retain_if_important` 捕获关键决策
- 失败/异常时调 `vector_health_check` + 重试 1 次
