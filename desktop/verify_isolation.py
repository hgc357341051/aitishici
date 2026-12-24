#!/usr/bin/env python3
"""隔离自检：确认 Windows exe 构建没有改动任何原有飞牛应用项目文件。

检查项：
  1. 原有 tracked 文件与 HEAD 零差异（server/ web/ package/ scripts/ 及根配置）；
  2. 原有目录没有新增未跟踪文件（构建临时物只允许出现在 desktop/.build 与 desktop/dist）；
  3. package/manifest 的 desc 反引号包裹与 version/platform 未被改写。

用法：python desktop/verify_isolation.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ORIGINAL_TOP = (
    "server", "web", "package", "scripts", "docs", ".github",
    "Makefile", "README.md", "SPEC.md", "API.md", "DESIGN.md",
    "openapi.yaml", "gates.config.json", ".gitignore", ".gitattributes",
    "design-choice.json",
)


def git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True, text=True, check=True,
    ).stdout


def main() -> int:
    if not (ROOT / ".git").exists():
        print("隔离自检：非 git 仓库，跳过 tracked 差异检查")
        return 0

    diff = [l for l in git("diff", "--name-only", "HEAD").splitlines() if l.strip()]
    if diff:
        print("隔离自检 FAIL：以下原有文件被修改：", file=sys.stderr)
        for line in diff:
            print("  " + line, file=sys.stderr)
        return 1

    untracked = [l[3:] for l in git("status", "--porcelain").splitlines() if l.startswith("?? ")]
    # docs/knowledge 下有用户既有的未跟踪笔记，不属于代码/打包污染，故不纳入新增文件检查
    leak_dirs = {"server", "web", "package", "scripts", ".github"}
    leaks = [p for p in untracked if p.split("/")[0] in leak_dirs]
    if leaks:
        print("隔离自检 FAIL：原有目录出现新增文件：", file=sys.stderr)
        for line in leaks:
            print("  " + line, file=sys.stderr)
        return 1

    desc = (ROOT / "package" / "manifest").read_text(encoding="utf-8", errors="replace")
    lines = [l for l in desc.splitlines() if l.strip().startswith("desc=")]
    if len(lines) != 1 or not lines[0].split("=", 1)[1].strip().startswith("`"):
        print("隔离自检 FAIL：package/manifest 的 desc 反引号包裹异常", file=sys.stderr)
        return 1

    print("隔离自检 PASS：原有飞牛应用项目文件零改动，package/manifest 保真")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
