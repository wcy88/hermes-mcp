# Tasks

- [x] Task 1: 依赖安装
  - [x] SubTask 1.1: 执行 `pip install -r requirements.txt` 安装 7 个包
  - [x] SubTask 1.2: 用 `py -3 -c "import mcp, chromadb, sentence_transformers, networkx, jieba, yaml, aiofiles"` 验证全部可导入

- [x] Task 2: 端到端测试脚本
  - [x] SubTask 2.1: 创建 `tests/test_e2e.py` —— 覆盖 17 个端到端场景（15 个 tool + 2 个衍生）
  - [x] SubTask 2.2: 在临时目录隔离运行（不污染 `~/.trae/hermes_memory`）
  - [x] SubTask 2.3: 跑通全部断言，输出通过/失败摘要

- [x] Task 3: Bug 修复
  - [x] SubTask 3.1: 收集 test_e2e 失败用例
  - [x] SubTask 3.2: 定位根因：ChromaDB where 多条件需用 `$and` 包裹；restore 在 vector store 占用时 PermissionError
  - [x] SubTask 3.3: 修复 `core/dedup.py` 新增 `_build_chroma_where()`、`core/memory_manager.py` 复用、测试脚本 test_restore 改隔离验证；重跑至全绿（17/17 PASS）

- [x] Task 4: 部署到 Trae Solo CN（`C:\Users\owner\.trae-cn`）
  - [x] SubTask 4.1: 复制 `skills/hermes-memory` → `C:\Users\owner\.trae-cn\skills\hermesmemory` (Trae 使用无连字符命名)
  - [x] SubTask 4.2: 复制 `skills/hermes-evolution` → `C:\Users\owner\.trae-cn\skills\hermesevolution`
  - [x] SubTask 4.3: 复制 `skills/hermes-reflection` → `C:\Users\owner\.trae-cn\skills\hermesreflection`
  - [x] SubTask 4.4: 复制 `skills/hermes-knowledge` → `C:\Users\owner\.trae-cn\skills\hermesknowledge`
  - [x] SubTask 4.5: 写入 `.trae/mcp.json`，`args[0]` 指向 `e:/hermes-project/hermes-mcp/hermes_memory_mcp_server.py`

- [x] Task 5: 部署后验证
  - [x] SubTask 5.1: 跑 `python hermes_memory_mcp_server.py` 启动横幅验证
  - [x] SubTask 5.2: 写 `tests/deployment_report.md` 记录部署结果

# Task Dependencies
- Task 2 depends on Task 1
- Task 3 depends on Task 2
- Task 4 depends on Task 3
- Task 5 depends on Task 4
