# Checklist

## 依赖安装
- [x] requirements.txt 7 个包全部 `pip install` 成功
- [x] `mcp / chromadb / sentence-transformers / networkx / jieba / pyyaml / aiofiles` 全部可 `import`

## 端到端测试
- [x] retain_memory 写入成功，返回 memory_id / importance_score
- [x] recall_memory 检索能命中刚写入的记忆
- [x] 重复 retain 自动合并（status=merged）
- [x] 中文混合内容正确处理（entity / keyword 提取）
- [x] 跨项目回退（global_fallback=true）
- [x] reflect_on_content 生成永久记忆 + reflections 表 +1
- [x] evolve_system 返回 optimization_actions
- [x] clean_expired_memories 正确清理过期
- [x] get_memory_stats 返回 memory_stats / reflection_count
- [x] backup_memory 生成 zip，restore_memory 还原
- [x] get_audit_log 能查到刚才的事件
- [x] update_strategy 持久化到 evolution_strategies
- [x] get_strategy 返回最新参数
- [x] batch_retain 一次写 3 条都成功
- [x] batch_recall 一次查 2 个 query 都成功
- [x] query_global_knowledge 命中 global 范围

## Bug 修复
- [x] 所有失败用例在 `tests/test_e2e.py` 二次运行时转通过

## 部署到 Trae Solo CN
> 用户已确认部署目标目录为 `C:\Users\owner\.trae-cn`（非项目根 `.trae/`）。
- [x] `C:\Users\owner\.trae-cn\skills\hermesmemory\SKILL.md` 已就位
- [x] `C:\Users\owner\.trae-cn\skills\hermesevolution\SKILL.md` 已就位
- [x] `C:\Users\owner\.trae-cn\skills\hermesknowledge\SKILL.md` 已就位
- [x] `C:\Users\owner\.trae-cn\skills\hermesreflection\SKILL.md` 已就位
- [x] `skill-config.json` 自动将 4 个 Skill 注册为 `user_upload`
- [x] `.trae/mcp.json` 项目级 MCP 配置就位（args 指向绝对路径）
- [x] `server.py` 默认走离线 Mock Embedder（HERMES_USE_REAL_EMBED=0），无外网 2.18s 启动

## 部署后验证
- [x] `python hermes_memory_mcp_server.py` 启动横幅显示中文 + 4 个 Skills 名称
- [x] `tests/deployment_report.md` 记录所有路径、工具清单、测试通过数
