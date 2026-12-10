#!/usr/bin/env python3
"""测试策略检查 —— TS01–TS06（纯标准库）。

核心观点：测试策略的价值不在于「测了多少」，而在于「说清了不测什么」。
金字塔是 2004 年的经济模型；今天应按过去事故分布分配。

用法: python3 test_strategy_check.py [--root DIR]
退出码: 0 通过 / 1 不通过 / 2 参数 / 3 还没到测试阶段
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CANDS = ["TEST-STRATEGY.md", "docs/TEST-STRATEGY.md", "TEST_STRATEGY.md"]
TEST_DIRS = ("tests", "test", "__tests__", "e2e", "spec")


def find_root(explicit=None):
    if explicit:
        return Path(explicit).expanduser().resolve()

    # ── 专家包内部运行时不要越界向上爬 ──
    # 实测：装到 ~/.workbuddy/plugins/... 后，向上找根会命中 App 目录（含 app/），
    # 随后 rglob 整个应用目录 → 60 秒超时。撞到包边界或应用目录就直接用 cwd。
    _OVERRUN = {"plugins", "marketplaces", "marketplace", ".workbuddy", ".codebuddy",
                "extensions", "skills", "cache"}
    try:
        _parents = Path(__file__).resolve().parents
    except Exception:
        _parents = []
    if any((_b / ".codebuddy-plugin").is_dir() or _b.name in _OVERRUN for _b in _parents):
        return Path.cwd()

    def looks(p: Path) -> bool:
        return ((p / "package.json").exists() or (p / "pyproject.toml").exists()
                or (p / "go.mod").exists() or (p / "app").is_dir()
                or (p / "src").is_dir() or (p / "server").is_dir()
                or (p / "PROJECT_STATE.md").exists() or (p / "SPEC.md").exists())

    # 优先当前工作目录：脚本可能装在专家包里，从脚本位置向上找会扫到用户主目录
    cwd = Path.cwd()
    if looks(cwd):
        return cwd

    here = Path(__file__).resolve()
    home = Path.home().resolve()
    for base in [here.parent, *here.parents[1:]]:
        if base == home or base.parent == base or len(base.parts) <= 2:
            break
        if looks(base):
            return base
    return cwd


def section(text: str, key: str) -> str:
    m = re.search(rf"##\s*[^\n]*{key}[^\n]*\n(.*?)(?=\n##\s|\Z)", text, re.S)
    return m.group(1) if m else ""


def rows(block: str) -> list[str]:
    return [l for l in block.splitlines()
            if l.strip().startswith("|") and "---" not in l]


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    has_tests = any((root / d).is_dir() for d in TEST_DIRS)
    path = next((root / c for c in CANDS if (root / c).exists()), None)

    if not path:
        if not has_tests:
            print("[N/A] 还没有测试目录，也没有 TEST-STRATEGY.md")
            return 3
        print("[FAIL] TS01  已有测试但没有 `TEST-STRATEGY.md`")
        print("       后果：不知道在测什么风险，也不知道什么故意不测。")
        return 1

    text = path.read_text("utf-8", errors="ignore")
    fails, warns = [], []

    # TS02 风险依据
    risk = section(text, "风险")
    risk_rows = [r for r in rows(risk) if not re.search(r"位置|次数|投入", r)]
    if len(risk_rows) < 2:
        fails.append("TS02  没有「按事故/缺陷分布」的投入依据（至少要 2 行）")

    # TS03 故意不测什么 ≥2
    notest = section(text, "不测")
    notest_rows = [r for r in rows(notest) if not re.search(r"不测\s*\|", r)]
    if len(notest_rows) < 2:
        fails.append(f"TS03  「故意不测什么」只有 {len(notest_rows)} 条，至少 2 条")

    # TS04 反作弊
    if not re.search(r"变异|mutation", text, re.I):
        fails.append("TS04  没有变异测试安排（否则测试可能永远通过）")
    if re.search(r"覆盖率\s*[≥>]\s*\d+%", text) and "不作目标" not in text:
        warns.append("TS04  把覆盖率写成目标（容易刷指标而不是降风险）")

    # TS05 探索式
    expl = section(text, "探索")
    if len([r for r in rows(expl) if "Charter" not in r]) < 1:
        warns.append("TS05  没有探索式测试 charter（自动化覆盖不到的地方靠它）")

    # TS06 分层与通过标准
    if not re.search(r"(?i)单元|集成|端到端|E2E", text):
        fails.append("TS06  没有测试分层说明（不知道哪层负责哪类风险）")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。策略不成立，测试就会变成「凑数」。")
        return 1
    print("[PASS] 测试策略成立：说清了测什么、不测什么、怎么防自欺。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
