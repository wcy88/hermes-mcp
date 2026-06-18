"""配置管理：加载项目目录下 .hermes_data/ 中的 config.yaml，提供默认值兜底。"""

import os
from pathlib import Path
from typing import Any, Dict

# 尝试加载 PyYAML；缺失时降级为内置 dict
try:
    import yaml  # type: ignore
    _HAS_YAML = True
except ImportError:  # pragma: no cover
    _HAS_YAML = False


# 数据目录：项目根/.hermes_data/（便于随项目一起备份/迁移）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_BASE_DIR = _PROJECT_ROOT / ".hermes_data"

# 兼容旧位置：若 ~/.trae/hermes_memory/ 已有数据但项目目录为空，自动迁移到项目目录
_LEGACY_HOME = Path(os.path.expanduser("~/.trae/hermes_memory"))


def _migrate_from_legacy() -> None:
    """把旧位置的数据迁移到项目目录（一次性）。"""
    if _BASE_DIR.is_dir() and any(_BASE_DIR.iterdir()):
        return  # 项目目录已有数据，不迁移
    if not _LEGACY_HOME.is_dir() or not (_LEGACY_HOME / "metadata.db").exists():
        return  # 旧位置无数据，不迁移
    try:
        _BASE_DIR.parent.mkdir(parents=True, exist_ok=True)
        import shutil
        for item in _LEGACY_HOME.iterdir():
            dest = _BASE_DIR / item.name
            if dest.exists():
                continue
            shutil.move(str(item), str(dest))
        print(f"[HermesConfig] 已把旧数据从 {_LEGACY_HOME} 迁移到 {_BASE_DIR}")
    except Exception as e:
        print(f"[HermesConfig] 旧数据迁移失败（可忽略）: {e}")


_migrate_from_legacy()
BASE_DIR = _BASE_DIR
CONFIG_PATH = BASE_DIR / "config.yaml"

DEFAULT_CONFIG: Dict[str, Any] = {
    # Embedding 模型
    "embed_model": "all-MiniLM-L6-v2",
    # 生命周期（小时）
    "lifecycle_hours": {
        "temporary": 1,
        "short_term": 24,
        "medium_term": 30 * 24,
        "long_term": 365 * 24,
        "permanent": None,
    },
    # 重要性评分
    "importance": {
        "decay_rate": 0.01,
        "boost_per_access": 0.02,
        "tag_weights": {
            "critical": 0.3, "permanent": 0.3, "foundation": 0.3,
            "核心": 0.3, "永久": 0.3, "架构": 0.3, "决策": 0.3,
            "bug": 0.1, "fix": 0.1, "反思": 0.2, "reflection": 0.2,
        },
    },
    # 去重阈值
    "dedup": {
        "exact_hash_match": True,
        "semantic_threshold": 0.92,   # >= 视为重复
        "near_threshold": 0.75,       # [0.75, 0.92) 视为候选
    },
    # 检索
    "retrieval": {
        "kg_depth": 2,
        "similarity_threshold": 0.5,
        "max_related": 3,
    },
    # 进化
    "evolution": {
        "retrieval_target": 0.8,
        "reflection_interval_hours": 24,
        "lifecycle_multiplier": 1.0,
    },
    # 备份
    "backup": {
        "output_dir": str(BASE_DIR / "backups"),
        "keep_last_n": 5,
    },
    # 摘要
    "summary": {
        "headline_max": 30,
        "summary_max": 120,
        "long_content_threshold": 500,
    },
    # 审计
    "audit": {
        "enabled": True,
        "retention_days": 90,
    },
}


class Config:
    """全局配置单例。"""

    _instance: "Config" = None
    _data: Dict[str, Any] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load()
        return cls._instance

    def _load(self) -> None:
        """加载配置：先尝试 YAML 文件，缺失/解析失败则用默认值。"""
        merged = _deep_copy(DEFAULT_CONFIG)
        if _HAS_YAML and CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    user_cfg = yaml.safe_load(f) or {}
                _deep_merge(merged, user_cfg)
            except Exception as e:
                print(f"[HermesConfig] 配置加载失败，使用默认: {e}")
        self._data = merged
        BASE_DIR.mkdir(parents=True, exist_ok=True)

    def get(self, key: str, default: Any = None) -> Any:
        """点分路径读取，如 config.get('lifecycle_hours.short_term')"""
        node: Any = self._data
        for part in key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    def set(self, key: str, value: Any) -> None:
        """点分路径写入并持久化。"""
        parts = key.split(".")
        node = self._data
        for p in parts[:-1]:
            if p not in node or not isinstance(node[p], dict):
                node[p] = {}
            node = node[p]
        node[parts[-1]] = value
        self._persist()

    def _persist(self) -> None:
        if not _HAS_YAML:
            return
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                yaml.safe_dump(self._data, f, allow_unicode=True, sort_keys=False)
        except Exception as e:
            print(f"[HermesConfig] 配置持久化失败: {e}")

    def dump(self) -> Dict[str, Any]:
        return _deep_copy(self._data)


def _deep_copy(d: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out[k] = _deep_copy(v)
        elif isinstance(v, list):
            out[k] = list(v)
        else:
            out[k] = v
    return out


def _deep_merge(base: Dict[str, Any], overlay: Dict[str, Any]) -> None:
    """将 overlay 合并到 base（原地）。"""
    for k, v in overlay.items():
        if k in base and isinstance(base[k], dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


# 便捷全局
def get_config() -> Config:
    return Config()


# 模块级单例
config = Config()
