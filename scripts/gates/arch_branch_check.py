#!/usr/bin/env python3
"""cmd/main 架构选择分支静态检查 —— AB01–AB05（纯标准库）。

单包双二进制形态下，package/cmd/main 必须在启动时按架构选择后端 ELF。
v0.3.2 起（装机实测 TRIM_SYS_ARCH=x86，见 SPEC §0.2 第 3 条）检测结构为：
match_arch 小写归一化匹配（x86|x86_64|amd64 → amd64；aarch64|arm64 → arm64），
TRIM_SYS_ARCH 优先、值不认识走 uname -m 兜底，双源都识别不了才大声失败
（report_failure 带两个原始值 + return 1），绝不静默回落到某一个二进制。
本门禁与 CI（.github/workflows/release.yml）共用同一套判据，
本地与 CI 口径零漂移。

判据（任一 FAIL 即阻断打包）：
  AB01 TRIM_SYS_ARCH 被读取（架构候选值来源之一）
  AB02 uname -m 兜底路径存在
  AB03 match_arch case 含 x86 族分支（x86|x86_64|amd64 及排列）与 aarch64|arm64 分支
  AB04 大声失败分支存在：report_failure 与 return/exit 1 相邻（同块传导）；
       兼容 *) 通配分支与 if 块两种结构
  AB04b 仅 return 1 时须有脚本级 exit $? 把失败传导为退出码
  AB05 失败块内不得出现具体二进制名（prompt-enhancer-amd64/-arm64）

用法: python3 arch_branch_check.py [--root DIR]
退出码: 0 全过 / 1 有阻断 / 2 文件缺失等前置失败
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MAIN = "package/cmd/main"

# 剥离整行注释（# 后的全部内容）：防止注释里提到 TRIM_SYS_ARCH / uname -m
# 等字样把子串判据糊弄成 PASS（自测反例实测：cmd/main 实现说明注释会误放行）。
COMMENT_RE = re.compile(r"(?m)^\s*#.*$")

# 大声失败块：report_failure 行与其后紧邻的 return/exit 1（同块传导）。
FAIL_LOUD_RE = re.compile(r"report_failure[^\n]*(?:\n\s*(?:return|exit)\s+1\b|;\s*(?:return|exit)\s+1\b)")
# 旧结构兼容：case 的 *) 通配分支到最近的 ;;。
FAIL_BRANCH_RE = re.compile(r"(?m)^\s*\*\)\s*(.*?)\s*;;", re.DOTALL)
# x86 族 case 分支：x86|x86_64|amd64 / x86|amd64 / x86_64|amd64 及排列。
AMD_RE = re.compile(r"^\s*x86(_64)?\|(x86_64\|)?amd64\)|^\s*amd64\|x86(_64)?\)", re.MULTILINE)
ARM_RE = re.compile(r"^\s*(aarch64\|arm64|arm64\|aarch64)\)", re.MULTILINE)
# 二进制名字面量：失败块内出现即视为回落。
BIN_RE = re.compile(r"prompt-enhancer-(amd64|arm64)")


def code_text_of(text: str) -> str:
    return COMMENT_RE.sub("", text)


def check(results: list, label: str, cond: bool, detail: str = "") -> bool:
    results.append((label, bool(cond), detail if not cond else ""))
    return bool(cond)  # 必须返回：后续判据依赖返回值短路，无返回值会静默跳检


def find_fail_block(code: str) -> str:
    """返回大声失败块文本：优先相邻结构（report_failure…return/exit 1），
    兼容旧 *) 通配分支结构。两者都无则返回空串。"""
    m = FAIL_LOUD_RE.search(code)
    if m:
        return m.group(0)
    m = FAIL_BRANCH_RE.search(code)
    return m.group(1) if m else ""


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
    results: list = []
    ok = True

    ok &= check(results, "AB01 TRIM_SYS_ARCH 被读取",
                "TRIM_SYS_ARCH" in code)
    ok &= check(results, "AB02 uname -m 兜底存在",
                re.search(r"uname\s+-m\b", code) is not None)
    amd = AMD_RE.search(code)
    arm = ARM_RE.search(code)
    ok &= check(results, "AB03 match_arch 双架构 case 分支都存在",
                bool(amd and arm),
                "" if amd and arm else "(缺 %s%s)" % ("x86 族分支 " if not amd else "",
                                                     "arm 分支" if not arm else ""))
    fail_block = find_fail_block(code)
    ok &= check(results, "AB04 大声失败分支存在（report_failure + return/exit 1 相邻）",
                bool(fail_block) and "report_failure" in fail_block,
                "" if fail_block else "(未找到失败分支)")
    if fail_block and "return 1" in fail_block and "exit 1" not in fail_block:
        ok &= check(results, "AB04b return 1 由脚本级 exit $? 传导为退出码",
                    re.search(r"(?m)^exit\s+\$\?", code) is not None,
                    "(脚本末尾缺 exit $?，函数失败不会传导为脚本退出码)")
    fallback = BIN_RE.search(fail_block) if fail_block else None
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
