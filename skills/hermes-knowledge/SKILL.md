---
name: "HermesKnowledge"
description: "跨项目知识图谱查询。检索 project_id=global 的全局记忆，支持不同项目间的知识共享与最佳实践沉淀。"
---

# Hermes Knowledge Skill（跨项目知识图谱）

## 能力

1. **query_global_knowledge** —— 查询全局共享知识。
2. **recall_memory** —— 通过 `project_id=global` 过滤也可达到同样效果。

## 全局知识的使用场景

- **项目间的最佳实践沉淀**：把通用方法论写入 `project_id=global`
- **跨项目经验复用**：在新项目中检索已有解决方案
- **个人/团队长期记忆**：不绑定具体项目的高价值知识

## 触发规则（必须执行）

### 规则 1：通用方法论写入 [MUST]
当沉淀的内容是**跨项目通用**而非当前项目特有时，**必须**使用 `project_id="global"`：
```
请调用 retain_memory
内容: "排错第一步总是先看日志最后 100 行，能解决 80% 现场问题"
tags: '["方法论", "排错", "通用"]'
project_id: "global"
```

**触发正则**（命中即调用）：
```
通用方法论       跨项目复用       所有项目都用       团队规范
沉淀到 global    通用经验         放全局             团队标准
```

### 规则 2：跨项目借鉴 [MUST]
当用户问"我们之前有没有类似项目遇到过这个"时，**必须**先用项目 ID 查，无结果时回退全局：
```
# 1. 优先当前项目
请调用 recall_memory，query: "...", project_id: "current-project"
# 2. 无结果时
请调用 query_global_knowledge，query: "..."
```

**触发正则**：
```
之前有没有       类似项目        别的项目怎么       跨项目
全局搜一下       query_global    通用方案          业界做法
```

### 规则 3：知识归档 [MUST]
项目结束/归档时，**必须**把项目级 `permanent` 记忆挑选后迁移到 `global`：
```
请调用 retain_memory
内容: "[原项目经验]"
tags: '["归档", "原项目名"]'
project_id: "global"
```

**触发正则**：
```
项目归档         项目结束        经验沉淀到全局       迁移到 global
这个项目结项了   经验复制到全局   留给其他项目用
```

## 写入 vs 检索

| 操作 | project_id | 适用 |
|------|-----------|------|
| 写入 | 当前项目 ID | 项目专属决策、代码规范、bug 记录 |
| 写入 | "global" | 通用方法论、跨项目模式、长期经验 |
| 检索 | 当前项目 ID | 项目相关上下文 |
| 检索 | "global" | 跨项目经验 |

## 使用示例

**沉淀通用方法论**：
```
请调用 retain_memory
内容: "API 设计黄金法则：1) 资源命名用复数 2) 状态码语义化 3) 错误信息结构化 4) 版本前缀 v1/v2 5) 限流 header 必带"
tags: '["API", "设计规范", "方法论"]'
project_id: "global"
```

**跨项目借鉴**：
```
请调用 query_global_knowledge
query: "数据库迁移策略"
k: 5
```

## 数据隔离

- 项目级记忆**不会**被其他项目看到
- 全局记忆**可被**任何项目检索，结果带 `source_project=global` 标识
- 写入全局需要明确指定 `project_id="global"`

## 数据安全

- 数据存储：`<项目根>/.hermes_data/`（与 hermes-memory 共用，由 `hermes_memory_mcp/utils/config.py` 中 `BASE_DIR` 决定）
- 全局记忆打 `tags=["global-knowledge"]` 标识，避免与项目级记忆混淆
- `project_id="global"` 是受保护命名空间，删除操作需 `force=true`
