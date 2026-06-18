---
name: "HermesMemory"
description: "本地增强型记忆系统：保留与检索。独立实现 Hermes 核心 retain→recall 机制，支持五级记忆分层、向量语义搜索、知识图谱关联、自动去重合并、重要性衰减、跨项目回退。数据完全本地，零外部大模型 API 依赖，通过 MCP 协议与 Trae Solo CN 深度整合。"
---

# Hermes Memory Skill（核心记忆）

## 能力

1. **retain_memory** —— 写入记忆。自动分类（临时/短期/中期/长期/永久），提取实体/关键词/摘要/标题，构建知识图谱，重复内容自动合并。
2. **recall_memory** —— 检索记忆。向量语义 + 知识图谱关联扩展 + 类型/标签过滤 + 跨项目回退 + 重要性排序。
3. **batch_retain / batch_recall** —— 异步批量接口。
4. **query_global_knowledge** —— 跨项目全局知识检索。

## 记忆类型

| 类型 | 生命周期 | 适用场景 |
|------|---------|---------|
| temporary | 1 小时 | 临时备忘、调试日志、中间结果 |
| short_term | 1 天 | 当日任务、临时配置、待确认方案 |
| medium_term | 30 天 | 迭代内设计决策、接口约定、Bug 修复 |
| long_term | 1 年 | 架构设计、核心算法、技术选型 |
| permanent | 永久 | 经验教训、模式总结、通用知识 |

## 触发规则（必须执行）

### 规则 1：关键决策自动保留 [MUST]
当用户做出以下行为时，**必须**调用 `retain_memory`（满足任一即触发）：

- 技术选型 / 架构方案敲定
- 复杂 Bug 找到根因
- 接口规范 / 数据格式定义
- 不可逆设计决策

**触发正则**（命中即调用）：
```
我们决定.*       选用 X 因为.*      根本原因是.*       方案 A 改成 B
定下来用.*        切换到.*           替代为.*           改用.* 方案
```

模板：
```
请调用 retain_memory：
内容: "[决策/方案/根因的完整描述]"
tags: '["技术选型", "项目名", "架构"]'
project_id: "[当前项目标识，如 my-project]"
```

### 规则 2：上下文缺失时自动检索 [MUST]
用户询问以下问题时，**必须**调用 `recall_memory`：

**触发正则**：
```
之前是怎么.*      上次说过.*          之前讨论过.*       之前定的.*
相关代码在哪.*    为什么这样设计.*    我们对这个项目.*   之前怎么实现
recall 一下       之前.* 怎么
```

模板：
```
请调用 recall_memory：
query: "[用户问题的核心关键词]"
project_id: "[当前项目标识]"
k: 5
```

### 规则 3：长内容展开 [MUST]
当默认摘要不够用、用户问"详细看""展开""完整内容"时，**必须**使用 `expand=true`：
```
请调用 recall_memory，query: "...", expand: true
```

### 规则 4：批量场景 [MUST]
单轮 > 3 条独立记忆需要写入时，**必须**使用 `batch_retain` 一次写入；同理 `batch_recall`。

### 规则 5：用户偏好自动学习 [MUST]
用户表达偏好时，**必须**调用 `retain_memory` 写入 `permanent`，tag = `["user-preference", "auto-learn"]`：

**触发正则**：
```
我更喜欢.*       以后都.*           不要再.*           我倾向.*
默认用.*          禁用.*             统一用.*           习惯.*
```

## 使用示例

**保存架构决策**：
```
请调用 retain_memory
内容: "本项目采用 MCP 协议实现 Tool 调用，使用 ChromaDB 做向量存储，SQLite 管理元数据，sentence-transformers 生成 Embedding。全部本地闭环。"
tags: '["architecture", "MCP", "ChromaDB", "本地优先"]'
project_id: "my-project"
```

**检索相关经验**：
```
请调用 recall_memory
query: "MCP server 怎么配置 stdio 传输"
project_id: "my-project"
k: 5
```

**查询跨项目知识**：
```
请调用 query_global_knowledge
query: "向量数据库选型"
k: 3
```

## 数据安全

- 数据存储：`<项目根>/.hermes_data/`（由 `hermes_memory_mcp/utils/config.py` 中 `BASE_DIR` 决定）
- 除首次下载 Embedding 模型（约 80MB）外，无任何网络请求
- 通过 `project_id` 严格隔离项目
- 自动清理：临时/短期到期自动删除
