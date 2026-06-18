#!/usr/bin/env python3
"""Hermes 增强记忆与进化系统 v2.0 启动入口（stdio 传输）。"""

import os
import sys
from pathlib import Path

# 兼容多 Python 启动方式（Trae / IDE / 终端）——显式把项目根与 site-packages 加进 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
SITE_PACKAGES = PROJECT_ROOT / "Lib" / "site-packages"

# 1) 项目根（让 hermes_memory_mcp 包可被找到）
sys.path.insert(0, str(PROJECT_ROOT))

# 2) site-packages（让 mcp / chromadb / jieba 等三方包可被找到）
if SITE_PACKAGES.is_dir():
    sys.path.insert(0, str(SITE_PACKAGES))

# 3) pywin32 子目录（pywintypes / pythoncom 在 win32/lib/ 下，pywin32.pth 不会被自动处理）
for sub in ("win32", "win32/lib", "Pythonwin", "pywin32_system32"):
    p = SITE_PACKAGES / sub
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

# 4) 把 pywin32_system32 的 .dll 目录加到 PATH（Windows 加载 .dll 时按 PATH 找）
pywin32_dll = SITE_PACKAGES / "pywin32_system32"
if pywin32_dll.is_dir():
    os.environ["PATH"] = str(pywin32_dll) + os.pathsep + os.environ.get("PATH", "")

# 5) 探测 site-packages 真实位置（如果上面没找到，自动找 mcp 包的路径）
try:
    import mcp  # noqa: F401
except ImportError:
    candidates = list(PROJECT_ROOT.rglob("site-packages"))
    for c in candidates:
        if (c / "mcp").is_dir():
            sys.path.insert(0, str(c))
            break

from hermes_memory_mcp.server import mcp  # noqa: E402


def main() -> None:
    from hermes_memory_mcp.utils.config import BASE_DIR as _BASE_DIR

    print("=" * 60, file=sys.stderr)
    print("[HermesMemory] MCP Server 启动中...", file=sys.stderr)
    print(f"[数据目录] {_BASE_DIR}", file=sys.stderr)
    print(f"[Python  ] {sys.executable}", file=sys.stderr)
    print(f"[site    ] {SITE_PACKAGES}", file=sys.stderr)
    print("[传输模式] stdio (本地标准输入输出)", file=sys.stderr)
    print("[Skills  ] hermes-memory / hermes-evolution / hermes-reflection / hermes-knowledge", file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
