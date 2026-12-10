#!/usr/bin/env python3
"""接口契约检查 —— AC01–AC08（纯标准库）。

真团队的接口不是「能通就行」，而是「八维都说得清」。
没有 API.md 就开写接口，等于把契约藏在实现里——前端只能猜，测试只能试。

用法: python3 api_contract_check.py [--root DIR]
退出码: 0 通过 / 1 不通过 / 2 参数 / 3 没有接口（不适用）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CANDS = ["API.md", "docs/API.md", "api/API.md"]
CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".java"}
SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}
ROUTE = re.compile(r"""(?i)(app|router)\.(get|post|put|patch|delete)\s*\(\s*['"]([^'"]+)['"]""")
DIMS = ["资源", "方法", "状态码", "命名", "分页", "筛选", "错误", "兼容"]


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


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    files = [p for p in root.rglob("*") if p.suffix in CODE_EXT and p.is_file()
             and not (SKIP & set(p.parts))]
    routes = []
    for p in files:
        for m in ROUTE.finditer(p.read_text("utf-8", errors="ignore")):
            routes.append((m.group(2).upper(), m.group(3), str(p.relative_to(root))))

    path = next((root / c for c in CANDS if (root / c).exists()), None)
    if not path:
        if not routes:
            print("[N/A] 没有接口（也没有 API.md）")
            return 3
        print(f"[FAIL] AC01  {len(routes)} 个接口但缺 `API.md`")
        print("       后果：前端只能猜契约，测试只能试。模板见 templates/handoff/API.md")
        return 1

    text = path.read_text("utf-8", errors="ignore")
    fails, warns = [], []

    # AC02 八维齐全且填了结论
    for d in DIMS:
        row = next((l for l in text.splitlines() if l.strip().startswith("|") and d in l), None)
        if not row:
            fails.append(f"AC02  八维缺「{d}」一行")
        else:
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) >= 3 and not cells[-1]:
                fails.append(f"AC02  「{d}」没有填结论")

    # AC03 端点清单
    m = re.search(r"##\s*端点清单(.*?)(\n##|\Z)", text, re.S)
    rows = []
    if m:
        rows = [l for l in m.group(1).splitlines()
                if l.strip().startswith("|") and "---" not in l and "方法" not in l]
    if routes and not rows:
        warns.append("AC03  API.md 没有端点清单（代码里有 "
                     f"{len(routes)} 个路由）")

    # AC04 列表端点必须有分页
    list_routes = [r for r in routes if r[0] == "GET" and ":" not in r[1] and "{" not in r[1]]
    if list_routes and not re.search(r"(?i)limit|page|cursor|offset", text):
        fails.append(f"AC04  {len(list_routes)} 个列表端点，但契约里没有分页约定")

    # AC05 写操作要有幂等
    writes = [r for r in routes if r[0] in ("POST", "PUT", "PATCH")
              and any(k in r[1].lower() for k in ("order", "pay", "charge", "refund", "submit"))]
    if writes and not re.search(r"(?i)幂等|idempoten|Idempotency-Key", text):
        fails.append(f"AC05  {len(writes)} 个写操作（下单/支付类）没有幂等约定")

    # AC06 错误码表
    if not re.search(r"(?i)错误码|error\s*code", text):
        fails.append("AC06  没有错误码表（客户端不知道该怎么处理失败）")

    # AC07 方法语义：用 POST 做删除
    bad_post = [r for r in routes if r[0] == "POST" and re.search(r"(?i)delete|remove", r[1])]
    if bad_post:
        warns.append(f"AC07  {bad_post[0][1]} 用 POST 做删除（DELETE 更清晰）")

    # AC08 版本策略
    if not re.search(r"(?i)/v\d|版本|version", text):
        warns.append("AC08  没有版本策略（以后改接口会打断调用方）")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。接口契约不完整，前端与测试无法独立工作。")
        return 1
    print("[PASS] 接口契约八维齐全。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
