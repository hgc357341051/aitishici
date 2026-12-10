#!/usr/bin/env python3
"""全局一致性检查 —— CO01–CO06（纯标准库）。

长任务失败的主因不是「不会写」，是「丢了全局」：
命名漂移、归属漏字段、金额用浮点、时区混乱、ID 生成方式不一致。
这份检查在**每个 Phase 结束**跑一次，防止代码越写越不像同一个项目。

用法:
    python3 coherence_check.py                 # 用代码推导
    python3 coherence_check.py --init          # 生成 INVARIANTS.md
退出码: 0 通过 / 1 不通过 / 2 参数 / 3 无代码（不适用）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".java", ".sql", ".vue"}
SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor", "migrations"}
MONEY = re.compile(r"(?i)(amount|price|total|balance|fee|金额)\w*\s*[:=]\s*[\d.]+")
FLOAT_MONEY = re.compile(r"(?i)(amount|price|total|balance|fee)\w*\s*:\s*float|Money\s*=\s*float|"
                         r"(?:amount|price|total)\s*=\s*[\d]+\.[\d]+")
NAIVE_TIME = re.compile(r"(?i)datetime\.now\(\)|new Date\(\)\.toISOString|time\.Now\(\)")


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


TEMPLATE = """# 全局不变量（INVARIANTS）

> 只写**可判定**的约束。每条给一个「能在代码里搜到」的样例，否则不算。
> 每个 Phase 结束跑 `coherence_check.py`；违反即不得进入下一阶段。

| # | 不变量 | 反例（禁止） | 正例（照做） |
|---|--------|--------------|--------------|
| 1 | 所有业务表必须有归属字段 | `orders` 表没有 `user_id` | `orders.user_id NOT NULL` |
| 2 | 金额一律用整数分 | `price: float` | `price_cents: int` |
| 3 | 时间统一 UTC + 显式时区 | `datetime.now()` | `datetime.now(timezone.utc)` |
| 4 | ID 只用一种生成方式 | 有的表自增、有的用 uuid | 全部 `uuid v7`（或全部自增） |
| 5 | 对外错误必须有机器可读 code | `throw new Error("失败")` | `{code:"ORDER_NOT_FOUND"}` |
| 6 | 同一概念只有一个名字 | order/Order/bill 混用 | 统一 `order` |
"""


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)

    if "--init" in argv:
        dst = root / "INVARIANTS.md"
        if dst.exists():
            print(f"{dst} 已存在，未覆盖")
            return 0
        dst.write_text(TEMPLATE, encoding="utf-8")
        print(f"已生成 {dst}，按项目实际情况改。")
        return 0

    files = [p for p in root.rglob("*") if p.suffix in CODE_EXT and p.is_file()
             and not (SKIP & set(p.parts))]
    if not files:
        print("[N/A] 没有源码，全局一致性暂不适用")
        return 3

    inv = root / "INVARIANTS.md"
    fails, warns = [], []

    if not inv.exists():
        fails.append("CO01  缺 `INVARIANTS.md`——没有全局约束，长任务一定会漂移"
                     "（生成：coherence_check.py --init）")

    # CO02 金额浮点
    bad_money = []
    for p in files:
        for i, line in enumerate(p.read_text("utf-8", errors="ignore").splitlines(), 1):
            if FLOAT_MONEY.search(line) and not line.strip().startswith(("//", "#", "*")):
                bad_money.append(f"{p.relative_to(root)}:{i}")
    if bad_money:
        fails.append(f"CO02  金额疑似用浮点/小数字面量（{len(bad_money)} 处，如 {bad_money[0]}）")

    # CO03 时区
    naive = []
    for p in files:
        for i, line in enumerate(p.read_text("utf-8", errors="ignore").splitlines(), 1):
            if NAIVE_TIME.search(line) and "utc" not in line.lower():
                naive.append(f"{p.relative_to(root)}:{i}")
    if naive:
        warns.append(f"CO03  {len(naive)} 处时间未显式 UTC（如 {naive[0]}）")

    # CO04 归属字段：多表 SQL 是否都有 user_id/tenant_id
    sqls = [p for p in files if p.suffix == ".sql"]
    if sqls:
        text = "\n".join(p.read_text("utf-8", errors="ignore") for p in sqls)
        tables = re.findall(r"(?i)create\s+table\s+(?:if\s+not\s+exists\s+)?([a-z_][a-z0-9_]*)", text)
        business = [t for t in tables if t not in ("migrations", "schema_migrations", "users")]
        if business and not re.search(r"(?i)user_id|tenant_id|owner_id", text):
            fails.append(f"CO04  {len(business)} 张业务表但没有归属字段（user_id/tenant_id）")

    # CO05 错误码
    if not re.search(r"(?i)code\s*[:=]\s*['\"][A-Z_]{3,}", "\n".join(
            p.read_text("utf-8", errors="ignore") for p in files[:40])):
        warns.append("CO05  没看到机器可读的错误码（客户端无法按类型处理失败）")

    # CO06 命名漂移：同一概念多种写法
    words = {}
    for p in files:
        for w in re.findall(r"\b(order|bill|purchase)\w*\b", p.read_text("utf-8", errors="ignore"), re.I):
            words[w.lower()] = words.get(w.lower(), 0) + 1
    variants = {k for k in words if k in ("order", "bill", "purchase")}
    if len(variants) >= 3:
        warns.append(f"CO06  同一概念出现多种叫法：{'、'.join(sorted(variants))}（建议统一）")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项违反全局不变量。先统一，再往下写。")
        return 1
    print("[PASS] 未发现全局漂移。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
