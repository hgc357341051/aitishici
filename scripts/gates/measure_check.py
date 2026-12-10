#!/usr/bin/env python3
"""视觉阈值静态检查 —— M01–M16（纯标准库）。

设计评审最容易失效的一句话是「这里有点挤」。
这个脚本把能量出来的先量掉：字号、行高、行宽、描边数量、横幅广告式排版、文案空话……

只做**静态可判**的部分；需要渲染才能量的（空屏占比、实际行数、对比度实测）
会以「需浏览器实测」清单列出，不假装检查过。

用法:
    python3 measure_check.py
    python3 measure_check.py --min-sev P0
    python3 measure_check.py --json

退出码: 0 无 P0 / 1 有 P0 / 3 不适用（无界面文件）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor",
        "coverage", "scripts", ".gates"}
UI_EXT = {".html", ".htm", ".css", ".scss", ".vue", ".svelte", ".tsx", ".jsx"}

BUZZ = ["unlock", "unleash", "supercharge", "seamless", "elevate", "empower",
        "next-gen", "game-changing", "cutting-edge", "revolutionary",
        "赋能", "一站式", "无缝", "颠覆", "极致", "全新升级", "引领"]
PLACEHOLDER = ["lorem ipsum", "图片占位", "占位图", "image here", "jane doe",
               "acme", "your company", "示例文本"]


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


def collect(root: Path):
    out = []
    for p in root.rglob("*"):
        if p.suffix not in UI_EXT or not p.is_file():
            continue
        if SKIP & set(p.parts):
            continue
        out.append(p)
    return out


def text_of(p: Path) -> str:
    try:
        return p.read_text("utf-8", errors="ignore")
    except Exception:
        return ""


FS = re.compile(r"font-size\s*:\s*([\d.]+)(px|rem|em)")
LH = re.compile(r"line-height\s*:\s*([\d.]+)(px|rem|em|%)?")
FF = re.compile(r"font-family\s*:\s*([^;}\n]+)")
COLOR_BLACK = re.compile(r"(?:^|[;{\s])color\s*:\s*(#000\b|#000000\b|black\b)", re.I)


def px(v: float, unit: str) -> float:
    if unit == "rem" or unit == "em":
        return v * 16
    return v


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    files = collect(root)
    if not files:
        print("[N/A] 没有界面文件（html/css/vue/tsx），视觉阈值检查不适用。")
        return 3

    min_sev = "P2"
    if "--min-sev" in argv:
        min_sev = argv[argv.index("--min-sev") + 1].upper()

    hits: list[dict] = []
    manual: list[str] = []

    def add(code, sev, path, line, msg):
        hits.append({"code": code, "sev": sev, "file": path, "line": line, "msg": msg})

    # ── 逐文件扫描 ────────────────────────────────────────────────
    all_fs: set[float] = set()
    all_ff: set[str] = set()
    border1 = 0
    imgs = 0
    anim = 0
    sections = 0
    all_text_low = []

    for p in files:
        txt = text_of(p)
        rel = str(p.relative_to(root))
        # 先剥 HTML 注释再扫：注释里写「不许 lorem / 不许示例文本」会被当成占位文案（实测踩到）
        txt = re.sub(r"<!--.*?-->", " ", txt, flags=re.S)
        low = txt.lower()

        all_text_low.append(low)
        sections += len(re.findall(r"<section\b", low))

        # M01 正文最小字号（只查 body/p/li/td 规则里的声明）
        for m in re.finditer(r"([^{}]{0,80})\{([^}]*)\}", txt, re.S):
            sel, body = m.group(1).lower(), m.group(2)
            if not re.search(r"\b(body|p|li|td|article|\.text|\.body)\b", sel):
                continue
            for f in FS.finditer(body):
                v = px(float(f.group(1)), f.group(2))
                if v < 15:
                    line = txt.count("\n", 0, m.start()) + 1
                    add("M01", "P1", rel, line, f"正文字号 {v:.0f}px < 15px")

        # M02 字号种类
        for f in FS.finditer(txt):
            all_fs.add(round(px(float(f.group(1)), f.group(2)), 1))

        # M03 字体家族
        for f in FF.finditer(txt):
            first = f.group(1).split(",")[0].strip().strip('"').strip("'")
            if first and not first.startswith("var("):
                all_ff.add(first.lower())

        # M04 行高
        for m in re.finditer(r"([^{}]{0,80})\{([^}]*)\}", txt, re.S):
            sel, body = m.group(1).lower(), m.group(2)
            if not re.search(r"\b(body|p|li|td)\b", sel):
                continue
            for f in LH.finditer(body):
                raw = f.group(1)
                unit = f.group(2) or ""
                v = float(raw)
                val = v / 16 if unit in ("px", "rem", "em") else (v / 100 if unit == "%" else v)
                if val < 1.3:
                    line = txt.count("\n", 0, m.start()) + 1
                    add("M04", "P1", rel, line, f"正文行高 {val:.2f} < 1.3")

        # M05 纯黑正文
        for m in COLOR_BLACK.finditer(txt):
            line = txt.count("\n", 0, m.start()) + 1
            add("M05", "P2", rel, line, "正文用纯黑（改用 #0b0b0b–#1a1a1a）")

        # M06 渐变文字
        if re.search(r"background-clip\s*:\s*text|bg-clip-text", low):
            add("M06", "P0", rel, 0, "渐变文字（background-clip: text）")

        # M07 卡片嵌套
        nest_html = r'class="[^"]*\bcard\b[^"]*"[^>]*>\s*<[a-z]+[^>]*class="[^"]*\bcard\b'
        if re.search(r"\.card[^{,]*\.card\b", low) or re.search(nest_html, low):
            add("M07", "P0", rel, 0, "卡片嵌套（card 内含 card）")

        # M08 1px 描边计数
        border1 += len(re.findall(r"border\s*:\s*1px", low))

        # M09 三列等宽卡
        if re.search(r"grid-template-columns\s*:\s*repeat\(\s*3", low) and "card" in low:
            add("M09", "P1", rel, 0, "三列等宽卡片阵（改用一主两辅或非对称）")

        # M10 编号小标题
        for m in re.finditer(r">\s*(0[1-9]|Step\s*0\d|Phase\s*0\d)\s*[<.．:：]", txt):
            line = txt.count("\n", 0, m.start()) + 1
            add("M10", "P1", rel, line, "编号式小标题（无真实序列时删掉编号）")

        # M11 假界面
        if re.search(r'class="[^"]*(dashboard|chart|terminal|console)[^"]*"', low) and "<img" not in low:
            add("M11", "P0", rel, 0, "疑似用 div 拼的假界面（且全页无真实截图）")

        # M12 占位文案
        for w in PLACEHOLDER:
            if w in low:
                add("M12", "P0", rel, 0, f"占位文案：{w}")

        # M13 营销空话
        for w in BUZZ:
            if w in low:
                add("M13", "P1", rel, 0, f"营销空话：{w}")

        # M15 动效计数 / M16 无限循环
        anim += len(re.findall(r"transition\s*:|animation\s*:|animate-|framer-motion", low))
        if re.search(r"animation[^;]*infinite", low):
            add("M16", "P1", rel, 0, "无限循环动画（装饰性循环）")

        imgs += len(re.findall(r"<img\b", low))

    # ── 汇总类检查 ────────────────────────────────────────────────
    if len(all_fs) > 9:
        add("M02", "P1", "<全站>", 0, f"字号 {len(all_fs)} 种 > 9 种")
    if len(all_ff) > 3:
        add("M03", "P1", "<全站>", 0, f"字体家族 {len(all_ff)} 个 > 3 个")
    if border1 >= 3:
        add("M08", "P1", "<全站>", 0, f"1px 描边 {border1} 处（≥3 判用描边代替留白）")
    # 应用界面 ≠ 营销页：带表单+列表的界面本来就不该堆照片、也不靠动效数量取胜。
    # 这两条阈值来自营销页研究，套到工具型界面上会逼着人往后台塞无关大图（实测踩到）。
    is_app = bool(re.search(r"<form\b|<input\b", " ".join(all_text_low) if all_text_low else "")) \
             and bool(re.search(r"<ul\b|<ol\b|<table\b", " ".join(all_text_low) if all_text_low else ""))
    if sections >= 4 and anim < 8 and not is_app:
        add("M14", "P1", "<全站>", 0, f"动效元素 {anim} 个 < 8（{sections} 个区块，静态得像 PPT）")
    if sections >= 4 and imgs < 4 and not is_app:
        add("M15", "P1", "<全站>", 0, f"真实图片 {imgs} 张 < 4（营销页硬下限）")

    # ── 需渲染才能量的，如实列出 ──────────────────────────────────
    manual = [
        "M20 首屏主标题实际行数（≤2 行）—— 需浏览器三档视口",
        "M21 首屏焦点强度（最大字号 ≥4.5vw 或单图 ≥30% 视口）",
        "M22 空屏占比（内容覆盖 <20%）",
        "M23 三列卡是否等宽（±3px）与图标尺寸（≤64px）",
        "M24 真实对比度（正文 ≥7:1 / 大字 ≥3:1）—— 需取实际渲染色",
        "M25 触控目标实测 ≥44px",
        "M26 200% 缩放不破版",
    ]

    hits = [h for h in hits if {"P0": 0, "P1": 1, "P2": 2}[h["sev"]] <= {"P0": 0, "P1": 1, "P2": 2}[min_sev]]

    print(f"视觉阈值检查  root={root}  files={len(files)}  sections={sections}\n")
    if hits:
        for h in sorted(hits, key=lambda x: (x["sev"], x["code"])):
            loc = f"{h['file']}:{h['line']}" if h["line"] else h["file"]
            print(f"  [{h['sev']}] {h['code']}  {loc}  {h['msg']}")
        print()

    print("需渲染才能量的（未检查，不要当成通过）：")
    for m in manual:
        print("  · " + m)

    p0 = [h for h in hits if h["sev"] == "P0"]
    p1 = [h for h in hits if h["sev"] == "P1"]

    if "--json" in argv:
        print(json.dumps({"hits": hits, "manual": manual}, ensure_ascii=False, indent=2))

    print()
    if p0:
        print(f"[FAIL] P0 {len(p0)} 处（另有 P1 {len(p1)} 处）。这些是「一眼假」的签名。")
        return 1
    if p1:
        print(f"[PASS] 无 P0；P1 {len(p1)} 处待判断。阈值是尺度，不是教条。")
        return 0
    print("[PASS] 静态阈值全过。别忘了上面 7 项仍需浏览器实测。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
