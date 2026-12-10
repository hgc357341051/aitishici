#!/usr/bin/env python3
"""设计存在感检查 —— 反「单薄」，补门禁只查「不该有什么」的盲区。

背景：所有反 AI 味的规则都在做减法（不要渐变/不要阴影/不要 emoji），
减完之后页面往往变成「干净但空」。这份检查只问：**该有的东西有没有**。

七项：
1 展示级字号：最大字号 / 正文字号 ≥ 3.5
2 满宽色块：≥1 个 bleed 区块（有色彩面积的构图，不是全页白纸）
3 插画/大图：≥1 个宽度 ≥120 的 SVG 或 img
4 构图多样性：卡片网格节数 / 总节数 ≤ 0.6
5 非卡片内容块：≥2 个（表格/价格表/键值表/引用/图注）
6 节奏变化：section 至少两种纵向内边距
7 非图标图形元素：≥1 个 figure 或带 aria-label 的示意图

退出码: 0 通过（≥5 项）/ 1 不足
"""
import re, sys
from pathlib import Path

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

def _cli_root():
    """支持 --root：文档里承诺的用法必须真的生效（原来这些脚本只认 cwd）。"""
    import sys as _sys
    _a = _sys.argv[1:]
    if "--root" in _a:
        _i = _a.index("--root")
        if _i + 1 < len(_a):
            return find_root(_a[_i + 1])
    return find_root()


ROOT = _cli_root()

# 没有 .html 时以前会回退到 ["index.html"]，然后读文件直接抛 FileNotFoundError，
# 被 verify 记成 FAIL 而不是 SKIP。现在显式判不适用（退出码 3）。
_PAGE_FILES = [p for p in sorted(ROOT.glob("*.html")) if p.is_file()]
if not _PAGE_FILES:
    print("[SKIP] 根目录没有 .html 页面——本条只读 .html；"
          "Next/Vue/Svelte/React 项目请在构建产物或单文件页上跑")
    raise SystemExit(3)
PAGES = [p.name for p in _PAGE_FILES]

# 应用界面 ≠ 营销页：工具型界面的「存在感」来自信息密度与可用性，
# 不是展示字号、满宽色块和插画。用营销页的尺子量任务板只会逼人塞无关大图（实测踩到）。
def _page_kind(low: str) -> str:
    """判「营销页 / 应用界面 / 普通页」——**顺序不能反：营销特征优先**。

    踩过的坑：先用「有 form + 有 list」判应用界面，结果**所有带联系表单的官网**
    都被当成后台，最该管它的那条检查直接 SKIP —— 再平的官网也能过。
    这条函数就是那个错误的修正：官网即使有表单，也先认它是营销页。
    """
    marketing = (bool(re.search(r"<h1\b", low))
                 and bool(re.search(r'class="[^"]*\b(btn|button|cta)\b|<button\b', low))
                 and len(re.findall(r"<section\b", low)) >= 3)
    if marketing:
        return "marketing"
    app_signals = sum([
        bool(re.search(r"<table\b", low)),
        len(re.findall(r"<input\b", low)) >= 4,
        bool(re.search(r'class="[^"]*\b(dashboard|sidebar|toolbar|data-grid|kanban)\b', low)),
    ])
    return "app" if app_signals >= 2 else "page"


_PAGE_TEXTS = [p.read_text("utf-8", errors="ignore").lower() for p in _PAGE_FILES]
# 注意：不能把所有页面拼成一个大字符串再判——两个各 2 节的页面拼起来就变成 4 节，
# 会被误判成营销页（实测：应用样例因此被按 8 项量）。
_KINDS = {_page_kind(x) for x in _PAGE_TEXTS}
_PAGE_KIND = ("marketing" if "marketing" in _KINDS
              else ("app" if _KINDS == {"app"} else "page"))
_ALL = "\n".join(_PAGE_TEXTS)
# 先认营销页：带 h1 + CTA + 多个 section 的，即使有联系表单也按营销页量
if _PAGE_KIND == "app":
    print("[SKIP] 这是应用界面（表格/密集输入/后台骨架），不适用营销页的「设计存在感」标准")
    raise SystemExit(3)
def _all_css(root):
    """外部 .css + 单文件 HTML 的内联 <style>。"""
    skip = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}
    parts = [p.read_text("utf-8", errors="ignore") for p in list(root.rglob("*.css")) + list(root.rglob("*.wxss"))
             if p.is_file() and not (skip & set(p.parts))]
    for p in list(root.rglob("*.html")) + list(root.rglob("*.wxml")):
        if p.is_file() and not (skip & set(p.parts)):
            parts += re.findall(r"<style[^>]*>(.*?)</style>",
                                p.read_text("utf-8", errors="ignore"), re.S | re.I)
    return "\n".join(parts)


CSS = _all_css(ROOT)
HTML = "".join((ROOT / n).read_text("utf-8") for n in PAGES)

def fs_px(v):
    """clamp(30px, 4.6vw, 50px) 取最大的那个 px。"""
    vals = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)px", v)]
    return max(vals) if vals else 0

_tok_pairs = re.findall(r"--fs-([a-z0-9]+):\s*([^;}]+)", CSS)
# 同一 token 会在 @media(max-width) 里被改成小屏值，dict 会被后者覆盖 →
# 展示级字号被手机档拉低（实测：72px 被算成 40px）。取最大值，即桌面档。
tokens = {}
for _k, _v in _tok_pairs:
    _px = fs_px(_v)
    if _k not in tokens or _px > fs_px(tokens[_k]):
        tokens[_k] = _v
base = fs_px(tokens.get("body") or tokens.get("2") or "16px") or 16
# 展示级字号：token 与页面里所有 font-size 声明一起算（含 clamp）
_decl_fs = [fs_px(v) for v in re.findall(r"font-size:\s*([^;}]+)", CSS)]
maxfs = max(_decl_fs + [fs_px(v) for v in tokens.values()] + [0])
ratio = maxfs / base if base else 0

sections = len(re.findall(r"<section", HTML))
card_sections = len(re.findall(r'<section[^>]*>(?:(?!</section>).)*?class="grid', HTML, re.S))
bleed = len(re.findall(r'class="[^"]*(?:bleed|full)', HTML)) + len(re.findall(r"100vw", CSS))
big = len(re.findall(r"<img\b", HTML))   # 有真实位图即算「大图/插画」
blocks = len(re.findall(r'class="(?:table-wrap|price-list|kv|summary)"', HTML)) + len(re.findall(r"<figure", HTML))
paddings = set(re.findall(r"(?:^|\})\s*(?:section|\.section[a-z-]*)\s*\{[^}]*padding:\s*([^;}]+)", CSS, re.S))
figures = len(re.findall(r"<figure", HTML))

def _lum_of(hexv: str) -> float:
    h = hexv.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except Exception:
        return -1.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _bands(css_text: str) -> list:
    """把「大面积底色」的明度归并成若干级。

    为什么要有这一项：一个页面如果通篇只有一个底色（例如整站纯黑），
    剩下能变化的就只有文字——那不是设计，那是「一块色上写字」。

    两道过滤是踩出来的：
      1. 必须解开 `background:var(--x)`，否则用令牌写背景的页面会被算成"只有一级"；
      2. **按钮/标签这类小控件不算"面"**——否则纯黑底 + 一个蓝色按钮就能凑出两级。
    """
    # 同一个 token 在 dark 媒体查询里会被重定义，dict 会取到暗色值 → 明度全被压低。
    # 取「最亮的那一份」，即默认（浅色）档，再来判断层级。
    tok = {}
    for _m in re.finditer(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,8})", css_text):
        _k, _v = _m.group(1), _m.group(2)
        if _k not in tok or _lum_of(_v) > _lum_of(tok[_k]):
            tok[_k] = _v
    # 小控件与伪元素都不算「面」：
    #   · 按钮/标签：否则纯黑底 + 一个蓝按钮就能凑出两级
    #   · ::selection / ::placeholder / 滚动条：它们画的不是页面底色
    SKIP = re.compile(r"btn|button|cta|tag|chip|badge|icon|link|dot|pill|swatch|"
                      r"::|selection|placeholder|scrollbar|mark", re.I)
    vals = []
    for m in re.finditer(r"([^{}]{1,200})\{([^{}]*)\}", css_text):
        sel, body = m.group(1), m.group(2)
        if SKIP.search(sel):
            continue
        bg = re.search(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8}|var\(\s*(--[\w-]+)\s*\))",
                       body)
        if not bg:
            continue
        hexv = bg.group(1) if bg.group(1).startswith("#") else tok.get(bg.group(2))
        if not hexv:
            continue
        v = _lum_of(hexv)
        if v >= 0:
            vals.append(v)
    vals.sort()
    bands = []
    for v in vals:
        if not bands or v - bands[-1] > 0.10:
            bands.append(v)
    return bands


_band_n = len(_bands(CSS))

checks = [
    ("展示级字号", ratio >= 3.5, f"最大 {maxfs:.0f}px / 正文 {base:.0f}px = {ratio:.1f}（需 ≥3.5）"),
    ("满宽色块", bleed >= 1, f"{bleed} 个（需 ≥1）"),
    ("插画/大图", big >= 1, f"{big} 个（需 ≥1）"),
    ("构图多样性", sections > 0 and card_sections / sections <= 0.6,
     f"{card_sections}/{sections} 节是卡片网格 = {card_sections/sections*100:.0f}%（需 ≤60%）"),
    ("非卡片内容块", blocks >= 2, f"{blocks} 个（需 ≥2）"),
    ("纵向节奏", len(paddings) >= 2, f"{len(paddings)} 种 section 内边距（需 ≥2）"),
    ("示意图/图注", figures >= 1, f"{figures} 个 figure（需 ≥1）"),
    ("明度层级", _band_n >= 2,
     f"{_band_n} 级背景明度（需 ≥2）—— 整页一个底色、只有文字，就是「一块色上写字」"),
]

# 按页面类型决定量哪几项：
#   营销页 → 8 项全量（满宽色块、插画、示意图这些本来就是营销页该有的）
#   普通页 → 只量 3 项通用底线（字号尺度 / 非卡片块 / 明度层级）
#   应用界面 → 上一段已 SKIP（工具界面不该有通栏色带和大插图）
MKT_ONLY = {"满宽色块", "插画/大图", "示意图/图注", "纵向节奏",
            "构图多样性", "非卡片内容块"}
kind = _PAGE_KIND
scoped = checks if kind == "marketing" else [c for c in checks if c[0] not in MKT_ONLY]

print(f"设计存在感检查（页面类型：{kind}，量 {len(scoped)} 项）\n")
passed = 0
for name, ok, detail in scoped:
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<10} {detail}")
    passed += ok

miss = [c[0] for c in scoped if not c[1]]
tail = ("  [OK]" if not miss else "  [FAIL] 页面偏单薄：加构图，不是加装饰")
print(f"\n{passed}/{len(scoped)} 通过" + tail)
if kind != "marketing":
    print("  （普通页只量通用底线；要按营销页全量判，就得是带首屏主张的官网/落地页）")
sys.exit(0 if not miss else 1)
