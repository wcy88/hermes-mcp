"""v2.3 Skill 自动创建工厂。

能力：
- 从对话上下文抽取 SKILL.md + AGENTS.md 草稿，落到 `skills/draft/<name>/`
- 人工审核后 approve_draft 把草稿移到 `skills/`，并部署到 Trae 目录
- 写 audit_log 记录生命周期事件

模板设计借鉴：Trae Solo CN 官方 skill 模板 + hermes-auto-orchestrator/SKILL.md 实际结构。
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# 模板常量
SKILL_MD_TEMPLATE = """---
name: {name}
description: |
  {description}
version: 0.1.0-draft
created_at: {timestamp}
status: draft
---

# {name}

{description}

## 触发模式

匹配以下任一模式时自动调用：

{trigger_block}

## 使用示例

{examples_block}

## 最佳实践

{best_practices}

## 注意事项

- 本 Skill 草稿生成于 {timestamp}，需人工 review 后才能 deploy。
- 调用前应先调 hermes-auto-orchestrator 确认当前上下文。
"""

AGENTS_MD_TEMPLATE = """# AGENTS.md - {name} 触发硬性指令

## 触发条件

满足以下任一条件时**必须**调 {name} skill：

{trigger_block}

## 强制行为

- 调 {name} 前先 `startup_recall` 加载项目记忆
- 调 {name} 后用 `auto_retain_if_important` 捕获关键决策
- 失败/异常时调 `vector_health_check` + 重试 1 次
"""


def _slugify(name: str) -> str:
    """name 转为合法的目录名（小写 + 连字符）。"""
    s = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fa5\-_]+", "-", name)
    s = re.sub(r"-+", "-", s).strip("-").lower()
    return s or "unnamed-skill"


def _bullet_block(items: List[str], prefix: str = "- ") -> str:
    if not items:
        return "_（暂无）_"
    return "\n".join(f"{prefix}{i}" for i in items)


class SkillFactory:
    """v2.3 Skill 草稿工厂 + 部署器。

    用法：
        factory = SkillFactory(project_root=Path("e:/hermes-project/hermes-mcp"))
        result = factory.create_draft(
            name="my-skill",
            description="自动做某事的 skill",
            trigger_patterns=["想做某事", "做某事吧"],
            examples=["例子1: ...",
                     "例子2: ..."],
            best_practices=["先做 X 再做 Y"],
        )
        # 然后人工审核
        deploy_result = factory.approve_draft(name="my-skill")
    """

    def __init__(
        self,
        project_root: Optional[Path] = None,
        trae_skills_dir: Optional[Path] = None,
    ) -> None:
        self._project_root = project_root or Path(__file__).resolve().parents[2]
        self._skills_dir = self._project_root / "skills"
        self._draft_dir = self._project_root / "skills" / "draft"
        self._trae_dir = trae_skills_dir or Path(r"C:\Users\owner\.trae-cn\skills")
        # 确保 draft 目录存在
        self._draft_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_draft_path(self, name: str) -> Path:
        slug = _slugify(name)
        return self._draft_dir / slug

    def _resolve_official_path(self, name: str) -> Path:
        slug = _slugify(name)
        return self._skills_dir / slug

    def _resolve_trae_path(self, name: str) -> Path:
        slug = _slugify(name)
        return self._trae_dir / slug

    def create_draft(
        self,
        name: str,
        description: str,
        trigger_patterns: Optional[List[str]] = None,
        examples: Optional[List[str]] = None,
        best_practices: Optional[List[str]] = None,
        target_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """创建 SKILL.md + AGENTS.md 草稿到 `skills/draft/<slug>/`。

        Args:
            name: Skill 名称（kebab-case 推荐）
            description: 一句话描述（用户/模型看到的第一行）
            trigger_patterns: 触发正则/关键词列表
            examples: 使用示例
            best_practices: 最佳实践列表
            target_path: 自定义目标路径（默认 skills/draft/<slug>）

        Returns:
            {
                "slug": str,
                "skill_md": str (绝对路径),
                "agents_md": str,
                "status": "created" | "exists",
            }
        """
        slug = _slugify(name)
        out_dir = Path(target_path) if target_path else self._resolve_draft_path(name)
        out_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().isoformat()
        trigger_patterns = trigger_patterns or []
        examples = examples or []
        best_practices = best_practices or [
            "先看 description 确认是否匹配用户意图",
            "调前置 hermes 工具（startup_recall / auto_retain_if_important）",
        ]

        trigger_block = _bullet_block(trigger_patterns, prefix="- `")
        # examples 用 code block 包装
        if examples:
            examples_block = "\n\n".join(
                f"### 例子 {i + 1}\n\n```\n{ex}\n```" for i, ex in enumerate(examples)
            )
        else:
            examples_block = "_（暂无）_"

        best_block = _bullet_block(best_practices)

        skill_md = SKILL_MD_TEMPLATE.format(
            name=name,
            description=description,
            timestamp=timestamp,
            trigger_block=trigger_block,
            examples_block=examples_block,
            best_practices=best_block,
        )
        agents_md = AGENTS_MD_TEMPLATE.format(
            name=name,
            trigger_block=trigger_block,
        )

        # 已存在判断
        skill_path = out_dir / "SKILL.md"
        agents_path = out_dir / "AGENTS.md"
        existed = skill_path.exists()
        if not existed:
            skill_path.write_text(skill_md, encoding="utf-8")
            agents_path.write_text(agents_md, encoding="utf-8")

        # 审计
        try:
            from ..utils.audit import audit
            audit.log(
                "skill_auto_created",
                "global",
                payload={
                    "name": name,
                    "slug": slug,
                    "skill_md": str(skill_path),
                    "agents_md": str(agents_path),
                    "existed": existed,
                },
            )
        except Exception:
            pass

        return {
            "name": name,
            "slug": slug,
            "skill_md": str(skill_path),
            "agents_md": str(agents_path),
            "status": "exists" if existed else "created",
        }

    def approve_draft(
        self,
        name: str,
        deploy_to_trae: bool = True,
    ) -> Dict[str, Any]:
        r"""审核通过：把草稿从 `skills/draft/<slug>/` 移到 `skills/<slug>/`，并部署到 Trae。

        Args:
            name: Skill 名称（slug）
            deploy_to_trae: 是否同时复制到 `C:\Users\owner\.trae-cn\skills\`

        Returns:
            {
                "slug": str,
                "official_path": str,
                "trae_deployed": bool,
                "trae_path": str | None,
                "status": "moved" | "not_found",
            }
        """
        slug = _slugify(name)
        draft_path = self._draft_dir / slug
        if not draft_path.exists():
            return {
                "slug": slug,
                "status": "not_found",
                "error": f"草稿不存在: {draft_path}",
            }

        official_path = self._resolve_official_path(name)
        # 已存在则覆盖
        if official_path.exists():
            shutil.rmtree(official_path)
        shutil.copytree(draft_path, official_path)

        # 部署到 Trae
        trae_deployed = False
        trae_path: Optional[str] = None
        if deploy_to_trae:
            try:
                target = self._resolve_trae_path(name)
                if target.exists():
                    shutil.rmtree(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(draft_path, target)
                trae_deployed = True
                trae_path = str(target)
            except Exception as e:
                trae_deployed = False
                trae_path = f"failed: {e}"

        # 清理 draft
        try:
            shutil.rmtree(draft_path)
        except Exception:
            pass

        # 审计
        try:
            from ..utils.audit import audit
            audit.log(
                "skill_deployed",
                "global",
                payload={
                    "name": name,
                    "slug": slug,
                    "official_path": str(official_path),
                    "trae_deployed": trae_deployed,
                    "trae_path": trae_path,
                },
            )
        except Exception:
            pass

        return {
            "slug": slug,
            "official_path": str(official_path),
            "trae_deployed": trae_deployed,
            "trae_path": trae_path,
            "status": "moved",
        }

    def list_drafts(self) -> List[Dict[str, Any]]:
        """列出所有 draft（待审核）。"""
        if not self._draft_dir.exists():
            return []
        out: List[Dict[str, Any]] = []
        for d in sorted(self._draft_dir.iterdir()):
            if not d.is_dir():
                continue
            skill_md = d / "SKILL.md"
            agents_md = d / "AGENTS.md"
            out.append({
                "slug": d.name,
                "draft_path": str(d),
                "has_skill_md": skill_md.exists(),
                "has_agents_md": agents_md.exists(),
            })
        return out
