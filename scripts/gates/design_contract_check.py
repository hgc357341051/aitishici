#!/usr/bin/env python3
"""设计库数据契约检查 —— DC01–DC12（纯标准库）。

为什么需要它：
    设计库是「AI 读的数据」，不是「人看的文档」。数据一旦自相矛盾，
    下游 agent 会照着矛盾的结论做，而且**不会有任何报错**。
    这个脚本把「不能自相矛盾」写成可执行断言。

机制参考 外部设计决策表的语义契约与真实对比度计算
与 行业反模式注册表（规则元数据单一来源）。

检查项:
    DC01 六个库文件可解析，顶层是数组
    DC02 每条记录必填字段齐全
    DC03 id 全库唯一
    DC04 条数与 index.json 的 counts / total 一致
    DC05 配色声明对比度与**重算值**一致（容差 0.05），且达 WCAG 下限
    DC06 danger 不许是绿色（色相 90–160）
    DC07 severity 枚举合法（P0/P1/P2/P3）
    DC08 反模式必须给出替代程序，且不能与「为什么」同义重复
    DC09 度量必须有 source 出处 + fix 怎么改
    DC10 方向必须有 pitfalls（自带反面）与 richness（丰盛感来源）
    DC11 字体对的字号比 ≥1.2
    DC12 不许出现占位文本 / 空串

用法:
    python3 design_contract_check.py                 # 检查包内 design/library
    python3 design_contract_check.py --lib <dir>
    python3 design_contract_check.py --json

退出码: 0 全过 / 1 有 FAIL / 3 找不到设计库（不适用）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SEV_OK = {"P0", "P1", "P2", "P3"}
# 只判「整格就是一个占位符」的情况。
# 不能用子串匹配：「占位图」「lorem ipsum」是正经的反模式内容，子串匹配会全判成违规（踩过）。
PLACEHOLDER_EXACT = {"todo", "tbd", "fixme", "xxx", "n/a", "na", "...", "…",
                     "-", "—", "待填", "待定", "待补充", "占位", "null", "none"}

# 每个库文件的必填字段
REQUIRED = {
    "measures.json": ["id", "domain", "rule", "threshold", "how", "severity"],
    "antipatterns.json": ["id", "era", "domain", "name", "why", "replace", "severity"],
    "styles.json": ["id", "name", "era", "keywords", "palette", "type",
                    "moves", "avoid", "bestFor", "avoidFor"],
    "palettes.json": ["id", "name", "mode", "mood", "industries", "colors", "contrast"],
    "type-pairs.json": ["id", "display", "body", "ratio", "use"],
    "ux-rules.json": ["id", "domain", "rule", "why", "check", "severity"],
    "layout-recipes.json": ["id", "name", "when", "structure", "family"],
    "industries.json": ["id", "name", "mustHave", "conventions", "palette", "avoid"],
    "directions.json": ["id", "name", "idea", "sectors", "tones", "composition",
                        "typography", "colour", "imagery", "motion",
                        "richness", "pitfalls", "avoid"],
    "metrics.json": ["id", "domain", "name", "threshold", "how", "severity",
                     "source", "fix"],
}

# palettes.color 里必须有、且必须达标的语义对
CONTRAST_PAIRS = [
    ("text", "bg", 4.5),
    ("textMuted", "bg", 4.5),
    ("primaryFg", "primary", 4.5),
    ("primary", "bg", 3.0),
]
CONTRAST_KEYS = {
    ("text", "bg"): "textOnBg",
    ("textMuted", "bg"): "mutedOnBg",
    ("primaryFg", "primary"): "primaryFgOnPrimary",
    ("primary", "bg"): "primaryOnBg",
}

HEX6 = re.compile(r"^#(?:[0-9a-fA-F]{6})$")


# ── WCAG 对比度（真实计算，不估计）──────────────────────────────

def _srgb(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hexcolor: str) -> float:
    h = hexcolor.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.2126 * _srgb(r) + 0.7152 * _srgb(g) + 0.0722 * _srgb(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def hue_of(hexcolor: str) -> float:
    h = hexcolor.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0:
        return -1.0
    if mx == r:
        hu = ((g - b) / d) % 6
    elif mx == g:
        hu = (b - r) / d + 2
    else:
        hu = (r - g) / d + 4
    return hu * 60


# ── 主检查 ──────────────────────────────────────────────────────

class Report:
    def __init__(self):
        self.fails = []
        self.notes = []

    def fail(self, code, where, msg, fix):
        self.fails.append({"code": code, "where": where, "msg": msg, "fix": fix})

    def note(self, msg):
        self.notes.append(msg)


def find_library(explicit=None):
    if explicit:
        return Path(explicit).expanduser().resolve()
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent / "design" / "library",       # templates/gates → templates/design/library
        here.parent / "design" / "library",
        Path.cwd() / "templates" / "design" / "library",
        Path.cwd() / "scripts" / "design" / "library",
        Path.cwd(),
    ]
    for c in candidates:
        if (c / "styles.json").exists() and (c / "index.json").exists():
            return c
    return None


def load_all(lib: Path, rep: Report) -> dict:
    out = {}
    for fname in REQUIRED:
        p = lib / fname
        if not p.exists():
            rep.fail("DC01", fname, "文件不存在", "补该文件，或从 REQUIRED 里删掉它的声明")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            rep.fail("DC01", fname, f"JSON 解析失败：{e}", "修 JSON 语法")
            continue
        if isinstance(data, dict):
            for key in ("metrics", "measures", "directions", "items", "rows"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if not isinstance(data, list):
            rep.fail("DC01", fname, "顶层不是数组", "改成数组（元信息放 index.json）")
            continue
        out[fname] = data
    return out


def check_fields(fname, rows, rep: Report):
    need = REQUIRED[fname]
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            rep.fail("DC02", f"{fname}[{i}]", "记录不是对象", "改成对象")
            continue
        rid = r.get("id") or f"[{i}]"
        for k in need:
            if k not in r or r[k] in ("", None, [], {}):
                rep.fail("DC02", f"{fname} · {rid}", f"缺少必填字段 {k}",
                         f"补 {k}；拿不准就说明为什么这个字段不适用")


def check_ids(lib_data, rep: Report):
    seen = {}
    for fname, rows in lib_data.items():
        for r in rows:
            if not isinstance(r, dict) or "id" not in r:
                continue
            rid = str(r["id"])
            if rid in seen and seen[rid] != fname:
                rep.fail("DC03", f"{fname} · {rid}", f"id 与 {seen[rid]} 冲突",
                         "换一个更具体的 id，不要跨库复用")
            seen.setdefault(rid, fname)
        ids = [str(r.get("id")) for r in rows if isinstance(r, dict) and r.get("id")]
        dup = {x for x in ids if ids.count(x) > 1}
        for d in sorted(dup):
            rep.fail("DC03", f"{fname} · {d}", f"同库内 id 重复 {ids.count(d)} 次",
                     "删掉重复记录或改 id")


def check_counts(lib: Path, lib_data, rep: Report):
    idx_p = lib / "index.json"
    if not idx_p.exists():
        rep.fail("DC04", "index.json", "不存在", "补 index.json，它是 --stats 与 P10 的唯一来源")
        return
    idx = json.loads(idx_p.read_text(encoding="utf-8"))
    counts = idx.get("counts") or {}
    name_map = {
        "measures": "measures.json", "antipatterns": "antipatterns.json",
        "styles": "styles.json", "palettes": "palettes.json",
        "type-pairs": "type-pairs.json", "ux-rules": "ux-rules.json",
        "layout-recipes": "layout-recipes.json", "industries": "industries.json",
        "directions": "directions.json", "metrics": "metrics.json",
    }
    total = 0
    for key, fname in name_map.items():
        rows = lib_data.get(fname)
        if rows is None:
            if key in counts:
                rep.fail("DC04", f"index.json · {key}",
                         f"声明 {counts[key]} 条，但 {fname} 缺失",
                         "补文件，或从 counts 里删掉这一项")
            continue
        actual = len(rows)
        total += actual
        if key in counts and counts[key] != actual:
            rep.fail("DC04", f"index.json · {key}",
                     f"声明 {counts[key]} 条，实际 {actual} 条",
                     "改 index.json 的数字（不要删数据来迁就数字）")
        elif key not in counts:
            rep.fail("DC04", f"index.json · 缺 {key}",
                     f"{fname} 有 {actual} 条但 index 未登记",
                     f"在 counts 里加 \"{key}\": {actual}")
    if "total" in idx and idx["total"] != total:
        rep.fail("DC04", "index.json · total",
                 f"声明 {idx['total']}，实际合计 {total}",
                 "重算 total")


def check_contrast(lib_data, rep: Report):
    rows = lib_data.get("palettes.json") or []
    for r in rows:
        rid = r.get("id", "?")
        colors = r.get("colors") or {}
        declared = r.get("contrast") or {}
        for fg, bg, floor in CONTRAST_PAIRS:
            if fg not in colors or bg not in colors:
                rep.fail("DC05", f"palettes · {rid}", f"缺少颜色 {fg}/{bg}",
                         "补这对语义色，否则前端只能猜")
                continue
            if not HEX6.match(str(colors[fg])) or not HEX6.match(str(colors[bg])):
                rep.fail("DC05", f"palettes · {rid}",
                         f"{fg}/{bg} 不是 6 位 hex：{colors[fg]} / {colors[bg]}",
                         "统一成 #RRGGBB；对比度算不出来就等于没校验")
                continue
            real = contrast_ratio(colors[fg], colors[bg])
            key = CONTRAST_KEYS[(fg, bg)]
            if key in declared:
                gap = abs(float(declared[key]) - real)
                if gap > 0.05:
                    rep.fail("DC05", f"palettes · {rid}",
                             f"{key} 声明 {declared[key]}，重算 {real}（差 {gap:.2f}）",
                             f"把 {key} 改成 {real}")
            if real < floor:
                rep.fail("DC05", f"palettes · {rid}",
                         f"{fg} 在 {bg} 上只有 {real}:1（下限 {floor}:1）",
                         f"调深 {fg} 或调浅 {bg}，到 {floor}:1 以上")


def check_danger_hue(lib_data, rep: Report):
    for r in lib_data.get("palettes.json") or []:
        rid = r.get("id", "?")
        danger = (r.get("colors") or {}).get("danger")
        if not danger or not HEX6.match(str(danger)):
            continue
        hu = hue_of(danger)
        if 90 <= hu <= 160:
            rep.fail("DC06", f"palettes · {rid}",
                     f"danger 用了绿色色相 {hu:.0f}°：{danger}",
                     "danger 必须是红/橙系（色相 0–40 或 340–360），否则会和 success 混淆")


def check_anti_replace(lib_data, rep: Report):
    for r in lib_data.get("antipatterns.json") or []:
        rid = r.get("id", "?")
        why = str(r.get("why", "")).strip()
        rep_text = str(r.get("replace", "")).strip()
        if not rep_text:
            rep.fail("DC08", f"antipatterns · {rid}", "只说了错，没给替代程序",
                     "补 replace：说清换成什么，而不是只说「别这样」")
            continue
        if rep_text == why:
            rep.fail("DC08", f"antipatterns · {rid}",
                     "replace 与 why 完全相同", "replace 要写可执行的替代做法")


def check_metrics(lib_data, rep: Report):
    for r in lib_data.get("metrics.json") or []:
        rid = r.get("id", "?")
        src = str(r.get("source", "")).strip()
        if not src or len(src) < 6:
            rep.fail("DC09", f"metrics · {rid}", "没有可核对的出处",
                     "写清来自哪份研究/哪条标准；出处不明的数字不许当门禁")
        fix = str(r.get("fix", "")).strip()
        if len(fix) < 6:
            rep.fail("DC09", f"metrics · {rid}", "fix 太短或为空",
                     "写清怎么改，要具体到改哪个值")
        if r.get("how") not in ("static", "dom", "manual"):
            rep.fail("DC09", f"metrics · {rid}", f"how 非法：{r.get('how')}",
                     "只能是 static / dom / manual（决定它能不能被脚本判）")


def check_directions(lib_data, rep: Report):
    for r in lib_data.get("directions.json") or []:
        rid = r.get("id", "?")
        if len(str(r.get("pitfalls", "")).strip()) < 20:
            rep.fail("DC10", f"directions · {rid}", "pitfalls 太短",
                     "写清这个方向会怎么失败——方向自带反面才不会被执行成模板")
        if len(str(r.get("richness", "")).strip()) < 8:
            rep.fail("DC10", f"directions · {rid}", "richness 缺失",
                     "写清丰盛感来自哪里（反「thin 设计」）")
        for need in (r.get("needs") or []):
            if need not in ("photography", "interface", "product-photo", "footage"):
                rep.fail("DC10", f"directions · {rid}", f"needs 里的 {need} 不在枚举内",
                         "只能是 photography / interface / product-photo / footage")


def check_type_ratio(lib_data, rep: Report):
    for r in lib_data.get("type-pairs.json") or []:
        rid = r.get("id", "?")
        try:
            ratio = float(r.get("ratio", 0))
        except (TypeError, ValueError):
            rep.fail("DC11", f"type-pairs · {rid}", "ratio 不是数字", "写成 1.25 这样的小数")
            continue
        if ratio < 1.2:
            rep.fail("DC11", f"type-pairs · {rid}",
                     f"字号比 {ratio} < 1.2，标题和正文会糊在一起",
                     "标题字号提到正文的 1.25 倍以上")


def check_placeholder(lib_data, rep: Report):
    for fname, rows in lib_data.items():
        for r in rows:
            if not isinstance(r, dict):
                continue
            rid = r.get("id", "?")
            for k, v in r.items():
                if not isinstance(v, str):
                    continue
                if v.strip().lower() in PLACEHOLDER_EXACT:
                    rep.fail("DC12", f"{fname} · {rid} · {k}",
                             f"整格是占位符「{v.strip()}」", "补真实内容或删掉这个字段")


def check_severity(lib_data, rep: Report):
    for fname, rows in lib_data.items():
        for r in rows:
            if not isinstance(r, dict) or "severity" not in r:
                continue
            if r["severity"] not in SEV_OK:
                rep.fail("DC07", f"{fname} · {r.get('id', '?')}",
                         f"severity 非法：{r['severity']}", "只能是 P0 / P1 / P2 / P3")


def main(argv):
    args = argv[1:]
    lib = None
    if "--lib" in args:
        i = args.index("--lib")
        if i + 1 < len(args):
            lib = args[i + 1]
    lib_path = find_library(lib)
    if lib_path is None:
        print("[SKIP] 找不到设计库（需要 styles.json + index.json 同目录）")
        return 3

    if "--json" not in args:
        print(f"设计库数据契约  lib={lib_path}")
    rep = Report()
    lib_data = load_all(lib_path, rep)
    for fname, rows in lib_data.items():
        check_fields(fname, rows, rep)
    check_ids(lib_data, rep)
    check_counts(lib_path, lib_data, rep)
    check_contrast(lib_data, rep)
    check_danger_hue(lib_data, rep)
    check_anti_replace(lib_data, rep)
    check_metrics(lib_data, rep)
    check_directions(lib_data, rep)
    check_type_ratio(lib_data, rep)
    check_placeholder(lib_data, rep)
    check_severity(lib_data, rep)

    if "--json" in args:
        total = sum(len(v) for v in lib_data.values())
        print(json.dumps({"lib": str(lib_path), "files": len(lib_data),
                          "records": total, "fails": rep.fails},
                         ensure_ascii=False, indent=2))
        return 1 if rep.fails else 0

    if not rep.fails:
        total = sum(len(v) for v in lib_data.values())
        print(f"\n[PASS] {len(lib_data)} 个库 / {total} 条记录，契约全过。")
        print("       对比度是按 hex 真实重算的，不是读声明值。")
        return 0

    by_code = {}
    for f in rep.fails:
        by_code.setdefault(f["code"], []).append(f)
    for code in sorted(by_code):
        items = by_code[code]
        print(f"\n[FAIL] {code} · {len(items)} 处")
        for f in items[:12]:
            print(f"   {f['where']}")
            print(f"     {f['msg']}")
            print(f"     修：{f['fix']}")
        if len(items) > 12:
            print(f"   …另有 {len(items) - 12} 处同类")
    print(f"\n合计 {len(rep.fails)} 处 FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
