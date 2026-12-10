#!/usr/bin/env python3
"""cmd/main 架构选择分支静态检查 —— AB01–AB05（纯标准库）。

单包双二进制形态下，package/cmd/main 必须在启动时按架构选择后端 ELF：
TRIM_SYS_ARCH 优先、uname -m 兜底、未知架构大声失败、绝不静默回落。
本门禁与 CI（.github/workflows/release.yml）共用同一套判据，
本地与 CI 口径零漂移；判据来自 runtime 契约（arch-port-probe 下发）。

判据（任一 FAIL 即阻断打包）：
  AB01 TRIM_SYS_ARCH 被读取（架构候选值来源之一）
  AB02 uname -m 兜底路径存在
  AB03 x86_64|amd64 与 aarch64|arm64 两个 case 分支都存在
  AB04 未知架构失败分支含 report_failure 且 return/exit 1（大声失败）；
       仅 return 1 时还须有脚本级 exit $? 把失败传导为退出码
  AB05 失败分支不得回落到具体二进制（不得出现 prompt-enhancer-amd64/-arm64 字样）

用法: python3 arch_branch_check.py [--root DIR]
退出码: 0 全过 / 1 有阻断 / 2 文件缺失等前置失败
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MAIN = "package/cmd/main"

# 失败分支：case 的通配分支 *) 到最近的 ;; 之间（单行/多行实现都兼容）
FAIL_BRANCH_RE = re.compile(r"(?m)^\s*\*\)\s*(.*?)\s*;;", re.DOTALL)

# 剥离整行注释（# 后的全部内容）：防止注释里提到 TRIM_SYS_ARCH / uname -m
# 等字样把子串判据糊弄成 PASS（自测反例实测：cmd/main 实现说明注释会误放行）。
COMMENT_RE = re.compile(r"(?m)^\s*#.*$")


def code_text_of(text: str) -> str:
    return COMMENT_RE.sub("", text)


def fail_branch_text(text: str) -> str:
    m = FAIL_BRANCH_RE.search(text)
    return m.group(1) if m else ""


def check(results: list, label: str, cond: bool, detail: str = "") -> bool:
    results.append((label, bool(cond), detail if not cond else ""))
    return bool(cond)  # 必须返回：后续判据依赖返回值短路，无返回值会静默跳检


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None, help="项目根目录（默认取本脚本位置上两级）")
    args = ap.parse_args()
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[2]
    main_file = root / MAIN

    if not main_file.is_file():
        print(f"[FAIL] AB00 前置失败：未找到 {main_file}")
        return 2
    text = main_file.read_text(encoding="utf-8", errors="replace")
    code = code_text_of(text)   # 判据全部基于剥离注释后的代码行
    branch = fail_branch_text(code)
    results: list = []
    ok = True

    ok &= check(results, "AB01 TRIM_SYS_ARCH 被读取",
                "TRIM_SYS_ARCH" in code)
    ok &= check(results, "AB02 uname -m 兜底存在",
                re.search(r"uname\s+-m\b", code) is not None)
    amd = re.search(r"(?m)^\s*(x86_64\|amd64|amd64\|x86_64)\)", code)
    arm = re.search(r"(?m)^\s*(aarch64\|arm64|arm64\|aarch64)\)", code)
    ok &= check(results, "AB03 两个架构 case 分支都存在",
                bool(amd and arm),
                "" if amd and arm else "(缺 %s%s)" % ("x86 分支 " if not amd else "",
                                                     "arm 分支" if not arm else ""))
    has_report = "report_failure" in branch
    has_exit = re.search(r"\b(exit 1|return 1)\b", branch)
    ok &= check(results, "AB04 未知架构失败分支大声失败（report_failure + return/exit 1）",
                has_report and has_exit,
                "" if has_report and has_exit else f"(失败分支: {branch[:80]!r})")
    if has_report and has_exit and "return 1" in branch and "exit 1" not in branch:
        ok &= check(results, "AB04b return 1 由脚本级 exit $? 传导为退出码",
                    re.search(r"(?m)^exit\s+\$\?", code) is not None,
                    "(脚本末尾缺 exit $?，函数失败不会传导为脚本退出码)")
    fallback = re.search(r"prompt-enhancer-(amd64|arm64)", branch)
    ok &= check(results, "AB05 失败分支不回落到具体二进制",
                fallback is None,
                "" if fallback is None else f"(回落到 {fallback.group(0)})")

    for label, passed, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {label} {detail}")
    if not ok:
        print(f"[FAIL] {sum(1 for _, p, _ in results if not p)} 条阻断：cmd/main 架构选择分支不符合 runtime 契约，禁止打包")
        return 1
    print(f"[PASS] cmd/main 架构选择分支静态检查全过（{main_file.name}, AB01–AB05）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
