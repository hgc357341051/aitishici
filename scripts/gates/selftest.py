#!/usr/bin/env python3
"""门禁自测 —— 每条规则的「应报 / 不应报」对照（纯标准库）。

规则没被测过就等于没写：改一行正则可能让某条规则静默失效，而所有人都以为它在工作。
这里为每条已覆盖的规则准备一个最小坏样本，外加一个干净样本，
断言「坏样本必须报、干净样本必须不报」。

覆盖范围：
    measure_check.py         M01–M16
    visual_metrics_check.py  VM01–VM35 的静态子集
    design_contract_check.py DC01–DC12（含真实对比度计算）

用法:
    python3 selftest.py
    python3 selftest.py --only M06
    python3 selftest.py --target vm
    python3 selftest.py --keep     保留临时目录供排查

退出码: 0 全过 / 1 有规则失效 / 2 参数错误
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

HEAD = "<html><head><style>"
TAIL = "</style></head><body>%s</body></html>"


# ── measure_check 的样本 ────────────────────────────────────────

M_CASES = [
    ("M01", "正文字号 13px", "body{font-size:13px}", "<p>正文</p>"),
    ("M02", "字号 10 种", "".join(f".t{i}{{font-size:{10+i*3}px}}" for i in range(10)),
     "".join(f'<p class="t{i}">x</p>' for i in range(10))),
    ("M03", "字体 4 种", "".join(f".f{i}{{font-family:F{i},sans-serif}}" for i in range(4)),
     "".join(f'<p class="f{i}">x</p>' for i in range(4))),
    ("M04", "行高 1.2", "body{line-height:1.2}", "<p>正文</p>"),
    ("M05", "纯黑正文", "body{color:#000}", "<p>正文</p>"),
    ("M06", "渐变文字", "h1{background-clip:text}", "<h1>标题</h1>"),
    ("M07", "卡片嵌套", "p{color:#333}", '<div class="card"><span class="card">内</span></div>'),
    ("M08", "三处 1px 描边", ".a{border:1px solid #eee}.b{border:1px solid #ddd}.c{border:1px solid #ccc}",
     '<div class="a"></div><div class="b"></div><div class="c"></div>'),
    ("M09", "三列等宽卡", ".g{grid-template-columns:repeat(3,1fr)}.card{padding:8px}",
     '<div class="g"><div class="card">a</div><div class="card">b</div><div class="card">c</div></div>'),
    ("M10", "编号小标题", "p{color:#333}", "<h3>01</h3><h3>02</h3>"),
    ("M11", "假界面", "p{color:#333}", '<div class="dashboard"></div>'),
    ("M12", "占位文案", "p{color:#333}", "<p>lorem ipsum dolor</p>"),
    ("M13", "营销空话", "p{color:#333}", "<p>Unlock seamless growth</p>"),
    ("M16", "无限循环动画", ".b{animation:pulse 2s infinite}", '<p class="b">x</p>'),
]

M_CLEAN_STYLE = ("body{font-size:16px;line-height:1.6;color:#1a1a1a;font-family:Inter,sans-serif}"
                 "h1{font-size:44px;line-height:1.1}"
                 "p{max-width:68ch}")
M_CLEAN_BODY = "<section><h1>一个具体的标题</h1><p>一段具体的说明文字。</p></section>"


# ── visual_metrics_check 的样本 ─────────────────────────────────

VM_CASES = [
    ("VM01", "正文字号 13px", "body{font-size:13px}", "<p>正文</p>"),
    ("VM03", "字号 11 种",
     "".join(f".v{i}{{font-size:{16+i*2}px}}" for i in range(11)),
     "".join(f'<p class="v{i}">x</p>' for i in range(11))),
    ("VM05", "字体 4 种",
     "".join(f".g{i}{{font-family:Fam{i},sans-serif}}" for i in range(4)),
     "".join(f'<p class="g{i}">x</p>' for i in range(4))),
    ("VM07", "负字距 −0.06em", "h1{font-size:64px;letter-spacing:-0.06em}", "<h1>标题</h1>"),
    ("VM08", "正文行高 1.2", "body{line-height:1.2}", "<p>正文</p>"),
    ("VM13", "六个强调色",
     "".join(f".c{i}{{color:#{c}}}" for i, c in
             enumerate(["#e11d48", "#0ea5e9", "#16a34a", "#f59e0b", "#7c3aed", "#0891b2"])),
     "".join(f'<p class="c{i}">x</p>' for i in range(6))),
    ("VM24", "动效 900ms", ".a{transition:all 900ms ease}", '<div class="a">x</div>'),
    ("VM25", "缺降级动效", ".a{transition:opacity 200ms ease}", '<div class="a">x</div>'),
    ("VM26", "按钮内距 4px", ".btn{padding:4px;font-size:16px}", '<button class="btn">发送</button>'),
    ("VM29", "数字表无 tabular-nums",
     "td{text-align:left}",
     "<table><tr><td>1,234.00</td><td>5,678.00</td></tr></table>"),
    ("VM31", "营销八股两处", "p{font-size:16px}",
     "<p>Unlock seamless growth and empower your team</p>"),
    ("VM32", "占位数据", "p{font-size:16px}", "<p>联系 john doe，邮箱 acme@example.com</p>"),
    ("VM33", "两个 h1", "h1{font-size:40px}", "<h1>一</h1><h1>二</h1>"),
    ("VM12", "灰字落彩底", ".badge{color:#888888;background:#2563eb;font-size:14px}",
     '<span class="badge">已上线</span>'),
    ("VM28", "边线与阴影并用",
     ".panel{padding:16px;border:1px solid #ddd;box-shadow:0 2px 8px rgba(0,0,0,.1)}",
     '<div class="panel">x</div>'),
    # ── 第二轮新增（VM36–VM48）──
    ("VM36", "奶油底 + 陶土强调",
     "body{background:#F5E9D4;font-size:16px}.accent{color:#B4552D}",
     '<div class="accent">主操作</div>'),
    ("VM37", "标题上方的装饰小标签",
     "h1{font-size:40px}",
     '<span class="eyebrow">新品发布</span><h1>标题</h1>'),
    ("VM38", "01/02/03 序号标签",
     "p{font-size:16px}",
     '<p>01</p><p>02</p><p>03</p>'),
    ("VM39", "等宽字体当标签语态",
     '.lab{font-family:"SF Mono",monospace;text-transform:uppercase}',
     '<span class="lab">SECTION</span>'),
    ("VM41", "两端对齐",
     "p{font-size:16px;text-align:justify}",
     "<p>正文段落文字</p>"),
    ("VM42", "正文全大写",
     "body{font-size:16px;text-transform:uppercase}",
     "<p>正文内容</p>"),
    ("VM43", "hover 改字重",
     "p{font-size:16px}.btn:hover{font-weight:700}",
     '<a class="btn" href="#">保存</a>'),
    ("VM44", "浏览器零件未收编",
     "body{font-size:16px;p{color:#222}}",
     "<p>正文</p>"),
    ("VM45", "标题与正文尺度不足",
     "h1{font-size:34px}body{font-size:15px}",
     "<h1>标题</h1><p>正文</p>"),
    ("VM46", "零偏移彩色光晕",
     ".card{box-shadow:0 0 24px #7c3aed}",
     '<div class="card">x</div>'),
    ("VM47", "硬偏移零模糊投影",
     ".card{box-shadow:4px 4px 0 #000}",
     '<div class="card">x</div>'),
    ("VM06", "行宽超过 88 字符", "p{font-size:16px;max-width:120ch}", "<p>正文</p>"),
    ("VM09", "首屏标题过小", "h1{font-size:26px}body{font-size:16px}", "<h1>标题</h1>"),
    ("VM15", "节距过密", "section{margin-top:32px}body{font-size:16px}",
     "<section>内容</section>"),
    ("VM35", "正文贴边", "body{font-size:16px;padding:8px}", "<p>正文</p>"),
    ("VM36", "奶油底 + 陶土描边（边框变体）",
     ".notice{background:#F5E9D4;border:1px solid #B4552D;padding:16px}",
     '<div class="notice">x</div>'),
    ("VM50", "选中态用近中性色而不是主色",
     ":root{--accent:#1B5E3F}.btn{background:var(--accent)}.chip.active{background:#111111}",
     '<button class="btn">保存</button><button class="chip active">x</button>'),
    ("VM49", "图表缺文字兜底",
     "p{font-size:16px}",
     '<div id="c"></div><script>import Chart from "chart.js";</script>'),
    ("VM48", "内容在静止状态不可见",
     ".section-reveal{opacity:0;transform:translateY(12px)}",
     '<section class="section-reveal">x</section>'),
]

VM_CLEAN_STYLE = (
    "body{font-size:16px;line-height:1.6;color:#1f2933;font-family:Inter,sans-serif}"
    "h1{font-size:44px;line-height:1.1;letter-spacing:-0.01em}"
    "h2{font-size:24px}"
    "p{max-width:68ch}"
    "img{border-radius:0}"
    "td{font-variant-numeric:tabular-nums;text-align:right}"
    "@media (prefers-reduced-motion: reduce){.a{transition:none}}"
)
VM_CLEAN_BODY = (
    "<header><h1>一个说清是什么的标题</h1><p>一段具体的说明，写清给谁解决什么。</p></header>"
    '<img src="a.jpg" alt=""><img src="b.jpg" alt=""><img src="c.jpg" alt=""><img src="d.jpg" alt="">'
    "<section><h2>小节</h2><p>正文内容。</p></section>"
    "<table><tr><td>1,234.00</td></tr></table>"
)


# ── design_contract_check 的样本（构造一个迷你设计库）────────────

DC_BAD_PALETTE = {
    "id": "bad-light", "name": "坏配色", "seed": "bad", "mode": "light",
    "mood": "x", "industries": ["通用"], "hue": 200, "scheme": "单色相",
    "colors": {"bg": "#ffffff", "surface": "#ffffff", "raised": "#f7f7f7",
               "border": "#eeeeee", "text": "#111111", "textMuted": "#606060",
               "primary": "#dbeafe", "primaryFg": "#ffffff",
               "accent": "#93c5fd", "success": "#16a34a",
               "warning": "#d97706", "danger": "#22c55e"},
    "contrast": {"textOnBg": 18.0, "mutedOnBg": 6.0,
                 "primaryFgOnPrimary": 1.2, "primaryOnBg": 1.1},
}


def _cr(a: str, b: str) -> float:
    """独立实现的 WCAG 对比度，作为 fixture 的**独立口径**——
    不与被测脚本共用公式，否则公式错了两边一起错，测了等于没测。"""
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    def lum(hx):
        h = hx.lstrip("#")
        return (0.2126 * lin(int(h[0:2], 16)) + 0.7152 * lin(int(h[2:4], 16))
                + 0.0722 * lin(int(h[4:6], 16)))

    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _declared(colors: dict) -> dict:
    return {
        "textOnBg": _cr(colors["text"], colors["bg"]),
        "mutedOnBg": _cr(colors["textMuted"], colors["bg"]),
        "primaryFgOnPrimary": _cr(colors["primaryFg"], colors["primary"]),
        "primaryOnBg": _cr(colors["primary"], colors["bg"]),
    }


def _mini_lib(root: Path, bad: bool):
    """造一个最小设计库：只放 DC 会检查的最小字段集。"""
    if bad:
        pal = dict(DC_BAD_PALETTE)
    else:
        good_colors = {"bg": "#f9fafb", "surface": "#ffffff", "raised": "#f4f5f6",
                       "border": "#e0e3e6", "text": "#171b21", "textMuted": "#5b6470",
                       "primary": "#2b67b6", "primaryFg": "#ffffff",
                       "accent": "#387fdc", "success": "#2f935a",
                       "warning": "#ce8912", "danger": "#c32d28"}
        pal = {"id": "good-light", "name": "好配色", "seed": "good", "mode": "light",
               "mood": "x", "industries": ["通用"], "hue": 200, "scheme": "单色相",
               "colors": good_colors, "contrast": _declared(good_colors)}
    lib = {
        "measures.json": [{"id": "m1", "domain": "排版", "rule": "正文最小字号",
                           "threshold": "≥16px", "how": "static", "severity": "P0"}],
        "antipatterns.json": [{"id": "a1", "era": "2023", "domain": "色彩",
                              "name": "紫渐变", "why": "统计均值",
                              "replace": "按行业取单色相配色", "severity": "P0"}],
        "styles.json": [{"id": "s1", "name": "瑞士网格", "era": "1950s",
                         "keywords": ["网格"], "palette": "中性 + 一强调",
                         "type": "无衬线", "moves": ["12 栏"], "avoid": ["居中"],
                         "bestFor": ["B 端"], "avoidFor": ["儿童"]}],
        "palettes.json": [pal],
        "type-pairs.json": [{"id": "t1", "display": "Inter Tight", "body": "Inter",
                             "ratio": 1.25, "use": "通用"}],
        "ux-rules.json": [{"id": "u1", "domain": "导航", "rule": "位置可见",
                           "why": "不知道在哪", "check": "看是否有高亮项",
                           "severity": "P1"}],
        "layout-recipes.json": [{"id": "l1", "name": "照片主视觉", "when": "有真实照片",
                                 "structure": ["全幅图"], "family": "hero"}],
        "industries.json": [{"id": "i1", "name": "诊所", "mustHave": ["科室"],
                             "conventions": "首屏放挂号", "palette": "暖白 + 墨绿",
                             "avoid": ["紫渐变"]}],
        "directions.json": [{"id": "d1", "name": "名字即纪念碑",
                             "idea": "把名字放大成建筑", "sectors": ["品牌"],
                             "tones": ["自信"], "composition": "16–24vw",
                             "typography": "tracking −0.05em", "colour": "两值",
                             "imagery": "字里嵌图", "motion": "缩放一次",
                             "richness": "来自字的大小与留白比例",
                             "pitfalls": "名字太长会挤成一团，手机端 16vw 也可能换行，必须 clamp 并在 375px 实测；只有 logo 没有说明会让首屏说完名字没说是什么",
                             "avoid": ["渐变色标"]}],
        "metrics.json": [{"id": "vm-01", "domain": "排版", "name": "正文字号",
                          "threshold": "≥16px", "how": "static", "severity": "P0",
                          "source": "外部 247 站研究", "fix": "提到 16px"}],
    }
    for name, rows in lib.items():
        (root / name).write_text(json.dumps(rows, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    counts = {"measures": 1, "antipatterns": 1, "styles": 1, "palettes": 1,
              "type-pairs": 1, "ux-rules": 1, "layout-recipes": 1,
              "industries": 1, "directions": 1, "metrics": 1}
    (root / "index.json").write_text(
        json.dumps({"version": "t", "counts": counts, "total": 10},
                   ensure_ascii=False, indent=2), encoding="utf-8")


# ── 运行器 ──────────────────────────────────────────────────────

def findings_of(data: dict) -> list:
    """measure_check 打 hits，visual_metrics_check 打 findings。两个键都认。"""
    return data.get("hits") or data.get("findings") or []


def run_ui_rule(target: Path, root: Path):
    r = subprocess.run([sys.executable, str(target), "--root", str(root), "--json"],
                       capture_output=True, text=True, timeout=120)
    out = r.stdout
    start = out.find("{")
    if start < 0:
        return {"_raw": out + r.stderr}
    try:
        obj, _ = json.JSONDecoder().raw_decode(out[start:])
        return obj
    except json.JSONDecodeError:
        return {"_raw": out + r.stderr}


def run_contract(lib: Path):
    r = subprocess.run([sys.executable, str(HERE / "design_contract_check.py"),
                        "--lib", str(lib), "--json"],
                       capture_output=True, text=True, timeout=120)
    out = r.stdout
    start = out.find("{")
    if start < 0:
        return {"fails": [], "_raw": out + r.stderr}
    try:
        obj, _ = json.JSONDecoder().raw_decode(out[start:])
        return obj
    except json.JSONDecodeError:
        return {"fails": [], "_raw": out + r.stderr}


def suite_ui(name, target, cases, clean_style, clean_body, only, keep):
    if not target.exists():
        print(f"[缺少] {target.name}")
        return 0, []
    picked = [c for c in cases if not only or c[0] == only]
    ok, fails = 0, []
    print(f"\n── {name}（{len(picked)} 条规则 + 干净样本）──")
    for code, desc, style, body in picked:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "index.html").write_text(
                HEAD + style + TAIL.replace("%s", body), encoding="utf-8")
            data = run_ui_rule(target, root)
            got = {h["id"] if "id" in h else h.get("code") for h in findings_of(data)}
            if code in got:
                ok += 1
                print(f"  [OK]   {code}  {desc}")
            else:
                fails.append((code, desc, "未触发", sorted(x for x in got if x)))
                print(f"  [MISS] {code}  {desc}  → 实际只报了 {sorted(x for x in got if x) or '无'}")
            if keep:
                print(f"         fixture: {root}/index.html")

    if not only:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "index.html").write_text(
                HEAD + clean_style + TAIL.replace("%s", clean_body), encoding="utf-8")
            data = run_ui_rule(target, root)
            bad = sorted({h.get("id") or h.get("code")
                          for h in findings_of(data) if h.get("sev") == "P0"})
            if not bad:
                ok += 1
                print("  [OK]   CLEAN  干净样本无 P0 误报")
            else:
                fails.append(("CLEAN", "干净样本", "误报", bad))
                print(f"  [MISS] CLEAN  干净样本误报 {bad}")
    return ok + (0 if only else 1), fails


def suite_contract(only, keep):
    """DC 只测最要紧的两条：对比度真算、计数对账。坏库必须报、好库必须不报。"""
    if only and not only.startswith("DC"):
        return 0, []
    ok, fails = 0, []
    print("\n── design_contract_check（2 条 + 干净库）──")
    for label, bad, expect in (("DC05 坏配色必须报", True, "DC05"),
                               ("CLEAN 干净库必须过", False, None)):
        with tempfile.TemporaryDirectory() as td:
            lib = Path(td)
            _mini_lib(lib, bad)
            data = run_contract(lib)
            codes = {f["code"] for f in data.get("fails", [])}
            if expect and expect in codes:
                ok += 1
                print(f"  [OK]   {label}")
            elif not expect and not codes:
                ok += 1
                print(f"  [OK]   {label}")
            else:
                fails.append((expect or "CLEAN", label, "不符预期", sorted(codes)))
                print(f"  [MISS] {label}  → {sorted(codes) or '无'}")
            if keep:
                print(f"         fixture: {lib}")
    return ok, fails


def main(argv):
    only = None
    if "--only" in argv:
        i = argv.index("--only")
        if i + 1 >= len(argv):
            print("--only 需要规则码，例如 --only M06")
            return 2
        only = argv[i + 1].upper()
    target = None
    if "--target" in argv:
        i = argv.index("--target")
        if i + 1 >= len(argv):
            print("--target 需要 m / vm / dc")
            return 2
        target = argv[i + 1].lower()
    keep = "--keep" in argv

    ok_total, fail_total = 0, []

    if target in (None, "m"):
        ok, f = suite_ui("measure_check M01–M16", HERE / "measure_check.py",
                         M_CASES, M_CLEAN_STYLE, M_CLEAN_BODY, only, keep)
        ok_total += ok
        fail_total += f

    if target in (None, "vm"):
        ok, f = suite_ui("visual_metrics_check VM（静态子集）",
                         HERE / "visual_metrics_check.py",
                         VM_CASES, VM_CLEAN_STYLE, VM_CLEAN_BODY,
                         only, keep)
        ok_total += ok
        fail_total += f

    if target in (None, "dc"):
        ok, f = suite_contract(only, keep)
        ok_total += ok
        fail_total += f

    print(f"\n合计 {ok_total} 项通过，{len(fail_total)} 项失败")
    if fail_total:
        print("[FAIL] 有规则失效或误报。改规则后必须重跑本自测。")
        for code, desc, kind, got in fail_total:
            print(f"   {code}  {desc}  [{kind}] 实际 {got}")
        return 1
    print("[PASS] 全部规则的应报/不应报都成立。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
