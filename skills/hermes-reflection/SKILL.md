---
name: "HermesReflection"
description: "本地反思引擎。基于历史记忆进行模式提取、矛盾检测、经验教训生成，反思结果自动固化为永久记忆，零外部 LLM 依赖，纯规则驱动。"
---

# Hermes Reflection Skill（系统反思）

## 能力

1. **reflect_on_content** —— 对内容进行本地反思：模式提取、矛盾检测、教训生成。

## 触发规则（必须执行）

### 规则 1：任务完成后 [MUST]
每完成一个重要任务（编码、调试、重构、设计），**必须**调用 `reflect_on_content`：
```
请调用 reflect_on_content：
content: "[任务过程、遇到的问题、解决方案、关键决策]"
project_id: "[当前项目标识]"
```

**触发正则**（命中即调用）：
```
任务完成         修完了         改好了            这块搞定了
重构完了         bug 修好了      上线完成          这次搞定
复盘一下         反思一下        总结这次
```

### 规则 2：阶段性总结 [MUST]
每完成一个迭代、里程碑、用户复盘请求时，**必须**调用 `reflect_on_content`：
```
请调用 reflect_on_content：
content: "本迭代完成了 XX 功能，关键决策：1) ... 2) ... 教训：..."
project_id: "[当前项目标识]"
```

**触发正则**：
```
迭代结束         里程碑达成      本期总结          复盘这个迭代
阶段回顾         sprint 结束    总结这一阶段      milestone
项目复盘
```

### 规则 3：决策评审 [MUST]
当用户询问"我之前的决定对吗"时，**必须**先 `recall_memory` 拉历史，**再** `reflect_on_content` 综合判断。

**触发正则**：
```
之前的决定对吗    当时为什么.*   这个选型对吗       决策评审
复盘下选型        重新评估       当时怎么想         决策复盘
```

## 反思输出结构

```json
{
  "reflection_id": "ref_xxxxxxxxxxxx",
  "patterns": "关键词(频次); ...",
  "lessons": "经验教训",
  "contradictions": ["潜在矛盾: ...", ...],
  "source_count": N,
  "status": "reflected"
}
```

## 使用示例

**任务后反思**：
```
请调用 reflect_on_content
content: "本次修复了 N+1 查询问题，根因是 ORM 懒加载未关闭。教训：1) 在 Service 层显式 select_related 2) 性能测试要覆盖典型列表场景 3) 相关代码统一加 TODO 注释提醒"
project_id: "ecommerce-api"
```

**架构决策复盘**：
```
请调用 reflect_on_content
content: "上一版我们选 FastAPI，理由是异步生态好。3 个月使用后发现：1) 团队对 async 调试不熟 2) 同步 ORM 拖慢响应 3) 维护成本高于预期。下次技术选型应考虑团队熟悉度"
project_id: "platform-v2"
```

## 与其他 Skill 协作

- 反思结果**自动保存**为 `permanent` 记忆，可被 `hermes-memory` 的 `recall_memory` 检索到
- 反思会触发 `evolve_system` 的内部统计更新
- 反思前可先用 `recall_memory` 拉取上下文

## 数据安全

- 数据存储：`<项目根>/.hermes_data/`（与 hermes-memory 共用，由 `hermes_memory_mcp/utils/config.py` 中 `BASE_DIR` 决定）
- 反思记录写入 `reflections` 表与 `memory_lifecycle` 表，tag 包含 `["reflection", "auto-summary"]`
- 反思自动生成的内容打 `source="reflection"` 标识，避免与用户输入混淆
