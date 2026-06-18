# Checklist

## 核心能力（保留原 v1.0 优势）
- [x] 五级记忆生命周期（temporary/short_term/medium_term/long_term/permanent）实现并可通过配置覆盖 — `core/lifecycle.py`
- [x] retain/recall/reflect/evolve/clean/stats 6 个核心工具 100% 向后兼容 v1.0 — `server.py` 中 6 个 tool 签名一致
- [x] 本地 Embedding（sentence-transformers all-MiniLM-L6-v2），无外部 API — `server.py` 启动逻辑
- [x] ChromaDB 向量存储 + SQLite 元数据 — `storage/vector_store.py` + `storage/metadata_store.py`
- [x] NetworkX 知识图谱 + 实体共现关系 — `storage/knowledge_graph.py`
- [x] 自动分类、实体提取、关键词、摘要、矛盾检测全部保留 — `nlp/local_nlp.py` + `nlp/zh_enhance.py`

## 增强能力（v2.0 新增）
- [x] 重要性评分 + Ebbinghaus 动态衰减 — `core/importance.py`
- [x] 记忆去重（hash + 语义相似度 ≥ 0.92 自动合并） — `core/dedup.py` `check_duplicate()`
- [x] 近似候选合并（相似度 0.75~0.92） — `core/dedup.py` `find_semantic_duplicates()`
- [x] 三级摘要链（headline/summary/full）+ expand 参数 — `core/memory_manager.py` `_extract_features()` + `recall(expand=...)`
- [x] 中文 NLP 增强（jieba + 技术词典） — `nlp/zh_enhance.py`
- [x] 跨项目知识图谱（global 范围回退） — `core/memory_manager.py` `recall(include_global=True)`
- [x] 进化策略热更新（update_strategy + evolution_strategies 表） — `evolution/engine.py` + `storage/metadata_store.py` 表
- [x] 备份与恢复（zip 包含 SQLite + ChromaDB） — `utils/backup.py`
- [x] 结构化审计日志（audit_log 表 + get_audit_log 工具） — `utils/audit.py` + `server.py` `get_audit_log`
- [x] YAML 配置管理（config.yaml + 默认值兜底） — `utils/config.py`
- [x] 异步批量 API（batch_retain / batch_recall） — `server.py` + `core/memory_manager.py` `batch_*`
- [x] 多 Skill 拆分（4 个独立 SKILL.md） — `skills/hermes-*/SKILL.md`

## 质量与可维护性
- [x] 模块化包结构（core / nlp / storage / evolution / utils） — 目录树已建
- [x] 所有 tool 函数有 docstring（Trae 工具描述依赖） — `server.py` 中 15 个 tool 全部带 docstring
- [x] SQLite check_same_thread=False + 锁保护并发 — `MetadataStore` 使用 `threading.RLock`
- [x] 异常捕获并以 JSON `{"error": ...}` 返回，不中断 MCP — `_to_json({"error": str(e)})` 模式
- [x] requirements.txt 锁定最低版本 — `requirements.txt` 7 个包均带 `>=` 版本

## Trae Solo CN 集成
- [x] 4 个 Skills 全部可被 Trae 自动发现（路径 `skills/*/SKILL.md`） — 全部带 frontmatter `name/description/version`
- [x] mcp.json 路径占位符 + README 给出三套平台示例 — `mcp.json` + `README.md`
- [x] 中文工具描述与触发规则 — 所有 SKILL.md 与 server.py docstring 中文化
- [x] 启动后输出中文日志（[HermesMemory] 启动中...） — `hermes_memory_mcp_server.py` 入口

## 验证记录
- [x] 22/22 Python 文件 `ast.parse` 通过（无语法错误）
- [x] 9/9 无外部依赖模块导入成功（config/audit/backup/metadata_store/local_nlp/zh_enhance/lifecycle/importance/dedup）
- [x] 6/10 端到端功能冒烟测试通过（config/audit/lifecycle/importance/dedup/backup）
- [ ] 完整端到端测试（需 `pip install -r requirements.txt` 后执行）
