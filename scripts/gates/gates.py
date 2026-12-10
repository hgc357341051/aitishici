#!/usr/bin/env python3
"""MVP 门禁工具 —— 15 条可执行门禁（纯标准库，零依赖）。

用法:
    python3 gates.py                 跑全部
    python3 gates.py G01 G03 G13     跑指定门禁
    python3 gates.py --list          列出全部门禁
    python3 gates.py --root ../app   指定项目根（默认当前目录）
    python3 gates.py --json          输出机器可读结果

退出码: 0 全过 / 1 有失败 / 2 参数错误

配置: 项目根放 gates.config.json 可覆盖默认值（见 DEFAULTS）。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

DEFAULTS = {
    "src": ["src", "app", "pages", "components", "lib", "server", "api", "packages",
            "tests", "test", "__tests__", "e2e", "miniprogram"],
    "ext": [".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte", ".html", ".css", ".scss",
            ".wxml", ".wxss", ".axml", ".acss",
            ".py", ".sql", ".go", ".java", ".rb", ".php"],
    "testExt": [".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx", ".test.js", ".spec.js"],
    "exclude": ["node_modules", ".git", "dist", "build", "coverage", ".next", ".nuxt", "out", "vendor", ".gates",
                "scripts", "docs", "evidence", "_dryrun-paike", "_site-mvp-team"],
    "maxFileLines": 300,
    "maxFontSizes": 5,
    "maxTellsPerFile": 2,
    "maxChangedFiles": 10,
    "maxChangedLines": 400,
    "colorAllowFiles": ["token", "theme", "palette", "globals", "base", "variables", "tailwind.config"],
    "coverageFile": "coverage/coverage-summary.json",
    "coverageMin": 60,
    # 图标库白名单：本项目按 Team P0 与 SPEC §3.9 锁定 lucide-vue-next 内联 SVG
    # （尺寸仅 16/20/24），禁止混用第二套图标库。专家包默认的 RemixIcon 白名单
    # 与本契约冲突，已从白名单移除；任何非 lucide 图标库 import 由 ICONISH 通用规则拦截。
    "iconAllowImport": ["lucide-vue-next"],
}

EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
HEX = re.compile(r"(?<![\w-])#[0-9a-fA-F]{3,8}\b")
RGB = re.compile(r"\brgba?\([^)]*\)|\bhsla?\([^)]*\)")

TAILWIND_SPACE_OK = {0, 1, 2, 3, 4, 6, 8, 12, 16, 20, 24}  # 1=4px … 24=96px，仅 4px 网格刻度
Z_OK = {0, 10, 20, 30, 40, 50, 100, 200, 300, 400, 500, 600}
RADIUS_OK = {0.0, 4.0, 8.0, 12.0, 16.0, 20.0, 28.0}

TELLS = {
    "AI紫渐变": r"from-(purple|violet|indigo|fuchsia)-\d+|#(7c3aed|8b5cf6|6366f1|a855f7|9333ea|818cf8)",
    "原生渐变": r"linear-gradient\([^)]*(135deg|to right|to bottom)[^)]*(#8b5cf6|#7c3aed|#6366f1|#3b82f6|purple|violet|indigo)",
    "三列等宽": r"grid-template-columns:\s*repeat\(3",
    "大圆角铺满": r"border-radius:\s*(2[4-9]|[3-9][0-9])px",
    "渐变标题": r"bg-clip-text|background-clip:\s*text",
    "霓虹发光": r"drop-shadow-\[0_0_\d+px|text-shadow:[^;]*0 0 \d+px",
    "emoji图标": "[\U0001F300-\U0001FAFF\u2600-\u27BF]",
    "圆角一把梭": r"rounded-(2xl|3xl|full)\b",
    "居中hero": r"text-center[^\"']{0,80}py-(16|20|24|28|32)",
    "衬线斜体标题": r"italic[^\"']{0,40}font-serif|font-serif[^\"']{0,40}italic",
    "三卡布局": r"grid-cols-3\b",
}

GFONT = re.compile(r"font-family\s*:\s*([^;}]+)")
GFONTSIZE = re.compile(r"font-size\s*:\s*([\d.]+)(px|rem|em)")
GFS_ARB = re.compile(r"text-\[([\d.]+)(px|rem)\]")
GRADIUS = re.compile(r"border-radius\s*:\s*([^;}]+)")
GZ = re.compile(r"z-index\s*:\s*(-?\d+)|z-\[(\d+)\]|\bz-(\d{1,4})\b")
GSPACE = re.compile(r"\b(?:p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|ml|mr|gap|space-[xy])-(\d{1,3})\b")


class Ctx:
    def __init__(self, root: Path, cfg: dict):
        self.root = root
        self.cfg = cfg
        self.files = self._collect()

    def _collect(self):
        exts = tuple(self.cfg["ext"])
        skip = set(self.cfg["exclude"])
        bases = [self.root / d for d in self.cfg["src"] if (self.root / d).is_dir()]
        if not bases:
            bases = [self.root]
        out = []
        for base in bases:
            for p in base.rglob("*"):
                if not p.is_file() or p.suffix not in exts:
                    continue
                if any(part in skip for part in p.parts):
                    continue
                out.append(p)
        return sorted(set(out))

    def text(self, p: Path) -> str:
        try:
            return p.read_text("utf-8", errors="ignore")
        except Exception:
            return ""

    def rel(self, p: Path) -> str:
        try:
            return str(p.relative_to(self.root))
        except ValueError:
            return str(p)

    def lines(self, p: Path):
        for i, line in enumerate(self.text(p).splitlines(), 1):
            yield i, line

    def is_color_allowed(self, p: Path) -> bool:
        name = p.name.lower()
        if any(k in name for k in self.cfg["colorAllowFiles"]):
            return True
        txt = self.text(p)
        return ":root" in txt and "--" in txt


def hit(p, i, msg):
    return {"file": p, "line": i, "msg": msg}


def g01_emoji(ctx):
    out = []
    for p in ctx.files:
        for i, line in ctx.lines(p):
            if EMOJI.search(line):
                out.append(hit(ctx.rel(p), i, line.strip()[:100]))
    return out


TOKEN_DEF = re.compile(r"^\s*--[\w-]+\s*:")


def g02_color(ctx):
    out = []
    for p in ctx.files:
        for i, line in ctx.lines(p):
            if "var(--" in line or "currentColor" in line or "url(" in line:
                continue
            if TOKEN_DEF.match(line):
                continue          # 变量定义行本身必须有值，跳过
            s = line.strip()
            if s.startswith("//") or s.startswith("*") or s.startswith("/*"):
                continue
            m = HEX.search(line) or RGB.search(line)
            if m:
                val = m.group(0)
                if val.lower() in ("#fff", "#ffffff", "#000", "#000000"):
                    continue
                # 同一行里作为 --token: 的值出现，是 token 定义（常见于单行压缩 CSS）
                if re.search(r"--[\w-]+\s*:\s*[^;{}]*" + re.escape(val), line):
                    continue
                out.append(hit(ctx.rel(p), i, f"字面色值 {val}"))
    return out


def g03_filesize(ctx):
    limit = ctx.cfg["maxFileLines"]
    out = []
    for p in ctx.files:
        n = len(ctx.text(p).splitlines())
        if n > limit:
            out.append(hit(ctx.rel(p), n, f"{n} 行 > {limit}"))
    return out


LAYER_WORDS = [
    ("repository", ("repository", "repositories", "dao", "infra")),
    ("service", ("service", "services", "usecase", "domain")),
    ("controller", ("controller", "controllers", "route", "routes", "handler", "handlers")),
]


def layer_of(path: Path):
    parts = [x.lower() for x in path.parts]
    for idx, (name, words) in enumerate(LAYER_WORDS):
        if any(w in parts for w in words):
            return idx, name
    return None, None


def g04_layering(ctx):
    """低层不许依赖高层：repository(0) < service(1) < controller(2)。"""
    out = []
    for p in ctx.files:
        idx, name = layer_of(p)
        if idx is None:
            continue
        txt = ctx.text(p)
        for m in re.finditer(r"""from\s+['"]([^'"]+)['"]""", txt):
            target = m.group(1).lower()
            for j, (upper_name, words) in enumerate(LAYER_WORDS):
                if j <= idx:
                    continue
                if any(w in target for w in words):
                    out.append(hit(ctx.rel(p), 1, f"{name} 层依赖了上层 {upper_name}：{m.group(1)}"))
                    break
    return out


def g05_dual_theme(ctx):
    css = [p for p in ctx.files if p.suffix in (".css", ".scss", ".html", ".vue", ".svelte", ".wxml", ".wxss")]
    if not css:
        return []
    defines_root_vars = any(":root" in ctx.text(p) and "--" in ctx.text(p) for p in css)
    has_dark = any(
        "prefers-color-scheme: dark" in ctx.text(p) or "[data-theme=\"dark\"]" in ctx.text(p)
        or "[data-theme='dark']" in ctx.text(p) or ".dark" in ctx.text(p)
        for p in css
    )
    if defines_root_vars and not has_dark:
        return [hit(ctx.rel(css[0]), 1, "定义了 :root 变量但没有暗色主题块（prefers-color-scheme / [data-theme=dark]）")]
    return []


def g06_fontsize(ctx):
    limit = ctx.cfg["maxFontSizes"]
    out = []
    for p in ctx.files:
        if p.suffix not in (".css", ".scss", ".vue", ".svelte", ".html", ".wxss", ".wxml"):
            continue
        sizes = set(GFONTSIZE.findall(ctx.text(p))) | set(GFS_ARB.findall(ctx.text(p)))
        if len(sizes) > limit:
            out.append(hit(ctx.rel(p), 1, f"{len(sizes)} 种字号 > {limit}：{sorted(s for s, _ in sizes)[:8]}"))
    return out


def g07_radius(ctx):
    out = []
    for p in ctx.files:
        for i, line in ctx.lines(p):
            if "border-radius" not in line and "rounded" not in line:
                continue
            for raw in GRADIUS.findall(line):
                for token in raw.split():
                    token = token.strip()
                    if token.startswith("var(") or token in ("0", "50%", "999px", "inherit"):
                        continue
                    m = re.match(r"([\d.]+)px$", token)
                    if m and float(m.group(1)) not in RADIUS_OK:
                        out.append(hit(ctx.rel(p), i, f"圆角 {token} 不在刻度 R4/8/12/16/20/28"))
    return out


IMPORT_RE = re.compile(r"""(?:from|require\s*\()\s*['"]([^'"]+)['"]""")
# 只用于识别「这看起来像个图标包」，不用于枚举具体品牌
ICONISH = re.compile(r"(?i)(icon|lucide|heroicon|phosphor|tabler|feather|fontawesome|"
                     r"font-awesome|@mdi|material-symbols|remix|icomoon|iconfont)")


def g08_icons(ctx):
    """图标库白名单：本项目只允许 lucide-vue-next（SPEC §3.9 / Team P0）。

    不列黑名单的理由：新图标库天天出，黑名单永远滞后。
    做法是「凡是长得像图标包的 import，只准是白名单里那一个」——
    Heroicons、RemixIcon、以后出现的任何库，都会被同一条规则挡住，
    从而落实「禁止混用第二套图标库」。
    """
    out = []
    used_primary = False
    for p in ctx.files:
        txt = ctx.text(p)
        low = txt.lower()
        if any(k in low for k in ctx.cfg["iconAllowImport"]):
            used_primary = True
        for mm in IMPORT_RE.finditer(txt):
            mod = mm.group(1)
            if not ICONISH.search(mod):
                continue
            if any(mod.lower().startswith(a) for a in ctx.cfg["iconAllowImport"]):
                continue
            line = txt.count("\n", 0, mm.start()) + 1
            out.append(hit(ctx.rel(p), line,
                           f"图标包 {mod} 不在白名单——项目锁定 lucide-vue-next（SPEC §3.9）"))

    if not used_primary and len(ctx.files) >= 3:
        out.append(hit("(project)", 0, "未见 lucide-vue-next 使用痕迹（项目锁定图标库，SPEC §3.9）"))
    return out


def g09_overlay(ctx):
    out = []
    for p in ctx.files:
        txt = ctx.text(p)
        is_overlay = bool(re.search(r"role=[\"']dialog[\"']|<Modal|function Modal|Dialog\b", txt))
        if not is_overlay:
            continue
        if not re.search(r"createPortal|Teleport|portal|#__next|document\.body", txt):
            out.append(hit(ctx.rel(p), 1, "浮层组件未见 portal/Teleport，可能被 overflow 裁剪"))
    return out


def g10_tests(ctx):
    out = []
    for p in ctx.files:
        if not any(str(p).endswith(e) for e in ctx.cfg["testExt"]):
            continue
        for i, line in ctx.lines(p):
            if re.search(r"\b(it|test|describe)\.(skip|only)\b|\bxit\(|\bxdescribe\(|\bfit\(", line):
                out.append(hit(ctx.rel(p), i, line.strip()[:90]))
    return out


def g11_coverage(ctx):
    f = ctx.root / ctx.cfg["coverageFile"]
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text("utf-8"))
    except Exception:
        return []
    low = []
    for path, item in data.items():
        if path == "total" or not isinstance(item, dict):
            continue
        pct = (item.get("lines") or {}).get("pct")
        if pct is not None and pct < ctx.cfg["coverageMin"]:
            low.append(hit(str(Path(path).name), 0, f"行覆盖 {pct}% < {ctx.cfg['coverageMin']}%"))
    return low


ENTRY = re.compile(r"^(index|main|app|layout|page|route|routes|_app|_document|config|setup|vite\.config|next\.config|tailwind\.config)", re.I)


def g12_orphan(ctx):
    src = [p for p in ctx.files if p.suffix in (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte", ".wxml")]
    src = [p for p in src
           if not any(str(p).endswith(e) for e in ctx.cfg["testExt"])
           and not any(x in p.parts for x in ("tests", "test", "__tests__", "e2e"))]
    if len(src) < 5:
        return []
    texts = {p: ctx.text(p) for p in ctx.files}
    out = []
    for p in src:
        if ENTRY.match(p.stem):
            continue
        stem = p.stem
        referenced = any(stem in t for q, t in texts.items() if q != p)
        if not referenced:
            out.append(hit(ctx.rel(p), 0, "未被任何文件引用（疑似孤儿）"))
    return out


def g13_visual(ctx):
    out = []
    has_cjk_font = False
    for p in ctx.files:
        if p.suffix not in (".css", ".scss", ".html", ".vue", ".svelte", ".wxml", ".wxss"):
            continue
        txt = ctx.text(p)
        # 允许把字体栈定义在 token 里（font-family: var(--sans)）
        if re.search(r"PingFang|Noto Serif SC|Source Han Serif|Songti|STSong|YaHei|Noto Sans CJK|Noto Serif CJK|Source Han|Hiragino", txt):
            has_cjk_font = True
    css_files = [p for p in ctx.files if p.suffix in (".css", ".scss", ".html", ".vue", ".svelte", ".wxml", ".wxss")]
    if css_files and not has_cjk_font:
        out.append(hit(ctx.rel(css_files[0]), 1, "全局 font-family 缺中文字体栈（PingFang/微软雅黑/Noto Sans CJK）"))

    for p in ctx.files:
        for i, line in ctx.lines(p):
            for m in GSPACE.finditer(line):
                n = int(m.group(1))
                if n not in TAILWIND_SPACE_OK:
                    out.append(hit(ctx.rel(p), i, f"间距类 {m.group(0)}（{n * 4}px）不在 4px 刻度"))
            for a, b, c in GZ.findall(line):
                val = int(a or b or c or 0)
                if val and val not in Z_OK:
                    out.append(hit(ctx.rel(p), i, f"z-index {val} 不在阶层刻度"))
    return out[:80]


def g14_tells(ctx):
    out = []
    for p in ctx.files:
        txt = ctx.text(p)
        found = []
        for name, pat in TELLS.items():
            hits = re.findall(pat, txt)
            if hits:
                found.append(f"{name}×{len(hits)}")
        if len(found) > ctx.cfg["maxTellsPerFile"]:
            out.append(hit(ctx.rel(p), 1, f"AI 味签名 {len(found)} 类 > {ctx.cfg['maxTellsPerFile']}：" + "、".join(found)))
    return out


def g15_change_scope(ctx):
    try:
        r = subprocess.run(["git", "diff", "--numstat", "HEAD"], cwd=ctx.root,
                           capture_output=True, text=True, timeout=20)
    except Exception:
        return []
    if r.returncode != 0 or not r.stdout.strip():
        return []
    files, lines = 0, 0
    for row in r.stdout.splitlines():
        cols = row.split("\t")
        if len(cols) < 3:
            continue
        files += 1
        for c in cols[:2]:
            if c.isdigit():
                lines += int(c)
    out = []
    if files > ctx.cfg["maxChangedFiles"]:
        out.append(hit("(git diff)", 0, f"改动 {files} 个文件 > {ctx.cfg['maxChangedFiles']}，疑似顺手重构"))
    if lines > ctx.cfg["maxChangedLines"]:
        out.append(hit("(git diff)", 0, f"改动 {lines} 行 > {ctx.cfg['maxChangedLines']}，建议拆分"))
    return out


def g16_motion(ctx):
    """动效纪律：只动 transform/opacity、不 ease-in、UI <300ms、不从 scale(0) 进场。"""
    out = []
    layout_props = re.compile(r"transition\s*:\s*([^;]+)")
    for p in ctx.files:
        for i, line in ctx.lines(p):
            if re.search(r"transition\s*:\s*all|\btransition-all\b", line):
                out.append(hit(ctx.rel(p), i, "transition: all —— 指定具体属性"))
            if re.search(r"\bease-in(?!-out)", line):
                out.append(hit(ctx.rel(p), i, "ease-in —— UI 起步慢，改 ease-out"))
            m = layout_props.search(line)
            if m and re.search(r"\b(width|height|top|left|right|bottom|margin|padding)\b", m.group(1)):
                out.append(hit(ctx.rel(p), i, "动效作用于布局属性，只许 transform/opacity"))
            if re.search(r"scale\(\s*0\s*\)", line):
                out.append(hit(ctx.rel(p), i, "从 scale(0) 进场 —— 用 0.95 + opacity"))
            for d in re.findall(r"(?:transition|animation)[^;]*?(\d{3,4})\s*ms", line):
                if int(d) > 300 and "modal" not in line.lower() and "drawer" not in line.lower():
                    out.append(hit(ctx.rel(p), i, f"动效 {d}ms > 300ms"))
            for d in re.findall(r"\bduration-(\d{3,4})\b", line):
                if int(d) > 300:
                    out.append(hit(ctx.rel(p), i, f"动效 duration-{d} > 300ms"))

    has_loop = any(re.search(r"animation[^;]*infinite|animate-(spin|ping|pulse|bounce)", ctx.text(p)) for p in ctx.files)
    has_rm = any("prefers-reduced-motion" in ctx.text(p) for p in ctx.files)
    if has_loop and not has_rm:
        out.append(hit("(project)", 0, "有循环动画但没有 prefers-reduced-motion 兜底"))
    return out


def g17_type(ctx):
    """排版纪律：字号种类、标题长度。"""
    out = []
    sizes = set()
    for p in ctx.files:
        sizes |= set(GFONTSIZE.findall(ctx.text(p))) | set(GFS_ARB.findall(ctx.text(p)))
    if len(sizes) > 6:
        out.append(hit("(project)", 0, f"全站 {len(sizes)} 种字号 > 6，先收敛字号阶"))

    for p in ctx.files:
        for i, line in ctx.lines(p):
            for m in re.finditer(r"<h[1-6][^>]*>([^<>{]{1,200})</h[1-6]>", line):
                text = m.group(1).strip()
                if len(text) > 48:
                    out.append(hit(ctx.rel(p), i, f"标题 {len(text)} 字，超两行（建议 ≤32 字）"))
    return out


def g18_touch(ctx):
    """触控与表单：h-dvh、label、粘贴、图标按钮标签。"""
    out = []
    for p in ctx.files:
        txt = ctx.text(p)
        for i, line in ctx.lines(p):
            if re.search(r"\bh-screen\b", line):
                out.append(hit(ctx.rel(p), i, "h-screen —— 用 h-dvh（移动端工具栏吃视口）"))
            if re.search(r"onPaste\s*=\s*\{[^}]*preventDefault|onpaste\s*=\s*[\"']return false", line):
                out.append(hit(ctx.rel(p), i, "阻止了粘贴 —— 禁止"))
        if re.search(r"<input", txt) and "placeholder=" in txt and "<label" not in txt:
            out.append(hit(ctx.rel(p), 1, "input 只有 placeholder 没有 label"))
        for i, line in ctx.lines(p):
            if re.search(r"<button(?![^>]*aria-label)[^>]*>\s*<(svg|img|Icon)\b", line):
                out.append(hit(ctx.rel(p), i, "图标按钮缺 aria-label"))
    return out


def g19_compat(ctx):
    """兼容性风险：iOS/微信最容易白屏的几类写法。"""
    out = []
    for p in ctx.files:
        txt = ctx.text(p)
        for i, line in ctx.lines(p):
            if re.search(r"\b100vh\b", line):
                out.append(hit(ctx.rel(p), i, "100vh —— 移动端被工具栏切，改 100dvh（保留 vh 兜底）"))
            if "<video" in line and "playsinline" not in line:
                out.append(hit(ctx.rel(p), i, "<video> 缺 playsinline —— iOS 会强制全屏"))
        if ":has(" in txt and "@supports selector(" not in txt:
            out.append(hit(ctx.rel(p), 1, ":has() 未用 @supports 包裹 —— Firefox <121 失效"))
        if "backdrop-filter" in txt and "-webkit-backdrop-filter" not in txt:
            out.append(hit(ctx.rel(p), 1, "backdrop-filter 缺 -webkit- 前缀 —— iOS 17 及以下无效果"))
        if "::-webkit-scrollbar" in txt and "scrollbar-width" not in txt:
            out.append(hit(ctx.rel(p), 1, "只写 ::-webkit-scrollbar —— Firefox 不生效，补 scrollbar-width/color"))
        if re.search(r"position\s*:\s*sticky", txt) and re.search(r"overflow\s*:\s*hidden", txt):
            out.append(hit(ctx.rel(p), 1, "疑似：sticky 与 overflow:hidden 同文件 —— Safari 里吸顶会失效"))

    pkg = ctx.root / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text("utf-8"))
            if not data.get("browserslist") and not (ctx.root / ".browserslistrc").exists():
                out.append(hit("package.json", 0, "未配置 browserslist —— 默认不降级，老 WebView 会白屏"))
        except Exception:
            pass
    return out


PIPELINE_NAME = re.compile(r"(sync|etl|elt|job|import|migrat|pipeline|backfill)", re.I)


def g20_pipeline(ctx):
    """数据管道风险：非幂等写入、硬编码日期、静默丢数据。"""
    out = []
    for p in ctx.files:
        if not PIPELINE_NAME.search(p.name):
            continue
        txt = ctx.text(p)
        low = txt.lower()
        # 1) 裸 INSERT（无 MERGE / ON CONFLICT / OVERWRITE）
        for i, line in ctx.lines(p):
            if re.search(r"INSERT\s+INTO", line, re.I) and not re.search(
                    r"ON\s+CONFLICT|INSERT\s+OVERWRITE|MERGE", low):
                out.append(hit(ctx.rel(p), i, "裸 INSERT 出现在管道代码 —— 重跑会翻倍，改 MERGE/分区替换"))
                break
        # 2) 硬编码日期
        for i, line in ctx.lines(p):
            m = re.search(r"['\"]20\d\d-\d\d-\d\d['\"]", line)
            if m:
                out.append(hit(ctx.rel(p), i, f"硬编码日期 {m.group(0)} —— 参数化"))
        # 3) 静默丢数据
        for i, line in ctx.lines(p):
            if re.search(r"\.(dropna|drop_duplicates)\(", line):
                near = line + "".join(ctx.text(p).splitlines()[i:i + 2])
                if not re.search(r"log|logger|print|count|len\(", near, re.I):
                    out.append(hit(ctx.rel(p), i, "dropna/drop_duplicates 未记录丢弃数量 —— 静默丢数据"))
    return out


ALIAS = {
    "emoji": "G01", "color": "G02", "filesize": "G03", "layering": "G04",
    "theme": "G05", "fontsize": "G06", "radius": "G07", "icons": "G08",
    "overlay": "G09", "testdishonest": "G10", "test": "G10", "coverage": "G11",
    "orphan": "G12", "visual": "G13", "tells": "G14", "scope": "G15",
    "motion": "G16", "type": "G17", "touch": "G18", "compat": "G19",
    "pipeline": "G20",
}

GATES = [
    ("G01", "emoji 作为图标", g01_emoji),    ("G02", "硬编码颜色", g02_color),
    ("G03", "单文件行数", g03_filesize),
    ("G04", "分层依赖方向", g04_layering),
    ("G05", "双主题定义", g05_dual_theme),
    ("G06", "字号种类（单文件）", g06_fontsize),
    ("G07", "圆角越界", g07_radius),
    ("G08", "图标库锁定（lucide-vue-next）", g08_icons),
    ("G09", "浮层未 portal", g09_overlay),
    ("G10", "测试反作弊", g10_tests),
    ("G11", "按文件覆盖率", g11_coverage),
    ("G12", "孤儿文件", g12_orphan),
    ("G13", "视觉缺陷（间距/层级/中文字体）", g13_visual),
    ("G14", "AI 味签名", g14_tells),
    ("G15", "改动范围", g15_change_scope),
    ("G16", "动效纪律", g16_motion),
    ("G17", "排版纪律", g17_type),
    ("G18", "触控与表单", g18_touch),
    ("G19", "浏览器兼容风险", g19_compat),
    ("G20", "数据管道风险", g20_pipeline),
]


def load_cfg(root: Path):
    cfg = dict(DEFAULTS)
    f = root / "gates.config.json"
    if f.exists():
        try:
            cfg.update(json.loads(f.read_text("utf-8")))
        except Exception as e:
            print(f"[warn] gates.config.json 解析失败，使用默认值：{e}")
    return cfg


def main(argv):
    args = [a for a in argv[1:]]
    if "--list" in args:
        for code, name, _ in GATES:
            print(f"{code}  {name}")
        return 0
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    root = Path.cwd()
    if "--root" in args:
        i = args.index("--root")
        root = Path(args[i + 1]).resolve()
        del args[i:i + 2]
    root = root.resolve()
    pick = set()
    unknown = []
    for a in args:
        if re.match(r"^g\d{2}$", a, re.I):
            pick.add(a.upper())
        elif a.lower() in ALIAS:
            pick.add(ALIAS[a.lower()])
        else:
            unknown.append(a)
    if unknown:
        # 早先这里静默跑全部：文档写 `gates.py emoji`，实际跑了 20 条，
        # 别的门禁失败会让人以为是自己刚改的那条出错。宁可报错。
        print(f"[参数错误] 不认识的门禁：{' '.join(unknown)}")
        print(f"用 G01–G20 编号，或这些别名：{' '.join(sorted(ALIAS))}")
        return 2
    cfg = load_cfg(root)
    ctx = Ctx(root, cfg)

    results = []
    for code, name, fn in GATES:
        if pick and code not in pick:
            continue
        try:
            found = fn(ctx)
        except Exception as e:
            found = [hit("(gate)", 0, f"执行异常：{type(e).__name__}: {e}")]
        results.append({"code": code, "name": name, "ok": not found, "count": len(found), "hits": found})

    if as_json:
        print(json.dumps({"root": str(root), "files": len(ctx.files), "results": results},
                         ensure_ascii=False, indent=2))
    else:
        print(f"门禁检查  root={root}  files={len(ctx.files)}\n")
        failed = 0
        for r in results:
            status = "PASS" if r["ok"] else "FAIL"
            if not r["ok"]:
                failed += 1
            print(f"{r['code']} {r['name']:<32} {status}  {r['count'] if not r['ok'] else ''}".rstrip())
            for h in r["hits"][:12]:
                loc = f"{h['file']}:{h['line']}" if h["line"] else str(h["file"])
                print(f"    {loc}  {h['msg']}")
            if r["count"] > 12:
                print(f"    …… 另有 {r['count'] - 12} 处")
        print(f"\n{len(results) - failed}/{len(results)} 通过")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
