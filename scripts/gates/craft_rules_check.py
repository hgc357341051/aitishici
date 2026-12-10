#!/usr/bin/env python3
"""设计工艺检查 —— CR01–CR10（纯标准库）。

判据来自对 247 个获奖站点的实证研究：高分站与低分站的使用率差异极大
（图标卡 1% vs 28%、药丸徽章 14% vs 34%、渐变 22% vs 52%、静态阴影 24% vs 48%、
全大写字距标签 16% vs 57%）。这些不是审美偏好，是统计信号。

用法:
    python3 craft_rules_check.py [--root DIR]
    python3 craft_rules_check.py --mode operate     # 后台/工具类，放宽图片与动效要求
退出码: 0 通过 / 1 不通过 / 2 参数 / 3 没有页面（不适用）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}
UI_EXT = {".html", ".htm", ".vue", ".svelte", ".jsx", ".tsx", ".css", ".scss",
          ".wxml", ".wxss", ".axml", ".acss"}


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
        return ((p / "package.json").exists() or (p / "src").is_dir()
                or (p / "app").is_dir() or bool(list(p.glob("*.html"))))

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


def _hexes(text: str):
    out = []
    for m in re.finditer(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", text):
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        out.append(tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)))
    return out


def _template_tells(text: str):
    """识别三套主流 AI 模板。它们不是错，是「默认」——需要作者能说出为什么。"""
    cs = _hexes(text)
    def has(fn):
        return any(fn(c) for c in cs)

    cream = has(lambda c: c[0] >= 235 and c[1] >= 225 and c[2] >= 195 and 15 <= c[0] - c[2] <= 70)
    terra = has(lambda c: 140 <= c[0] <= 215 and 55 <= c[1] <= 135 and 40 <= c[2] <= 110
                       and c[0] > c[1] > c[2])
    nearblack = has(lambda c: max(c) <= 32)
    acid = has(lambda c: c[1] >= 200 and c[0] <= 215 and c[2] <= 150)
    vermilion = has(lambda c: c[0] >= 220 and c[1] <= 110 and c[2] <= 70)
    serif = bool(re.search(r"(?i)font-family\s*:[^;}]*(georgia|times|garamond|playfair|"
                           r"noto serif|source serif)", text))
    hairlines = len(re.findall(r"(?i)border(-(top|bottom|left|right))?\s*:\s*1px", text))
    zero_radius = len(re.findall(r"(?i)border-radius\s*:\s*0", text))

    out = []
    if cream and terra:
        out.append("CR11  奶油底 + 陶土强调（模板 A）" + ("，且用了衬线标题" if serif else ""))
    if nearblack and (acid or vermilion):
        out.append("CR12  近黑底 + 酸绿/朱红强调（模板 B）")
    if hairlines >= 4 and zero_radius >= 2 and serif:
        out.append("CR13  报纸细线风：多处 1px 边线 + 零圆角 + 衬线（模板 C）")
    return out


def _app_checks(text: str, low: str, mode: str):
    """应用界面专项（AP01–AP05）。只在像工作界面的页面里跑，避免误伤落地页。"""
    looks_app = mode in ("operate",) or "<table" in low or 'role="navigation"' in low \
        or "sidebar" in low or "data-app" in low
    if not looks_app:
        return []
    out = []
    if "<h1" not in low:
        out.append("AP01  没有 h1——工作界面也要一个名词标题（18–32px），不是靠 logo 认路")
    if re.search(r"tr\s*:\s*nth-child\(\s*(even|odd)\s*\)[^{]*\{[^}]*background", low) \
            or "zebra" in low:
        out.append("AP02  出现斑马纹——实测 0/23 的真实界面用斑马纹，用留白或 1px 行线")
    if re.search(r"th[^{]*\{[^}]*text-transform\s*:\s*uppercase", low) \
            or re.search(r"<th[^>]*class=[\"'][^\"']*uppercase", low):
        out.append("AP03  表头全大写——改成 12px 灰色句首大写")
    bad = [w for w in ("lorem ipsum", "john doe", "jane doe", "acme", "user 1", "foo bar")
           if w in low]
    if bad:
        out.append(f"AP04  出现占位数据 {'、'.join(bad)}——用可信的示例数据，并在报告里列出待替换")
    if low.count('type="checkbox"') >= 4 and "<table" in low:
        out.append("AP05  每行都有勾选框——只有存在批量操作时才加")
    return out


CJK = re.compile(r"[\u4e00-\u9fff]")
INDIGO = ("#6366f1", "#4f46e5", "#4338ca", "#3730a3", "#8b5cf6", "#7c3aed", "#a855f7")


def _cjk_checks(text: str) -> list[str]:
    """CR16–CR17：中文排版。不只看 h1——组件化/小程序常用 .title 这类类名，
    所以按「字号是否达到展示级」判定（≥32px 或 ≥64rpx）。"""
    if not CJK.search(text):
        return []
    out = []
    seen16 = seen17 = False

    for sel, body in re.findall(r"([^{}]*)\{([^}]*)\}", text, re.S):
        m = re.search(r"font-size\s*:\s*([\d.]+)(px|rpx|rem)", body)
        if not m:
            continue
        size, unit = float(m.group(1)), m.group(2)
        display = (unit == "px" and size >= 32) or (unit == "rpx" and size >= 64) \
            or (unit == "rem" and size >= 2)
        is_heading = re.search(r"\bh[1-6]\b", sel)
        if not (display or is_heading):
            continue
        name = re.split(r"[}>\n]", sel.strip())[-1].strip()[:26] or "?"

        lh = re.search(r"line-height\s*:\s*([\d.]+)\b", body)
        if lh and float(lh.group(1)) < 1.25 and not seen16 and float(lh.group(1)) < 2:
            out.append(f"CR16  「{name}」中文标题行高 {lh.group(1)}（<1.25 会黏行，中文应 1.3–1.4）")
            seen16 = True

        ls = re.search(r"letter-spacing\s*:\s*(-[\d.]+)(em|px)", body)
        if ls and not seen17:
            out.append(f"CR17  「{name}」中文被加了负字距 {ls.group(1)}{ls.group(2)}（中文应为 0）")
            seen17 = True

    return out


def _caps_check(text: str) -> list[str]:
    """CR18：全大写必须配 ≥0.06em 正字距。"""
    if not re.search(r"(?i)text-transform\s*:\s*uppercase", text):
        return []
    tracks = [float(x) for x in re.findall(r"letter-spacing\s*:\s*([\d.]+)em", text)]
    if not any(t >= 0.06 for t in tracks):
        return ["CR18  用了全大写但没有 ≥0.06em 的字距——字母会挤成一团"]
    return []


def _indigo_check(low: str) -> list[str]:
    """CR19：默认靛蓝是 AI 生成最稳的指纹。"""
    hits = [c for c in INDIGO if c in low]
    if hits:
        return [f"CR19  出现默认靛蓝/紫 {', '.join(hits[:3])}——这是最稳的 AI 指纹，换成自己的强调色"]
    return []


def _a11y_checks(text: str, low: str) -> list[str]:
    """CR20–CR22：无障碍里成本最低、最常被漏的三条。"""
    out = []

    # CR20 <a> 没有 href —— 不可聚焦、键盘不可用
    bare = re.findall(r"<a\b(?![^>]*\bhref=)[^>]*>", text, re.I)
    if bare:
        out.append(f"CR20  {len(bare)} 个 <a> 没有 href——不可聚焦、键盘不可用；导航用 <a href>，动作用 <button>")

    # CR21 输入框没有可访问名称
    inputs = re.findall(r"<input\b[^>]*>", text, re.I)
    labels = set(re.findall(r"<label[^>]*\bfor=[\"']([^\"']+)", text, re.I))
    ids = set(re.findall(r"<input\b[^>]*\bid=[\"']([^\"']+)", text, re.I))
    naked = []
    for tag in inputs:
        if re.search(r"(?i)type=[\"'](hidden|submit|button|reset|image)[\"']", tag):
            continue
        if re.search(r"(?i)aria-label=|aria-labelledby=", tag):
            continue
        m = re.search(r"(?i)\bid=[\"']([^\"']+)", tag)
        if m and m.group(1) in labels:
            continue
        naked.append(tag[:40])
    if naked:
        out.append(f"CR21  {len(naked)} 个输入框没有可访问名称（label/for、aria-label 都没有）——实测 51% 的站点栽在这")

    # CR22 删掉焦点轮廓却没有替代
    if re.search(r"(?i)outline\s*:\s*(none|0)", text) and "focus-visible" not in low:
        out.append("CR22  用 outline:none 去掉了焦点轮廓，但没有 :focus-visible 替代——三重失败（1.4.11/2.4.7/2.4.13）")
    return out


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    mode = argv[argv.index("--mode") + 1] if "--mode" in argv else "persuade"

    files = [p for p in root.rglob("*") if p.suffix in UI_EXT and p.is_file()
             and not (SKIP & set(p.parts))]
    if not files:
        print("[N/A] 没有页面文件（html/vue/svelte/jsx/css）")
        return 3

    text = "\n".join(p.read_text("utf-8", errors="ignore") for p in files)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)   # 注释不算可见文案
    low = text.lower()
    fails, warns = [], []

    # CR01 抬头小标签：标题上方的小字/徽章
    if re.search(r"class=[\"'][^\"']*(eyebrow|kicker|overline|pre-?title)[^\"']*[\"']", low) \
            or re.search(r"<(span|div|p)[^>]*class=[\"'][^\"']*badge[^\"']*[\"'][^>]*>[^<]{1,24}</\1>\s*<h[12]",
                         text, re.S):
        fails.append("CR01  出现「抬头小标签」（标题上方的小字/徽章）——高分站 16% vs 低分站 57%")

    # CR02 索引编号
    if re.search(r">\s*0\d\s*<", text) or re.search(r"class=[\"'][^\"']*(index|step-?num|numbering)[^\"']*[\"']", low) \
            or re.search(r"\(\s*00\d\s*\)", text):
        fails.append("CR02  出现索引编号（01/02/03 或 (001)）——内容不是序列时，编号是装饰")

    # CR03 发丝线：hr 或 1px 上/下边线
    # 应用界面（operate）允许 1px 边框与行线，只有页面才把细线当装饰
    if mode in ("operate",):
        if "<hr" in low:
            warns.append("CR03  出现 <hr> 分隔——工作界面用行线或留白，不用分隔元素")
    elif "<hr" in low or re.search(r"(?i)border-(top|bottom)\s*:\s*1px\s+solid", text) \
            or re.search(r"(?i)border-(top|bottom)-width\s*:\s*1px", text):
        warns.append("CR03  出现发丝线分隔（hr / 1px 边线）——改用留白、色阶或比例变化")

    # CR04 玻璃拟态
    if re.search(r"(?i)backdrop-filter\s*:\s*[^;]*blur", text):
        fails.append("CR04  使用玻璃拟态（backdrop-filter blur）——已成都市传说式装饰")

    # CR05 静态阴影/发光（排除弹窗、菜单、悬停态）
    shadows = []
    for i, line in enumerate(text.splitlines(), 1):
        if not re.search(r"(?i)box-shadow\s*:\s*(?!none)", line):
            continue
        ctx = " ".join(text.splitlines()[max(0, i - 4):i + 1]).lower()
        if any(k in ctx for k in ("hover", "focus", "active", "dialog", "modal",
                                  "popover", "dropdown", "menu", "tooltip", "toast")):
            continue
        shadows.append(i)
    if shadows:
        fails.append(f"CR05  {len(shadows)} 处静态阴影/发光（高分站 24% vs 48%）——用明度台阶代替")

    # CR06 图片下限（只对营销页；operate 模式跳过）
    # 带表单+列表的属于应用界面，不是营销页——不适用「≥4 张真实图」
    is_app = bool(re.search(r"<form\b|<input\b", low)) and bool(re.search(r"<ul\b|<ol\b|<table\b", low))
    is_marketing = (("<h1" in low) or ('class="hero' in low)) \
                   and mode not in ("operate", "read") and not is_app
    if is_marketing:
        imgs = len(re.findall(r"<img\s", low))
        bgs = len(re.findall(r"url\([^)]*\.(?:jpg|jpeg|png|webp|avif)", low))
        real = imgs + bgs
        if real < 4:
            fails.append(f"CR06  真实图片只有 {real} 张，营销页下限 4 张（通常 6–12 张）")

    # CR07 图标特性卡：卡片里放图标，重复 ≥3
    cards = re.findall(r"class=[\"'][^\"']*card[^\"']*[\"'][^>]*>(?:(?!</?div).){0,400}?"
                       r"(<svg|<i[^>]+class=[\"']ri-)", text, re.S)
    if len(cards) >= 3:
        fails.append(f"CR07  疑似图标特性卡 ×{len(cards)}（高分站 1% vs 28%）——用有差异的版面")

    # CR08 字体家族 >2（**逐页**统计）
    # 之前把所有页面拼起来数，`templates/` 这种"多套风格并存"的目录会被合并计数：
    # 一份宋体预设 + 一份黑体预设 = 4 个家族 → 两个都没超标的页面一起被判违规。
    GENERIC = ("inherit", "initial", "sans-serif", "serif", "monospace",
               "system-ui", "ui-sans-serif", "ui-serif")
    worst = (0, "", [])
    for f in files:
        ft = re.sub(r"<!--.*?-->", " ", f.read_text(encoding="utf-8", errors="ignore"), flags=re.S)
        fams = set()
        for m in re.finditer(r"(?i)font-family\s*:\s*([^;}\n]+)", ft):
            for fam in m.group(1).split(","):
                fam = fam.strip().strip("'\"").lower()
                if fam and fam not in GENERIC:
                    fams.add(fam)
        if len(fams) > worst[0]:
            worst = (len(fams), f.name, sorted(fams))
    if worst[0] > 2:
        fails.append(f"CR08  单页字体家族 {worst[0]} 个（{worst[1]}，上限 2）："
                     f"{'、'.join(worst[2][:4])}")

    # CR09 标题过长（约 ≥40 字符，手机端必然超过两行）
    for m in re.finditer(r"<h1[^>]*>(.*?)</h1>", text, re.S):
        t = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if len(t) >= 36:
            warns.append(f"CR09  主标题 {len(t)} 字（建议 ≤32，最多 42 需降字号）：「{t[:20]}…」")
            break

    # CR15 有动效却没有减少动效兜底
    has_motion = bool(re.search(r"(?i)@keyframes|animation\s*:|transition\s*:", text))
    has_reduce = "prefers-reduced-motion" in low
    if has_motion and not has_reduce:
        fails.append("CR15  有动画/过渡但没有 `prefers-reduced-motion` 兜底"
                     "——99 个获奖站里只有 35 个做了，这是硬伤")

    # CR14 同一文件混用线性与实心图标
    line_icons = len(re.findall(r"\bri-[a-z0-9-]+-line\b", low))
    fill_icons = len(re.findall(r"\bri-[a-z0-9-]+-fill\b", low))
    if line_icons and fill_icons:
        warns.append(f"CR14  同一文件混用线性（{line_icons}）与实心（{fill_icons}）图标"
                     "——同层只用一种；fill 仅用于选中/激活并需说明")

    # CR10 全大写 + 字距标签
    # 全大写的字距下限由 CR18 管；这里只抓「过度字距」（>0.12em）把词拆散的情况
    if re.search(r"(?i)text-transform\s*:\s*uppercase", text):
        over = [float(x) for x in re.findall(r"letter-spacing\s*:\s*([\d.]+)em", text) if float(x) > 0.12]
        if over:
            warns.append(f"CR10  全大写字距 {over[0]}em 过大（上限 0.1em）——词会被拆散")

    for c in _cjk_checks(text) + _caps_check(text) + _indigo_check(low) + _a11y_checks(text, low):
        fails.append(c)

    for a in _app_checks(text, low, mode):
        fails.append(a)

    for t in _template_tells(text):
        warns.append(t + "——把产品名换成同行另一家，若照样成立，它就是默认而不是选择")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项命中「AI 味」信号。改完再看截图。")
        return 1
    print(f"[PASS] 未命中禁物清单（模式：{mode}）。")
    if warns:
        print(f"       {len(warns)} 条建议。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
