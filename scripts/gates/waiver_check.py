#!/usr/bin/env python3
"""豁免登记检查 —— WV01–WV06（纯标准库）。

为什么需要它：
    门禁最容易被绕过的方式不是「调低阈值」，而是「悄悄加个 ignore」。
    一旦豁免可以随嘴说，52 条门禁就退化成 52 条建议。
    这个脚本把「豁免必须留痕」变成可执行断言：谁豁免、为什么、什么时候复审。

机制参考 行业反模式注册表的 scoped-ignore 机制（精确到规则 id + 可继承）与
本项目「失败即停：修，或显式登记豁免」的门禁纪律。

豁免文件：项目根 `WAIVERS.md`（或 `.gates/WAIVERS.md`）

    | ID | Rule | Scope | Why | By | Date | Revisit |
    |----|------|-------|-----|----|------|---------|
    | W1 | E09  | src/api/legacy/** | 历史代码，Q3 重写时才加归属条件 | 高见远 | 2026-10-27 | 2027-01-15 |

检查项:
    WV01 文件存在则可解析；不存在视为「零豁免」直接通过
    WV02 每条必须有合法规则编号（G/E/M/CR/AP/DD/VM/DC/AC/TS/LA/ST/HF/B/L/S/CO/RF/O/D）
    WV03 理由 ≥20 字，且不许是「暂时」「回头再说」这类空话
    WV04 不许豁免 P0 规则（禁用清单硬编码）
    WV05 必须有复审日期，且在 90 天以内
    WV06 豁免总数 ≤5；同日新增 ≤2

用法:
    python3 waiver_check.py
    python3 waiver_check.py --root <项目> --today 2026-12-01
    python3 waiver_check.py --json

退出码: 0 合规 / 1 违规 / 3 无豁免文件（不适用）
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

# P0 规则不许豁免——它们的失败意味着资损、越权或不可用。
NO_WAIVER = {
    "E01", "E02", "E03", "E05", "E07", "E08", "E09", "E10", "E12", "E15",
    "E21", "E22", "E23", "E24", "E25", "E26", "E27", "E28",
    "VM01", "VM02", "VM11", "VM12", "VM25", "VM26", "VM32", "VM34", "VM19",
    "AC01", "AC03", "AC05",
    "B01", "B03",
}

RULE_PREFIX = re.compile(
    r"^(?:G\d{2}|E\d{2}|M\d{2}|CR\d{2}|AP\d{2}|DD\d{2}|VM\d{2}b?|DC\d{2}|"
    r"AC\d{2}|TS\d{2}|LA\d{2}|ST\d{2}|HF\d{2}|B\d{2}|L\d{2}|S\d{2}|"
    r"CO\d{2}|RF\d{2}|O\d{2}|D\d{2})$"
)

FLUFF = ("暂时", "回头再说", "后面再看", "先这样", "时间紧", "来不及",
         "不重要", "应该没事", "以后再说")

COLUMNS = ["id", "rule", "scope", "why", "by", "date", "revisit"]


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
    cwd = Path.cwd()
    for cand in (cwd / "WAIVERS.md", cwd / ".gates" / "WAIVERS.md"):
        if cand.exists():
            return cwd
    here = Path(__file__).resolve()
    home = Path.home().resolve()
    for base in [here.parent, *here.parents[1:]]:
        if base == home or base.parent == base or len(base.parts) <= 2:
            break
        for cand in (base / "WAIVERS.md", base / ".gates" / "WAIVERS.md"):
            if cand.exists():
                return base
    return cwd


def parse_waivers(p: Path) -> list[dict]:
    """解析 Markdown 表格：跳过表头行和分隔行，按列名映射。"""
    rows = []
    header = None
    for raw in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        low = [c.lower() for c in cells]
        if header is None and "rule" in " ".join(low):
            header = low
            continue
        if header is None:
            continue
        rows.append(dict(zip(header, cells)))
    return rows


def parse_date(s: str) -> date | None:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def main(argv):
    args = argv[1:]
    root = None
    if "--root" in args:
        i = args.index("--root")
        if i + 1 < len(args):
            root = args[i + 1]
    today = date.today()
    if "--today" in args:
        i = args.index("--today")
        if i + 1 < len(args):
            d = parse_date(args[i + 1])
            if d:
                today = d

    root_path = find_root(root)
    path = root_path / "WAIVERS.md"
    if not path.exists():
        alt = root_path / ".gates" / "WAIVERS.md"
        if alt.exists():
            path = alt
        else:
            print(f"豁免登记检查  root={root_path}")
            print("[SKIP] 没有 WAIVERS.md —— 视为零豁免。")
            print("       若要豁免，先建文件再登记；口头豁免不算。")
            return 3

    print(f"豁免登记检查  root={root_path}  today={today}")
    rows = parse_waivers(path)
    fails = []

    def fail(code, where, msg, fix):
        fails.append({"code": code, "where": where, "msg": msg, "fix": fix})

    if not rows:
        print("\n[PASS] WAIVERS.md 存在但没有任何豁免记录。")
        return 0

    same_day = 0
    for i, r in enumerate(rows, 1):
        rid = r.get("id") or f"第{i}行"
        rule = (r.get("rule") or "").strip().upper()
        why = (r.get("why") or "").strip()
        rv = r.get("revisit") or ""
        dt = r.get("date") or ""

        # WV02 规则编号合法
        if not rule:
            fail("WV02", rid, "没有填规则编号", "写清豁免的是哪一条（如 E09 / VM13）")
        elif not RULE_PREFIX.match(rule):
            fail("WV02", rid, f"规则编号不合法：{rule}",
                 "用真实编号（G01–G20 / E01–E32 / VM01–VM35 / DC01–DC12 …），不许自创")
        elif rule in NO_WAIVER:
            fail("WV04", rid, f"{rule} 是 P0 规则，不许豁免",
                 "修它，或把该功能整个移除；P0 的失败意味着资损、越权或不可用")

        # WV03 理由够实
        if len(why) < 20:
            fail("WV03", rid, f"理由只有 {len(why)} 字，太短",
                 "写清为什么这次可以不修，以及什么时候会修")
        for f in FLUFF:
            if f in why:
                fail("WV03", rid, f"理由里有空话「{f}」",
                     "换成具体条件：不是「暂时」，而是「等 X 上线后」")
                break

        # WV05 复审日期
        if not rv:
            fail("WV05", rid, "没有复审日期", "补 revisit（≤90 天内）")
        else:
            d = parse_date(rv)
            if d is None:
                fail("WV05", rid, f"复审日期格式不对：{rv}", "用 YYYY-MM-DD")
            elif (d - today).days > 90:
                fail("WV05", rid, f"复审日期 {d} 距今天 {today} 超过 90 天",
                     "缩到 90 天内；久拖的豁免等于永久豁免")
            elif d < today:
                fail("WV05", rid, f"复审日期 {d} 已过期",
                     "要么修掉，要么重新登记并说明为什么还没修")

        if parse_date(dt) == today:
            same_day += 1

    # WV06 总量与当日新增
    if len(rows) > 5:
        fail("WV06", "WAIVERS.md", f"共 {len(rows)} 条豁免（上限 5）",
             "超过 5 条说明在系统性绕过门禁——回去修规则，而不是继续加豁免")
    if same_day > 2:
        fail("WV06", "WAIVERS.md", f"同一天新增 {same_day} 条豁免（上限 2）",
             "一次只豁免一条，逐条说清；批量豁免等于关闭门禁")

    if "--json" in args:
        print(json.dumps({"root": str(root_path), "count": len(rows),
                          "fails": fails}, ensure_ascii=False, indent=2))
        return 1 if fails else 0

    if not fails:
        print(f"\n[PASS] {len(rows)} 条豁免全部合规（编号合法、理由具体、有复审日期、未豁免 P0）。")
        return 0

    print(f"\n[FAIL] {len(fails)} 处")
    for f in fails:
        print(f"   [{f['code']}] {f['where']}")
        print(f"        {f['msg']}")
        print(f"        修：{f['fix']}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
