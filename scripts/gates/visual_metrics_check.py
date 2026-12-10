#!/usr/bin/env python3
"""视觉度量门禁 —— VM01–VM50 的静态可判部分（48 条中 41 条可静态判、10 条需浏览器，2 条为子规则）（纯标准库）。

阈值表在 `templates/design/library/metrics.json`。数值来源是四类公开材料的
交叉归纳：站长样本的渲染实测、主流平台的界面规范、真实站点设计系统的
token 统计、以及行业反模式清单。所有条目都重算过、也都在真实产出上
反向验过误报。

这个脚本只做**不需要渲染就能判**的那部分。
需要 DOM 度量（真实行数、空屏占比、边距对称、色彩像素占比、动效元素计数）
的 9 条会列进「需浏览器实测」清单——**列出来不等于跑过了**。

用法:
    python3 visual_metrics_check.py
    python3 visual_metrics_check.py --root ./my-project
    python3 visual_metrics_check.py --min-sev P0     # 只看阻断
    python3 visual_metrics_check.py --dom .design/metrics.json   # 注入浏览器量到的数
    python3 visual_metrics_check.py --json

--dom 文件格式（由 Playwright / Puppeteer / 人工测量写入）:
    {"margins": {"left": 24, "right": 24}, "blankGaps": [420],
     "emptyScreens": 0, "colourShare": 0.04, "headlineLines": 2,
     "motionElements": 12, "lopsided": 0, "untitledSections": 0}

退出码: 0 无 P0 / 1 有 P0 / 3 不适用（无界面文件）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor",
        "coverage", ".gates"}
UI_EXT = {".html", ".htm", ".css", ".scss", ".vue", ".svelte", ".tsx", ".jsx"}

SEV_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

BUZZ = ["unlock", "unleash", "supercharge", "seamless", "elevate", "empower",
        "next-gen", "game-changing", "cutting-edge", "revolutionary",
        "world-class", "enterprise-grade", "streamline your",
        "赋能", "一站式", "无缝", "颠覆", "极致", "全新升级", "引领", "深度赋能",
        "重塑", "闭环打通", "数智化转型"]
# 注意：不要塞 "placeholder" —— 它是 HTML 属性名，会命中每一张正常表单（实测踩到）。
# 这里只放「作为可见文案出现就一定是没替换」的词。
PLACEHOLDER = ["lorem ipsum", "john doe", "jane doe", "acme corp", "example.com",
               "your company", "your name", "123 main st",
               "示例文本", "占位图", "图片占位", "待填写", "xxx@xxx"]

# 中性色不算「强调色」——它们只是墨与纸。
NEUTRAL_HINT = {"#fff", "#ffffff", "#000", "#000000", "#fafafa", "#f5f5f5",
                "#f2f2f2", "#ededed", "#e5e5e5", "#eee", "#ddd", "#ccc",
                "#999", "#888", "#777", "#666", "#555", "#444", "#333",
                "#222", "#111", "#0a0a0a", "#171717", "#1a1a1a", "#181818",
                "#212121", "#0f0f0f", "#fff8", "#0008"}
GRAY_FAMILY = re.compile(
    r"(?:^|[\s\"'`])(?:text|color)\s*:\s*(?:#(?:[89a-fA-F][0-9a-fA-F]{2}){1,2}\b|"
    r"rgb\(\s*(1[2-9]\d|2[0-4]\d|8\d|9\d)\s*,\s*\1\s*,\s*\1)", re.I)

HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
FS_RE = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)\s*(px|rem|em)", re.I)
LH_RE = re.compile(r"line-height\s*:\s*(\d+(?:\.\d+)?)\s*(px|rem|em|%)?", re.I)
LS_RE = re.compile(r"letter-spacing\s*:\s*(-?\d+(?:\.\d+)?)\s*(em|px|rem)", re.I)
DUR_RE = re.compile(r"(?:transition|animation)(?:-duration)?\s*:\s*([^;{}]+)", re.I)
FAMILY_RE = re.compile(r"font-family\s*:\s*([^;{}]+)", re.I)
SPACING_RE = re.compile(
    r"(?:^|;)\s*(?:padding|margin|gap|row-gap|column-gap|padding-block|"
    r"padding-inline|margin-block|margin-inline)(?:-(?:top|right|bottom|left|inline|block))?"
    r"\s*:\s*([^;{}]+)", re.I)
IMG_RE = re.compile(r"<img\b[^>]*>", re.I)
H_RE = re.compile(r"<h([1-6])\b", re.I)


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
                or (p / "index.html").exists() or (p / "app").is_dir()
                or (p / "src").is_dir() or (p / "pages").is_dir()
                or (p / "PROJECT_STATE.md").exists() or (p / "SPEC.md").exists())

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
        if p.suffix.lower() not in UI_EXT or not p.is_file():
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


def px(val: float, unit: str) -> float:
    if unit == "rem":
        return val * 16
    if unit == "em":
        return val * 16
    return val


def line_of(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


_REL_ROOT = Path(".")


def rel(p) -> str:
    """模块级版本：给 check() 之外的检查族用（check() 内另有局部同名函数）。"""
    try:
        return Path(p).resolve().relative_to(_REL_ROOT.resolve()).as_posix()
    except Exception:
        return Path(p).name


def selector_at(text: str, idx: int) -> str:
    """取某条声明所属的 CSS 选择器（向前找最近的 { 与上一个 }/; 之间）。"""
    j = text.rfind("{", 0, idx)
    if j < 0:
        return ""
    start = max(text.rfind("}", 0, j), text.rfind(">", 0, j))
    seg = text[start + 1:j]
    if "{" in seg:                     # 去掉 @media (...) 这类外层前缀
        seg = seg.split("{")[-1]
    if "," in seg:                     # 选择器列表只取最后一个
        seg = seg.split(",")[-1]
    return " ".join(seg.split())[-48:]


# 承载「正文」的选择器。小字（caption/badge/mono）不算正文，由 VM02 管。
BODY_SEL = re.compile(
    r"(?:^|[\s,>])(?:body|html|:root|main|article|p|li|dd|dt|td|blockquote)\b"
    r"|(?:^|[\s,>])\.(?:prose|content|body|article|description|summary)\b", re.I)


def is_body_text(sel: str) -> bool:
    return bool(BODY_SEL.search(sel or ""))


# 系统字体栈里的常见名字：算同一个「system」家族，不各算一个。
SYSTEM_STACK = {
    "-apple-system", "blinkmacsystemfont", "system-ui", "segoe ui", "roboto",
    "helvetica neue", "helvetica", "arial", "noto sans", "pingfang sc",
    "hiragino sans gb", "microsoft yahei", "sans-serif", "ui-sans-serif",
    "sf pro display", "sf pro text", "sf pro", "sf ui text", "sf ui display",
}
MONO_HINT = {"sf mono", "fira code", "jetbrains mono", "ibm plex mono",
             "source code pro", "menlo", "consolas", "monaco", "cascadia code",
             "geist mono", "roboto mono", "ui-monospace", "monospace"}


def strip_text(html: str) -> str:
    """去注释、去标签与属性，只留可见文本。

    两处实测踩到的误报都靠它：
      · placeholder="" 是属性，不是占位数据
      · 注释里写「不许 lorem / 不许示例文本」会被当成占位文案
    """
    s = re.sub(r"<!--.*?-->", " ", html, flags=re.S)
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return s


def _lin(c: int) -> float:
    c = c / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _hue(hx: str) -> float:
    """6 位 hex → 色相角（0–360）；无彩返回 -1。"""
    h = hx.lstrip("#")
    if len(h) != 6:
        return -1.0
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


class Report:
    def __init__(self):
        self.hits = []
        self.skipped = []

    def add(self, mid, sev, name, where, msg, fix):
        self.hits.append({"id": mid, "sev": sev, "name": name,
                          "where": where, "msg": msg, "fix": fix})

    def need_browser(self, mid, name, what):
        self.skipped.append({"id": mid, "name": name, "what": what})


def check(rep: Report, root: Path, files, dom: dict | None):
    all_text = {}
    for p in files:
        all_text[p] = text_of(p)
    joined = "\n".join(all_text.values())
    global _REL_ROOT
    _REL_ROOT = root
    rel = lambda p: p.relative_to(root).as_posix()

    # ── 字号档位 ────────────────────────────────────────────────
    sizes = []
    for p, t in all_text.items():
        for m in FS_RE.finditer(t):
            v = px(float(m.group(1)), m.group(2).lower())
            if 6 <= v <= 200:
                sizes.append((round(v, 1), p, line_of(t, m.start()),
                              selector_at(t, m.start())))

    distinct = sorted({s[0] for s in sizes})
    if distinct:
        # VM03 字号种类
        if len(distinct) > 9:
            rep.add("VM03", "P1", "字号种类过多",
                    f"全站 {len(distinct)} 种字号",
                    f"共 {len(distinct)} 种：{distinct[:12]}{'…' if len(distinct) > 12 else ''}（上限 9，理想 5）",
                    "删掉只出现一次的字号，向 12/13/14/16/18/20/24/32/40/48 靠拢")

        # VM01 正文字号下限 —— 只看「承载正文的选择器」。
        # 以前是「任何一个 font-size <15 就报」，结果把 caption / badge / mono 全算成正文，
        # 干净样本也满屏 P0（实测踩到）。小字归 VM02，字号种类归 VM03。
        tiny = [s for s in sizes if s[0] < 15 and is_body_text(s[3])]
        if tiny:
            v, p, ln, sel = tiny[0]
            rep.add("VM01", "P0", "正文字号过小",
                    f"{rel(p)}:{ln}",
                    f"正文选择器 {sel[:30]} 用了 {v}px（正文下限 16px，<15px 阻断）",
                    "正文提到 16px；移动端不得低于 16px，否则 iOS 输入框会强制缩放")

        # VM02 功能文字下限（<10px 才是 P0；10–11px 记 P1，避免徽标全阻断）
        under11 = [s for s in sizes if s[0] < 11]
        if under11:
            v, p, ln, _ = min(under11, key=lambda s: s[0])
            sev = "P0" if v < 10 else "P1"
            rep.add("VM02", sev, "功能文字过小",
                    f"{rel(p)}:{ln}", f"出现 {v}px（下限 11px）",
                    "法务/辅助文字提到 12px；确实要 11px 的只留 1–2 处")

        # VM04 阶梯比
        if len(distinct) >= 3:
            tight = []
            for a, b in zip(distinct, distinct[1:]):
                if a >= 14 and b >= 14 and b / a < 1.25:
                    tight.append((a, b))
            if len(tight) >= 3:
                pairs = "、".join(f"{a}→{b}" for a, b in tight[:4])
                rep.add("VM04", "P1", "字号阶梯太密",
                        f"{len(tight)} 组相邻层级比 <1.25×", pairs,
                        "相邻层级至少 1.25×；层级不够时靠字重和留白补，不要加字号种类")

    # ── 字体家族（只数每条声明的**首选**家族，不数 fallback 栈）──
    fams, has_mono = set(), False
    for t in all_text.values():
        for m in FAMILY_RE.finditer(t):
            first = m.group(1).split(",")[0].strip().strip("\"'").lower()
            if not first or first.startswith("var("):
                continue
            if first in ("inherit", "initial", "unset", "revert", "revert-layer"):
                continue  # 关键字不是家族
            if first in MONO_HINT:
                has_mono = True
                continue
            fams.add("system" if first in SYSTEM_STACK else first)
    if len(fams) > 2:
        rep.add("VM05", "P0", "字体家族超过 2 个",
                f"{len(fams)} 个家族",
                "、".join(sorted(fams)[:6]) + ("（另有等宽）" if has_mono else ""),
                "砍到 2 个：一个 display 一个 text。等宽只用于代码、数据、度量")

    # ── 负字距 / 行高 ──────────────────────────────────────────
    for p, t in all_text.items():
        for m in LS_RE.finditer(t):
            v, unit = float(m.group(1)), m.group(2).lower()
            em = v if unit == "em" else (v / 16 if unit == "rem" else v / 16)
            if em <= -0.045:
                rep.add("VM07", "P1", "负字距压穿可读性",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        f"letter-spacing: {v}{unit} ≈ {em:.3f}em（下限 −0.04em）",
                        "中文绝不用负字距；西文 display 最多 −0.04em，正文一律 0")
                break

        for m in LH_RE.finditer(t):
            raw = float(m.group(1))
            unit = (m.group(2) or "").lower()
            ratio = raw / 100 if unit == "%" else (raw if not unit else None)
            if ratio is not None and 0.5 < ratio < 1.3:
                line = line_of(t, m.start())
                ctx = t[max(0, m.start() - 200):m.start()]
                # display 标题可 1.0–1.1，只拦正文块
                if "h1" in ctx or "h2" in ctx or "display" in ctx or "title" in ctx:
                    continue
                rep.add("VM08", "P1", "正文行高过紧",
                        f"{rel(p)}:{line}", f"line-height: {m.group(1)}{m.group(2) or ''}",
                        "正文行高提到 1.6；中文更要宽，display 可 1.0–1.1 但限 ≤2 行")
                break

    # ── 强调色数量（每文件估算）────────────────────────────────
    for p, t in all_text.items():
        accents = set()
        for m in HEX_RE.finditer(t):
            hx = m.group(0).lower()
            if len(hx) == 9:
                hx = hx[:7]
            if hx in NEUTRAL_HINT:
                continue
            # 三位 hex 展开
            if len(hx) == 4:
                hx = "#" + "".join(c * 2 for c in hx[1:])
            r, g, b = int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)
            if max(r, g, b) - min(r, g, b) < 40:
                continue  # 近中性
            lum = (0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b))
            if lum < 0.06 or lum > 0.94:
                continue  # 极深（ink/surface）与极浅都算中性，不算强调色
            accents.add(hx)
        # 按**色相家族**数，不按 hex 个数。同一绿色的 14 个明度阶是「一套色」，
        # 不是 14 个强调色（实测踩到：#236e48/#2d8a5a/#38a169 被算成三个）。
        families = {}
        for hx in accents:
            hu = _hue(hx)
            if hu < 0:
                continue
            families.setdefault(int(hu // 30), []).append(hx)
        if len(families) > 4:
            sample = "、".join(
                (sorted(v)[0] + f"(×{len(v)})") for _, v in sorted(families.items())[:5])
            rep.add("VM13", "P2", "强调色色相偏多",
                    rel(p), f"{len(families)} 个色相家族：{sample}（建议 ≤4：主色+成功+警告+危险）",
                    "同色相的明度阶收敛成一套 token；再逐个视图确认强调色 ≤2 处")

    # ── 动效时长 / 降级 ────────────────────────────────────────
    slow = []
    for p, t in all_text.items():
        for m in DUR_RE.finditer(t):
            body = m.group(1)
            for ms in re.finditer(r"(\d+(?:\.\d+)?)\s*(ms|s)\b", body):
                d = float(ms.group(1)) * (1 if ms.group(2) == "ms" else 1000)
                # 只拦 600–1500ms 这条「交互过渡太慢」的带。
                # >1.5s 通常是环境动效（跑马灯/呼吸光/渐变流动），归 G 系列管，
                # 在这一条里报会变成误报（实测踩到：3s 的 ambient 被当成交互过渡）。
                if 600 < d <= 1500:
                    slow.append((d, p, line_of(t, m.start())))
    if slow:
        d, p, ln = max(slow)
        rep.add("VM24", "P1", "动效时长过长",
                f"{rel(p)}:{ln}", f"{d:.0f}ms（上限 600ms，研究实测中位 420ms）",
                "统一到 150/200/260/360/420 五档；退出动效取进入的 60–70%")

    if "prefers-reduced-motion" not in joined and any("transition" in t or "animation" in t
                                                      for t in all_text.values()):
        rep.add("VM25", "P0", "缺降级动效",
                "全站", "有动效但没有 prefers-reduced-motion 分支",
                "加 @media (prefers-reduced-motion: reduce) 把位移/缩放归零，只留透明度")

    # ── 间距单调 ──────────────────────────────────────────────
    spacing = []
    for t in all_text.values():
        for m in SPACING_RE.finditer(t):
            for num in re.finditer(r"(\d+(?:\.\d+)?)\s*(px|rem)", m.group(1)):
                v = px(float(num.group(1)), num.group(2))
                if 0 < v <= 400:
                    spacing.append(round(v / 4) * 4)
    if len(spacing) >= 10:
        from collections import Counter
        cnt = Counter(spacing)
        val, n = cnt.most_common(1)[0]
        if n / len(spacing) > 0.6 and len(cnt) <= 3 and val != 0:
            rep.add("VM17", "P2", "间距值单调",
                    f"样本 {len(spacing)} 个",
                    f"≈{val}px 占 {n}/{len(spacing)}（{n / len(spacing) * 100:.0f}%），去重仅 {len(cnt)} 种",
                    "建 4px 基础刻度（4/8/12/16/24/32/48/64），按层级取不同值")

    # ── 图片 ──────────────────────────────────────────────────
    imgs = []
    for p, t in all_text.items():
        for m in IMG_RE.finditer(t):
            tag = m.group(0)
            src = re.search(r'src\s*=\s*["\']([^"\']*)["\']', tag, re.I)
            s = (src.group(1) if src else "").strip()
            # 内联 SVG 插图是**正当**的图（我们自己的预设就用它当首屏视觉），
            # 不能和"1x1 占位像素"混为一谈——后者才是没做完。
            if s.startswith("data:image/svg+xml"):
                continue
            if not s or s.startswith("data:") or s in ("#", "about:blank"):
                imgs.append(("broken", p, line_of(t, m.start())))
                continue
            if re.search(r"\.svg($|\?)", s, re.I):
                continue
            imgs.append(("real", p, line_of(t, m.start())))

    broken = [i for i in imgs if i[0] == "broken"]
    if broken:
        _, p, ln = broken[0]
        rep.add("VM21b", "P1", "空图片 src",
                f"{rel(p)}:{ln}", f"{len(broken)} 张图 src 为空或占位",
                "补真实图或删掉这个 img；占位图会让页面看起来没做完")

    real = [i for i in imgs if i[0] == "real"]
    has_html = [p for p in all_text if p.suffix.lower() in (".html", ".htm")]
    # 带表单 + 列表的是应用界面，不是营销页：本来就不该往工具界面里塞大图
    _html_now = "\n".join(x for q, x in all_text.items()
                          if q.suffix.lower() in (".html", ".htm", ".vue", ".svelte"))
    is_app = bool(re.search(r"<form\b|<input\b", _html_now, re.I)) and \
             bool(re.search(r"<ul\b|<ol\b|<table\b", _html_now, re.I))
    if has_html and len(real) < 4 and len(all_text) > 0 and not is_app:
        # 只在「看起来是落地页」时才报：有 hero/section 结构
        looks_landing = any(re.search(r"<(?:section|header)\b", t, re.I)
                            for p, t in all_text.items()
                            if p.suffix.lower() in (".html", ".htm"))
        if looks_landing:
            rep.add("VM21", "P1", "真实图不足",
                    f"桌面首页 {len(real)} 张",
                    f"共 {len(real)} 张真实图（下限 4 张，理想 6–12；SVG 不计）",
                    "补开放授权真实照片或真实界面截图；不要用插画和图标卡凑数")

    # ── 图片圆角一致性 ────────────────────────────────────────
    radii = set()
    for t in all_text.values():
        for m in re.finditer(r"(?:^|;)\s*(?:img|figure\s+img|\.card\s+img)[^{}]*\{([^}]*)\}",
                             t, re.I):
            r = re.search(r"border-radius\s*:\s*([^;}]*)", m.group(1), re.I)
            if r:
                radii.add(r.group(1).strip())
    if len(radii) > 2:
        rep.add("VM22", "P2", "图片圆角不统一",
                "CSS", f"{len(radii)} 种图片圆角：{'、'.join(sorted(radii)[:4])}",
                "全站图片取同一个圆角值，或统一去掉（研究：94% 的获奖站图是方角）")

    # ── 标题层级 ──────────────────────────────────────────────
    for p, t in all_text.items():
        if p.suffix.lower() not in (".html", ".htm", ".vue", ".svelte", ".tsx", ".jsx"):
            continue
        levels = [int(m.group(1)) for m in H_RE.finditer(t)]
        if levels.count(1) > 1:
            rep.add("VM33", "P1", "h1 多于一个",
                    rel(p), f"{levels.count(1)} 个 h1",
                    "每页只留一个 h1，其余降级；视觉尺寸可以用 class 覆盖")
        for a, b in zip(levels, levels[1:]):
            if b - a > 1:
                rep.add("VM33b", "P1", "标题层级跳级",
                        rel(p), f"h{a} 直接跳到 h{b}",
                        "按 h1→h2→h3 递减，不要跳级")
                break

    # ── 占位数据 / 营销八股 ───────────────────────────────────
    for p, t in all_text.items():
        low = strip_text(t).lower()
        hit = [w for w in PLACEHOLDER if w in low]
        if hit:
            rep.add("VM32", "P0", "占位数据未替换",
                    rel(p), "命中：" + "、".join(hit[:4]),
                    "换成真实感的样例数据（真实姓名结构、真实域名、真实金额）")
        buzz = [w for w in BUZZ if w.lower() in low]
        if len(buzz) >= 2:
            rep.add("VM31", "P1", "营销八股",
                    rel(p), "命中：" + "、".join(buzz[:5]),
                    "换成具体事实：不提「赋能」，直接写「3 步导出 Excel」")

    # ── 边线与阴影并用（面板纪律）────────────────────────────
    for p, t in all_text.items():
        for m in re.finditer(r"\{([^}]{20,600})\}", t):
            body = m.group(1)
            has_border = re.search(r"border\s*:\s*1px\s+solid", body, re.I)
            has_shadow = re.search(r"box-shadow\s*:\s*(?!none)", body, re.I)
            if has_border and has_shadow:
                rep.add("VM28", "P1", "边线与阴影并用",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        "同一元素同时有 1px 边线和 box-shadow",
                        "二选一：要么边线（rgba(0,0,0,.06–.08)），要么阴影（alpha ≤.06）")
                break

    # ── 灰字落彩底 ────────────────────────────────────────────
    for p, t in all_text.items():
        for m in re.finditer(r"([^{}]{1,200})\{([^}]{10,400})\}", t):
            sel, body = m.group(1), m.group(2)
            if not GRAY_FAMILY.search(body):
                continue
            bg = re.search(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))",
                           body, re.I)
            # 只认「够实的彩底」。rgba(...,0.12) 这类淡色 wash 上放次级文字是正常手法，
            # 一律当彩底会把干净页面全判违规（实测踩到）。
            solid = False
            if bg:
                bv = bg.group(1).lower()
                if bv.startswith("rgb") and "rgba" in bv:
                    a = re.search(r",\s*([\d.]+)\s*\)$", bv)
                    solid = bool(a) and float(a.group(1)) >= 0.5
                else:
                    solid = bv not in NEUTRAL_HINT
            if solid:
                rep.add("VM12", "P0", "灰字落在彩底上",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        f"选择器 {sel.strip()[:40]} 灰字 + 非中性底 {bg.group(1)}",
                        "secondary 文字改成该底色的低透明度同色相，或前景色的 70%")
                break

    # ── 触控目标（近似：按钮是否声明了 ≥44 高度或足够 padding）──
    for p, t in all_text.items():
        for m in re.finditer(r"([^{}]{1,160})\{([^{}]*)\}", t):
            sel, body = m.group(1), m.group(2)
            # 只看最后一个复合选择器：`.btn svg {height:20px}` 说的是图标，不是按钮
            last = re.split(r"[\s>+~]+", " ".join(sel.split()))[-1] if sel.strip() else ""
            if not re.search(r"(?:button|\.btn\b|\.button\b|role=[\"']button)",
                             last, re.I):
                continue
            h = re.search(r"(?:min-)?height\s*:\s*(\d+(?:\.\d+)?)(px|rem)", body, re.I)
            pad = re.search(r"padding\s*:\s*(\d+(?:\.\d+)?)(px|rem)", body, re.I)
            if h:
                v = px(float(h.group(1)), h.group(2))
                if v < 32:
                    rep.add("VM26", "P1", "触控目标偏小",
                            f"{rel(p)}:{line_of(t, m.start())}", f"height {v}px（下限 44pt）",
                            "可点区域用 padding 撑到 44px，视觉尺寸可以更小")
                    break
            elif pad:
                v = px(float(pad.group(1)), pad.group(2))
                if v < 10:
                    rep.add("VM26", "P1", "按钮内距过小",
                            f"{rel(p)}:{line_of(t, m.start())}", f"padding {v}px",
                            "按钮 padding 至少 10–12px，可点区域补到 44px 高")
                    break

    # ── 后台数字对齐 ──────────────────────────────────────────
    has_numeric = any(re.search(r"<t[dh]\b[^>]*>\s*[¥$€]?\s*[\d,]+", t, re.I)
                      for t in all_text.values())
    if has_numeric and "tabular-nums" not in joined:
        rep.add("VM29", "P1", "数字列未用等宽对齐",
                "全站", "检测到数字表格，但没有 tabular-nums",
                "加 .num { font-variant-numeric: tabular-nums; text-align: right }，金额固定 2 位小数")

    # ── 透明背景上的文字（对比度无法静态判，提示）─────────────
    if re.search(r"background(?:-image)?\s*:[^;{}]*url\(", joined) and \
       re.search(r"color\s*:\s*#fff", joined, re.I):
        rep.need_browser("VM11", "白字压图对比度",
                         "白字是否落在够暗的图/遮罩上（需算真实对比度）")

    # ══ VM36–VM47：第二轮新增（都是"静态就能判、且真实踩过"的项）══
    html_text = "\n".join(t for p, t in all_text.items()
                          if p.suffix.lower() in (".html", ".htm", ".vue",
                                                  ".svelte", ".jsx", ".tsx"))
    _late_wave_tells(rep, all_text, html_text)
    _browser_surfaces(rep, all_text, html_text)
    _type_hygiene(rep, all_text, html_text)
    _depth_hygiene(rep, all_text)
    _emphasis_coherence(rep, all_text, html_text)
    _chart_a11y(rep, all_text, html_text)
    _measure_and_rhythm(rep, all_text, html_text)
    _reveal_at_rest(rep, all_text)

    # ── 需要浏览器的 9 条，如实列出 ────────────────────────────
    rep.need_browser("VM10", "标题行数", "需要真实换行数")
    rep.need_browser("VM14", "装饰彩色面积占比", "需要首屏截图像素统计")
    rep.need_browser("VM16", "左右边距对称", "需要渲染后的盒模型")
    rep.need_browser("VM18", "首屏焦点", "需要 h1 实际字号 vs 视口 / 图占比")
    rep.need_browser("VM19", "空白屏 / 连续留白", "需要逐屏填充度")
    rep.need_browser("VM20", "单侧挤压", "需要每节的左右边界")
    rep.need_browser("VM23", "真实动效元素数", "需要 animationstart/transitionrun 计数")
    rep.need_browser("VM30", "手机端侧栏占比", "需要 <600px 下的侧栏宽度")
    rep.need_browser("VM34", "无标题小节", "需要小节字数与高度")

    # ── 若提供了 --dom，把可判的直接判掉 ──────────────────────
    if dom:
        m = dom.get("margins") or {}
        if "left" in m and "right" in m:
            diff = abs(m["left"] - m["right"])
            if diff >= 40:
                rep.add("VM16", "P1", "左右边距不对称",
                        "--dom", f"左 {m['left']}px / 右 {m['right']}px（差 {diff}px）",
                        "统一容器 max-width + margin-inline:auto，不要在单侧加 padding")
        if dom.get("emptyScreens", 0) >= 2:
            rep.add("VM19", "P0", "空白屏过多",
                    "--dom", f"{dom['emptyScreens']} 屏填充度 <20%",
                    "每屏必须有文本/图/色块之一达到 20% 面积；刻意留白要放图或色块")
        if dom.get("colourShare") is not None and dom["colourShare"] > 0.12:
            rep.add("VM14", "P1", "装饰彩色面积过大",
                    "--dom", f"{dom['colourShare'] * 100:.1f}%（上限 12%，研究实测约 3%）",
                    "把颜色收回到「数据 + 唯一主操作」，其余用中性色阶")
        if dom.get("motionElements") is not None and dom["motionElements"] < 8:
            rep.add("VM23", "P2", "页面近乎全静",
                    "--dom", f"{dom['motionElements']} 个元素有动效（下限 8）",
                    "至少让入场、悬停、状态切换三处有动")
        if dom.get("lopsided", 0) >= 2:
            rep.add("VM20", "P1", "单侧挤压",
                    "--dom", f"{dom['lopsided']} 个小节内容偏一侧（空侧 ≥42% 宽）",
                    "补对称内容，或把该节改成满幅/居中")
        if dom.get("untitledSections", 0) >= 2:
            rep.add("VM34", "P0", "无标题小节",
                    "--dom", f"{dom['untitledSections']} 个 ≥30 词且 ≥200px 高的小节没有标题",
                    "每节补一个说真话的标题，不要用「更多」这种空标题")


# ══ 第二轮新增的检查族 ══════════════════════════════════════════════

HEX_ANY = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
BG_DECL = re.compile(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8})", re.I)
FG_DECL = re.compile(r"(?<!background-)(?<!background)color\s*:\s*(#[0-9a-fA-F]{3,8})", re.I)
BORDER_DECL = re.compile(r"border(?:-[a-z]+)?\s*:[^;{}]*?(#[0-9a-fA-F]{3,8})", re.I)


def _rgb(hx: str):
    h = hx.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return None
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hsl(hx: str):
    """→ (色相 0–360, 饱和度 0–1, 明度 0–1)；解析失败返回 None。"""
    c = _rgb(hx)
    if not c:
        return None
    r, g, b = (v / 255 for v in c)
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    d = mx - mn
    if d == 0:
        return 0.0, 0.0, l
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        hu = ((g - b) / d) % 6
    elif mx == g:
        hu = (b - r) / d + 2
    else:
        hu = (r - g) / d + 4
    return hu * 60, s, l



CHART_IMPORT = re.compile(
    r"from\s+['\"](?:chart\.js|react-chartjs-2|recharts|echarts|echarts-for-react|"
    r"d3|apexcharts|react-apexcharts|highcharts|@nivo/[\w-]+|victory|@visx/[\w-]+)"
    r"|require\(\s*['\"](?:chart\.js|echarts|d3|apexcharts|highcharts)", re.I)
CHART_FALLBACK = re.compile(
    r"<table\b|<figcaption\b|role\s*=\s*['\"]img['\"][^>]*aria-label"
    r"|aria-label\s*=\s*['\"][^'\"]{8,}", re.I)


def _chart_a11y(rep: Report, all_text: dict, html: str):
    """VM49：图表不能只靠颜色编码，且必须有文字兜底。

    两条要求来自同一个现实：红绿分辨障碍在男性里约占 8%，
    「红涨绿跌」这类设计对他们是完全不可读的；读屏用户则连图形都拿不到。
    """
    blob = "\n".join(t for t in all_text.values())
    if not CHART_IMPORT.search(blob):
        return
    if CHART_FALLBACK.search(html):
        return
    rep.add("VM49", "P1", "图表缺文字兜底",
            "图表所在文件",
            "检测到图表库，但全页没有 table / figcaption / 带 aria-label 的图形",
            "三条一起做：① 不只靠颜色区分（加线型、点形、直接标注）"
            "② 旁边给表格或一句话摘要 ③ 系列名直接标在线上。"
            "自检：把图打成灰度，还能读出哪个是哪个吗？")


def _late_wave_tells(rep: Report, all_text: dict, html: str):
    """VM36 奶油+陶土；VM37 eyebrow 标签；VM38 序号标签；VM39 等宽当标签语态。"""
    # ── VM36：米黄/奶油底 + 陶土/锈橙 同时出现 ──
    # 这是当前最认得出的长相：它是"第一二波的药方"本身。
    cream, clay = [], []
    for p, t in all_text.items():
        for m in BG_DECL.finditer(t):
            r = _hsl(m.group(1))
            c = _rgb(m.group(1))
            if not r or not c:
                continue
            hu, _s, l = r
            chroma = max(c) - min(c)   # 绝对彩度比 HSL 饱和度稳：很亮的颜色 HSL 饱和度会虚高
            # 奶油：暖色相、很亮、有可辨的暖调（纯白/象牙/浅灰不算）
            if 22 <= hu <= 62 and l >= 0.80 and 6 <= chroma <= 48:
                cream.append((m.group(1).lower(), p, line_of(t, m.start())))
        # 陶土既可能写成文字色，也可能写成边框色——只查 color 会漏掉
        # 「米黄底 + 褐色描边」这种最常见的长相（实测踩到）
        for RX in (FG_DECL, BORDER_DECL):
            for m in RX.finditer(t):
                r = _hsl(m.group(1))
                c = _rgb(m.group(1))
                if not r or not c:
                    continue
                hu, _s, l = r
                chroma = max(c) - min(c)
                # 陶土/锈橙/砖红：橙红相、绝对彩度高、中低明度
                if 8 <= hu <= 32 and chroma >= 60 and 0.22 <= l <= 0.64:
                    clay.append((m.group(1).lower(), p, line_of(t, m.start())))
    if cream and clay:
        c0, cp, cl = cream[0]
        y0, yp, yl = clay[0]
        rep.add("VM36", "P1", "奶油底 + 陶土强调同现",
                f"{rel(cp)}:{cl} / {rel(yp)}:{yl}",
                f"奶油 {c0} + 陶土 {y0}——这对组合是当前最泛滥的长相",
                "两者只留一个：暖靠低彩石材（饱和度 <15%）、深墨、真实照片或一整块暖色场，"
                "不靠米黄+砖红。品牌本身就拥有这两个色时，登记豁免并写清谁认的")

    # ── VM37：标题上方的 eyebrow / kicker 小标签（硬禁，挣不回来）──
    tag = re.search(r'class\s*=\s*["\'][^"\']*\b(eyebrow|kicker|overline|pretitle'
                    r'|suptitle|pre-title|section-label)\b', html, re.I)
    if tag:
        ln = html[:tag.start()].count("\n") + 1
        rep.add("VM37", "P1", "标题上方的装饰性小标签",
                f"HTML:{ln}",
                f"命中「{tag.group(1)}」标签——这类标签是用来替代标题的，"
                "而标题本该自己承载重量",
                "删掉它，把它的词并进标题，或放到标题下面当第一句。"
                "这一条不接受「但我们的品牌需要」的理由")

    # ── VM38：01/02/03 式序号标签（序列真承载信息时才算合理）──
    nums = re.findall(r">\s*0[1-9]\s*<", html)
    if len(nums) >= 3:
        rep.add("VM38", "P2", "01/02/03 式序号标签",
                "HTML", f"{len(nums)} 处裸序号",
                "序号只有在「顺序本身是信息」时才成立（步骤、名次）。"
                "否则用位置、尺度或文字表达顺序")

    # ── VM39：等宽字体被当「技术感」语态，而不是给代码/数据 ──
    for p, t in all_text.items():
        for m in re.finditer(r"([^{}]{1,120})\{([^{}]*)\}", t):
            sel, body = m.group(1), m.group(2)
            fam = re.search(r"font-family\s*:\s*([^;}]+)", body, re.I)
            if not fam:
                continue
            first = fam.group(1).split(",")[0].strip().strip("\"'").lower()
            caps = re.search(r"text-transform\s*:\s*uppercase", body, re.I)
            if first in MONO_HINT and caps:
                ln = line_of(t, m.start())
                rep.add("VM39", "P1", "等宽字体当标签语态",
                        f"{rel(p)}:{ln}",
                        f"选择器「{' '.join(sel.split())[-28:]}」用等宽 + 全大写",
                        "等宽只给代码、数据、度量。小号大写标签本身已是硬禁，"
                        "再叠等宽等于声明「这是生成器做的」")
                break


def _browser_surfaces(rep: Report, all_text: dict, html: str):
    """VM44：浏览器自带的零件没有收编——最便宜的「造过 vs 拼过」信号。"""
    if not html.strip():
        return
    blob = "\n".join(t for t in all_text.values())
    # 每项都给「原生 CSS」与「工具类」两种写法，避免把 Tailwind/utility
    # 项目误判为没做（它们靠类名生效，源码里看不到 ::selection）
    wants = {
        "选中色": r"::selection|\bselection:",
        "光标色": r"caret-color\s*:|\bcaret-\[|\bcaret-",
        "焦点环": r":focus-visible|\bfocus-visible:",
        "下划线偏移": r"text-underline-offset\s*:|\bunderline-offset-",
        "等宽数字": r"font-variant-numeric\s*:|\btabular-nums\b",
        "滚动条": r"::-webkit-scrollbar|scrollbar-color\s*:|\bscrollbar-",
    }
    missing = [k for k, pat in wants.items() if not re.search(pat, blob, re.I)]
    if len(missing) >= 3:
        rep.add("VM44", "P1", "浏览器零件未收编",
                "全站 CSS",
                f"缺 {len(missing)}/6 项：{'、'.join(missing)}",
                "补齐选中色、光标色、焦点环、下划线偏移、等宽数字、滚动条。"
                "这六项是「有人造过这个页面」最便宜的证据，也是模型最稳定跳过的一组")


def _type_hygiene(rep: Report, all_text: dict, html: str):
    """VM41 两端对齐；VM42 正文全大写；VM43 hover 改字重；VM45 标题/正文比。"""
    for p, t in all_text.items():
        just = re.search(r"text-align\s*:\s*justify", t, re.I)
        if just:
            sel = selector_at(t, just.start())
            rep.add("VM41", "P1", "两端对齐",
                    f"{rel(p)}:{line_of(t, just.start())}",
                    f"选择器「{sel[:28]}」用了 justify",
                    "西文会被拉出字间白河、中文会被拉开标点。改成左对齐，靠行宽控制阅读节奏")

        caps = [m for m in re.finditer(r"([^{}]{1,120})\{([^{}]*)\}", t)
                if re.search(r"text-transform\s*:\s*uppercase", m.group(2), re.I)
                and is_body_text(m.group(1))]
        if caps:
            m = caps[0]
            rep.add("VM42", "P1", "正文全大写",
                    f"{rel(p)}:{line_of(t, m.start())}",
                    f"正文选择器「{' '.join(m.group(1).split())[-24:]}」设了 uppercase",
                    "全大写只给短标签，且要加 0.06em 以上字距。正文全大写会失去词形轮廓，"
                    "读速下降约两成")

    # VM43：hover 改字重会让整段重排
    for p, t in all_text.items():
        m = re.search(r"([^{}]{1,160}:hover[^{}]{0,80})\{([^{}]*font-weight[^{}]*)\}", t)
        if m:
            rep.add("VM43", "P1", "hover 改字重",
                    f"{rel(p)}:{line_of(t, m.start())}",
                    f"选择器「{' '.join(m.group(1).split())[-30:]}」在悬停时改 font-weight",
                    "字重一变字宽就变，整行重排、页面抖动。悬停用背景、边线、位移或颜色")

    # VM45：标题与正文的尺度对比
    sizes = []
    for p, t in all_text.items():
        for m in FS_RE.finditer(t):
            v = px(float(m.group(1)), m.group(2).lower())
            if 6 <= v <= 240:
                sizes.append((round(v, 1), selector_at(t, m.start())))
    if sizes:
        heads = [v for v, sel in sizes if re.search(r"(?:^|[\s,>])(h1|h2|\.hero|\.display|\.title)\b", sel or "", re.I)]
        bodies = [v for v, sel in sizes if is_body_text(sel)]
        if heads and bodies:
            hmax, bmed = max(heads), sorted(bodies)[len(bodies) // 2]
            if bmed > 0 and hmax / bmed < 3.0:
                rep.add("VM45", "P1", "标题与正文尺度对比不足",
                        "全站字号",
                        f"最大标题 {hmax}px ÷ 正文中位 {bmed}px = {hmax / bmed:.1f}×（建议 ≥3×，"
                        "强站实测约 4.3×）",
                        "把标题放大或把正文收回 16–18px。层级主要靠尺度差，不靠加粗和颜色")


def _depth_hygiene(rep: Report, all_text: dict):
    """VM46 零偏移彩色光晕；VM47 硬偏移零模糊投影。"""
    for p, t in all_text.items():
        for m in re.finditer(r"box-shadow\s*:\s*([^;}]+)", t, re.I):
            v = m.group(1).strip()
            ln = line_of(t, m.start())
            zero_off = re.match(r"0\s+0\s+", v)
            colored = bool(re.search(r"rgba?\(\s*(?!0\s*,\s*0\s*,\s*0)[1-9]", v)) or \
                      bool(re.search(r"#(?!0{3}|0{6}|fff|ffffff)[0-9a-fA-F]{3,6}", v))
            if zero_off and colored:
                rep.add("VM46", "P1", "零偏移彩色光晕",
                        f"{rel(p)}:{ln}", f"box-shadow: {v[:44]}",
                        "零偏移 + 有颜色 = 装饰，不是深度。深度需要偏移 + 柔化；"
                        "要强调就用色块或字号，不要打光")
                break
        hard = re.search(r"box-shadow\s*:\s*(\d+)px\s+(\d+)px\s+0(?:px)?\b", t, re.I)
        if hard and int(hard.group(1)) >= 3:
            rep.add("VM47", "P2", "硬偏移零模糊投影",
                    f"{rel(p)}:{line_of(t, hard.start())}",
                    f"box-shadow: {hard.group(0)[:40]}",
                    "这是新粗野语言专属；世界观没选它就不要用。"
                    "要深度就加柔化，不要块状影子")



def _measure_and_rhythm(rep: Report, all_text: dict, html: str):
    """VM06 行宽 / VM09 首屏标题 / VM15 节距 / VM35 文案贴边。"""
    for p, t in all_text.items():
        # VM06 行宽
        for m in re.finditer(r"([^{}]{1,120})\{([^{}]*max-width\s*:\s*([\d.]+)(ch|px)[^{}]*)\}",
                             t, re.I):
            sel, body, val, unit = m.group(1), m.group(2), float(m.group(3)), m.group(4).lower()
            # 只看「最后一个复合选择器就是正文元素」的规则。
            # `.wrap{max-width:880px}` 是容器，正文宽度通常另有 `p{max-width:66ch}` 约束——
            # 拿容器宽度判行宽会冤枉每一个正常布局（实测踩到）。
            last = re.split(r"[\s>+~]+", " ".join(sel.split()))[-1] if sel.strip() else ""
            if not is_body_text(last):
                continue
            ch = val if unit == "ch" else val / 8.2   # 中文/西文混排约 8.2px 一字宽
            if ch > 88:
                rep.add("VM06", "P1", "行宽过宽",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        f"正文容器 max-width {m.group(3)}{unit} ≈ {ch:.0f} 字符（上限 88，理想 65–75）",
                        "收到 65–75ch。超过约 88 字符时眼睛回扫会丢行，读速明显下降")
                break

        # VM09 首屏标题绝对字号
        for m in re.finditer(r"([^{}]{1,80}\bh1\b[^{}]{0,40})\{([^{}]*font-size\s*:\s*([\d.]+)(px|rem)[^{}]*)\}",
                             t, re.I):
            v = float(m.group(3)) * (16 if m.group(4).lower() == "rem" else 1)
            if v < 32:
                rep.add("VM09", "P0", "首屏标题过小",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        f"h1 只有 {v:.0f}px（桌面下限 32px，实测获奖站多在 50–150px）",
                        "把 h1 提到 ≥32px，手机 ≥26px。标题是首屏唯一能说清「这是什么」的东西，"
                        "字号不够就等于没有焦点")
                break

        # VM15 节距
        for m in re.finditer(r"([^{}]{1,80}\bsection\b[^{}]{0,40})\{([^{}]*"
                             r"(?:margin|padding)(?:-block|-top)?\s*:\s*([\d.]+)px[^{}]*)\}",
                             t, re.I):
            v = float(m.group(3))
            if 0 < v < 72:
                rep.add("VM15", "P1", "节距过密",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        f"小节间距 {v:.0f}px（桌面建议 120–240px，手机 72–112px）",
                        "把节间距拉开到节内距的 2 倍以上；相关的东西近、不相关的远，"
                        "分组是靠间距差表达出来的")
                break

        # VM35 文案贴边（只在明确设了过小的横向内距时才报，避免误判默认 UA 边距）
        for m in re.finditer(r"([^{}]{1,100})\{([^{}]*"
                             r"(?:padding|padding-inline|padding-left)[^;{}]*?([\d.]+)px[^{}]*)\}",
                             t, re.I):
            sel, body, val = m.group(1), m.group(2), float(m.group(3))
            if not re.search(r"(?:^|[\s,>])(?:body|main|\.wrap|\.container|\.page|\.layout|\.content)\b",
                             sel or "", re.I):
                continue
            if 0 < val < 12:
                rep.add("VM35", "P1", "正文贴边",
                        f"{rel(p)}:{line_of(t, m.start())}",
                        f"「{' '.join(sel.split())[-24:]}」横向内距只有 {val:.0f}px（下限 12，建议 16–32）",
                        "正文离屏边至少 12px（桌面 16–32px）。贴边的字会被圆角裁掉，"
                        "而且在刘海屏上直接落到不可点区域")
                break


def _token_map(all_text: dict) -> dict:
    """把 `--name: #hex` 收成一张表，供规则把 var(--x) 还原成真实色值。

    为什么必须有：我们的规范要求「颜色只走令牌」，于是主按钮几乎总是
    `background: var(--accent)`。只认十六进制的话，凡是做对了的项目
    在这条规则下全部"查不到"，等于永远不报。
    """
    m = {}
    for t in all_text.values():
        for mm in re.finditer(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\b", t):
            m.setdefault(mm.group(1), mm.group(2))
    return m


BG_ANY = re.compile(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8}|var\(\s*(--[\w-]+)\s*\))",
                    re.I)


def _emphasis_coherence(rep: Report, all_text: dict, html: str):
    """VM50：选中/激活态用了和主操作不同的色系。

    实测踩到：一个排课弹窗里「保存」是绿色，「选中的课程类型」是纯黑，
    提示条又是米黄+褐边——同一屏三套强调语言，用户说"颜色混乱"。
    这条只判最机械的部分：**主操作是高彩度色，而选中态是近中性（黑/灰）或另一个色相**。
    """
    PRIMARY_KEYS = ("button", ".btn", ".button", "btn-primary",
                    'type="submit', "type='submit")
    STATE_KEYS = ("active", "selected", "current", "checked", "is-on",
                  "aria-pressed", "--on")
    BLOCK = re.compile(r"([^{}]{1,160})\{([^{}]*)\}", re.S)
    tokens = _token_map(all_text)

    for p, t in all_text.items():
        primary, states = [], []
        for m in BLOCK.finditer(t):
            sel = " ".join(m.group(1).split()).lower()
            body = m.group(2)
            bg = BG_ANY.search(body)
            if not bg:
                continue
            hx = bg.group(1) if bg.group(1).startswith("#") else tokens.get(bg.group(2))
            if not hx:
                continue
            c, h = _rgb(hx), _hsl(hx)
            if not c or not h:
                continue
            chroma = max(c) - min(c)
            hu = h[0]
            if any(k in sel for k in PRIMARY_KEYS) and chroma >= 40:
                primary.append((hu, hx.lower(), sel[-28:]))
            elif any(k in sel for k in STATE_KEYS):
                states.append((chroma, hu, hx.lower(), sel[-28:], line_of(t, m.start())))
        if not primary or not states:
            continue
        ph = primary[0][0]
        neutral = [s for s in states if s[0] < 14]
        far = [s for s in states if s[0] >= 14
               and min(abs(s[1] - ph), 360 - abs(s[1] - ph)) > 60]
        if neutral:
            _c, _hu, hx, sel, ln = neutral[0]
            rep.add("VM50", "P2", "选中态与主操作不同色系",
                    f"{rel(p)}:{ln}",
                    f"主操作用 {primary[0][1]}（彩度高），选中态「{sel}」用 {hx}（近中性）",
                    "选中态优先用主色的明度阶（accent 的 90%/80% 档），"
                    "让「当前/选中/主操作」是同一套强调语言。"
                    "确实要做单色设计，主操作也该一起去掉彩色——两者不能各说各的")
        elif far:
            _c, hu2, hx, sel, ln = far[0]
            gap = min(abs(hu2 - ph), 360 - abs(hu2 - ph))
            rep.add("VM50", "P2", "选中态用了另一个色相",
                    f"{rel(p)}:{ln}",
                    f"主操作 {primary[0][1]} 与选中态 {hx} 色相相差 {gap:.0f}°",
                    "同一屏的强调色只应有一个色相家族。选中/激活态取它的明度阶，不要另起一个色")


def _reveal_at_rest(rep: Report, all_text: dict):
    """VM48：初始 opacity:0 的区块——内容在静止状态不可见。"""
    HIDE_OK = re.compile(r"hidden|closed|modal|drawer|menu|popover|tooltip|sr-only"
                         r"|visually-hidden|is-open|active", re.I)
    for p, t in all_text.items():
        for m in re.finditer(r"([^{}]{1,140})\{([^{}]*)\}", t):
            sel, body = m.group(1), m.group(2)
            if HIDE_OK.search(sel or ""):
                continue
            if not re.search(r"opacity\s*:\s*0(?:\.0+)?\s*(?:;|$)", body, re.I):
                continue
            if not re.search(r"transform\s*:\s*translate[XY]?", body, re.I):
                continue
            # 同一条规则里有动画/过渡说明它会被唤起，属于正常做法
            if re.search(r"(animation|transition)\s*:", body, re.I):
                continue
            if not re.search(r"section|hero|block|card|reveal|panel|row|grid", sel or "", re.I):
                continue
            rep.add("VM48", "P1", "内容在静止状态不可见",
                    f"{rel(p)}:{line_of(t, m.start())}",
                    f"「{' '.join(sel.split())[-26:]}」opacity:0 + 位移，且无动画声明",
                    "内容必须在首帧就在位；入场只移动已经存在的东西，"
                    "不要留一屏空白等地淡入（动效失败会留下空白带）")
            break


def main(argv):
    args = argv[1:]
    root = None
    if "--root" in args:
        i = args.index("--root")
        if i + 1 < len(args):
            root = args[i + 1]
    dom = None
    if "--dom" in args:
        i = args.index("--dom")
        if i + 1 < len(args):
            p = Path(args[i + 1])
            if p.exists():
                try:
                    dom = json.loads(p.read_text(encoding="utf-8"))
                except Exception as e:
                    print(f"[--dom 解析失败] {e}")
                    return 2
            else:
                print(f"[--dom 文件不存在] {p}")
                return 2
    min_sev = "P3"
    if "--min-sev" in args:
        i = args.index("--min-sev")
        if i + 1 < len(args):
            min_sev = args[i + 1].upper()

    root_path = find_root(root)
    files = collect(root_path)
    # --json 必须是纯 JSON（可被 json.load 直接吃），人读表头只在非 json 时打
    if "--json" not in args:
        print(f"视觉度量门禁  root={root_path}  文件={len(files)}")
    if not files:
        if "--json" in args:
            print(json.dumps({"root": str(root_path), "files": 0,
                              "findings": [], "needBrowser": [],
                              "skip": "没有界面文件（.html/.css/.vue/.svelte/.tsx/.jsx）"},
                             ensure_ascii=False, indent=2))
        else:
            print("[SKIP] 没有界面文件（.html/.css/.vue/.svelte/.tsx/.jsx）——本条不适用")
        return 3

    rep = Report()
    check(rep, root_path, files, dom)

    hits = [h for h in rep.hits if SEV_ORDER.get(h["sev"], 9) <= SEV_ORDER.get(min_sev, 3)]
    hits.sort(key=lambda h: (SEV_ORDER.get(h["sev"], 9), h["id"]))

    if "--json" in args:
        print(json.dumps({"root": str(root_path), "files": len(files),
                          "findings": hits,
                          "needBrowser": [] if dom else rep.skipped},
                         ensure_ascii=False, indent=2))
        return 1 if any(h["sev"] == "P0" for h in hits) else 0

    if not hits:
        print("\n[PASS] 静态可判的度量项无命中。")
    for h in hits:
        print(f"\n[{h['sev']}] {h['id']} {h['name']}")
        print(f"   位置  {h['where']}")
        print(f"   实测  {h['msg']}")
        print(f"   怎么改 {h['fix']}")

    if not dom:
        print(f"\n--- 需浏览器实测（{len(rep.skipped)} 条，本次未跑）---")
        for s in rep.skipped:
            print(f"  {s['id']:<7}{s['name']:<14}{s['what']}")
        print("\n  跑法：用 Playwright/Puppeteer 量好后写 .design/metrics.json，"
              "再 --dom .design/metrics.json 重跑。")
        print("  **跳过不等于通过——交付说明里要写清哪几条没跑。**")

    p0 = [h for h in hits if h["sev"] == "P0"]
    print(f"\n合计 {len(hits)} 处（P0 {len(p0)}）")
    return 1 if p0 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
