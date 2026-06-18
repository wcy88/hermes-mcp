# Tasks

- [x] Task 1: 项目骨架与依赖
  - [x] SubTask 1.1: 创建 `hermes_memory_mcp/` 包目录、`__init__.py`、`requirements.txt`
  - [x] SubTask 1.2: 更新依赖：`mcp / chromadb / sentence-transformers / networkx / jieba / pyyaml / aiofiles`

- [x] Task 2: 配置与工具层
  - [x] SubTask 2.1: `utils/config.py` —— 加载 `~/.trae/hermes_memory/config.yaml`，含默认配置
  - [x] SubTask 2.2: `utils/audit.py` —— `audit_log` 表 + 写入/查询函数
  - [x] SubTask 2.3: `utils/backup.py` —— `backup_memory` / `restore_memory` 工具

- [x] Task 3: 存储层
  - [x] SubTask 3.1: `storage/metadata_store.py` —— 封装 SQLite：lifecycle / reflections / evolution_stats / evolution_strategies / audit_log 表
  - [x] SubTask 3.2: `storage/vector_store.py` —— 封装 ChromaDB collection 操作
  - [x] SubTask 3.3: `storage/knowledge_graph.py` —— 封装 NetworkX DiGraph，支持批量边/节点导入

- [x] Task 4: NLP 层
  - [x] SubTask 4.1: `nlp/local_nlp.py` —— 保留原 LocalNLP（实体/摘要/关键词/矛盾检测）
  - [x] SubTask 4.2: `nlp/zh_enhance.py` —— 加入 jieba 分词 + 中文技术词典 + 中文实体模式

- [x] Task 5: 核心层
  - [x] SubTask 5.1: `core/lifecycle.py` —— 五级生命周期管理、过期清理
  - [x] SubTask 5.2: `core/importance.py` —— 重要性评分 + Ebbinghaus 衰减函数
  - [x] SubTask 5.3: `core/dedup.py` —— 基于 hash + 语义相似度的去重/合并
  - [x] SubTask 5.4: `core/memory_manager.py` —— 组合 retain/recall/reflect/evolve/clean/stats/backup/audit

- [x] Task 6: 进化引擎
  - [x] SubTask 6.1: `evolution/strategies.py` —— 3 个内置策略 + 策略注册表
  - [x] SubTask 6.2: `evolution/engine.py` —— `evolve / update_strategy / get_strategy_history`

- [x] Task 7: MCP 服务器
  - [x] SubTask 7.1: `server.py` —— 暴露 15 个 tools：retain/recall/reflect/evolve/clean/stats/backup/restore/audit/strategy/batch
  - [x] SubTask 7.2: 入口脚本 `hermes_memory_mcp_server.py` 启动 stdio 传输

- [x] Task 8: 4 个 Skills 拆分
  - [x] SubTask 8.1: `skills/hermes-memory/SKILL.md`
  - [x] SubTask 8.2: `skills/hermes-evolution/SKILL.md`
  - [x] SubTask 8.3: `skills/hermes-reflection/SKILL.md`
  - [x] SubTask 8.4: `skills/hermes-knowledge/SKILL.md`

- [x] Task 9: 配置与文档
  - [x] SubTask 9.1: `mcp.json` 示例（Windows/macOS/Linux 三套路径）
  - [x] SubTask 9.2: `README.md` —— 部署步骤、功能矩阵、与原 v1.0 对比
  - [x] SubTask 9.3: `config.example.yaml` —— 默认配置样例

# Task Dependencies
- Task 3 depends on Task 2
- Task 5 depends on Task 3, Task 4
- Task 6 depends on Task 3, Task 5
- Task 7 depends on Task 5, Task 6
- Task 8 depends on Task 7
- Task 9 depends on Task 7
