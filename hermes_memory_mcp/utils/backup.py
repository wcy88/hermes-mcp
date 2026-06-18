"""备份与恢复：将 SQLite + ChromaDB 打包为 zip，并支持还原。"""

import os
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional


def backup_memory(
    base_dir: str,
    output_path: Optional[str] = None,
    vector_dir: Optional[str] = None,
) -> str:
    """备份整个 Hermes 记忆系统到 zip。

    Args:
        base_dir: 数据根目录（包含 metadata.db）
        output_path: 备份文件路径；None 时在 base_dir/backups/ 下生成
        vector_dir: ChromaDB 目录；None 时使用 base_dir/vector_db

    Returns:
        实际写入的 zip 路径。
    """
    base = Path(base_dir)
    vdir = Path(vector_dir) if vector_dir else base / "vector_db"

    if output_path is None:
        out_dir = base / "backups"
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(out_dir / f"{ts}_hermes_backup.zip")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1. SQLite
        db_file = base / "metadata.db"
        if db_file.exists():
            zf.write(db_file, arcname="metadata.db")
        # 2. ChromaDB
        if vdir.exists():
            for f in vdir.rglob("*"):
                if f.is_file():
                    arc = f.relative_to(vdir.parent)
                    zf.write(f, arcname=str(arc))
        # 3. config
        cfg = base / "config.yaml"
        if cfg.exists():
            zf.write(cfg, arcname="config.yaml")

    return str(out_path)


def restore_memory(backup_path: str, base_dir: str) -> Dict[str, int]:
    """从 zip 还原到 base_dir。

    Returns:
        {"restored_files": N}
    """
    src = Path(backup_path)
    if not src.exists():
        raise FileNotFoundError(f"备份文件不存在: {backup_path}")

    base = Path(base_dir)
    base.mkdir(parents=True, exist_ok=True)

    count = 0
    # 先清空 vector_db（避免旧文件残留）
    vdir = base / "vector_db"
    if vdir.exists():
        shutil.rmtree(vdir)

    with zipfile.ZipFile(src, "r") as zf:
        zf.extractall(base)
        count = len(zf.namelist())
    return {"restored_files": count}


def list_backups(base_dir: str) -> list:
    """列出 base_dir/backups 下所有备份，按时间倒序。"""
    out_dir = Path(base_dir) / "backups"
    if not out_dir.exists():
        return []
    items = []
    for f in out_dir.glob("*_hermes_backup.zip"):
        items.append(
            {
                "name": f.name,
                "path": str(f),
                "size_bytes": f.stat().st_size,
                "mtime": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
            }
        )
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items
