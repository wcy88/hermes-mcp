"""Hermes 增强记忆与进化系统 v2.0

分层架构:
- core/: 核心业务逻辑（lifecycle / importance / dedup / memory_manager）
- nlp/: 本地 NLP 处理（local_nlp / zh_enhance）
- storage/: 存储层（metadata_store / vector_store / knowledge_graph）
- evolution/: 进化引擎（strategies / engine）
- utils/: 工具（config / audit / backup）
"""

__version__ = "2.0.0"
