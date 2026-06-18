"""v23 交付物打包脚本"""
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path("e:/hermes-project/hermes-mcp")
TESTS_DIR = PROJECT_ROOT / "tests"

# 必须打包的文件清单（相对项目根）
FILES = [
    # spec 3 份
    ".trae/specs/v23-self-evolution/spec.md",
    ".trae/specs/v23-self-evolution/tasks.md",
    ".trae/specs/v23-self-evolution/checklist.md",
    # Skill 自动创建
    "hermes_memory_mcp/orchestrator/skill_factory.py",
    # nudge 调度
    "hermes_memory_mcp/orchestrator/scheduler.py",
    "hermes_memory_mcp/orchestrator/nudges/__init__.py",
    "hermes_memory_mcp/orchestrator/nudges/clean_expired.py",
    "hermes_memory_mcp/orchestrator/nudges/compress_long_session.py",
    "hermes_memory_mcp/orchestrator/nudges/reflect_unreflected.py",
    "hermes_memory_mcp/orchestrator/nudges/cold_memory_warmup.py",
    "hermes_memory_mcp/orchestrator/nudges/cross_project_promote.py",
    "hermes_memory_mcp/orchestrator/nudges/health_check.py",
    # Trajectory 训练管道
    "hermes_memory_mcp/orchestrator/trajectory.py",
    # e2e 测试
    "tests/test_v23.py",
    # 部署报告
    "tests/deployment_report.md",
    # 自身（自包含）
    "tests/RETROSPECTIVE_v23.md",
]


def main() -> int:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_name = f"v23_bundle_{timestamp}.zip"
    zip_path = TESTS_DIR / zip_name

    packed = 0
    missing = []
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in FILES:
            src = PROJECT_ROOT / rel
            if not src.exists():
                missing.append(rel)
                continue
            zf.write(src, arcname=rel)
            packed += 1

    size_kb = zip_path.stat().st_size / 1024
    print(f"[Bundle] {zip_path}")
    print(f"[Bundle] size: {size_kb:.1f} KB")
    print(f"[Bundle] packed: {packed}/{len(FILES)} files")
    if missing:
        print(f"[Bundle] MISSING: {missing}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
