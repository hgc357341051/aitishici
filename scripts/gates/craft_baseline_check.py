#!/usr/bin/env python3
"""工艺底线检查 —— 自建的十条底线条目。

前六项是「浏览器表面」：不是你画的，但会跟着一起出货，也是模型最稳定会跳过的。
后四项是「拒绝清单」：这些不是风格问题，是拼装痕迹。

退出码: 0 通过 / 1 有违规
"""
import re, sys
import sys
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
    argv = sys.argv[1:]
    if "--root" in argv:
        i = argv.index("--root")
        if i + 1 < len(argv):
            return find_root(argv[i + 1])
    return find_root()


ROOT = _cli_root()
def _all_css(root: Path) -> str:
    """外部 .css + 单文件 HTML 的内联 <style>；单文件 HTML 是常见交付形态。"""
    skip = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}
    parts = [p.read_text("utf-8", errors="ignore") for p in list(root.rglob("*.css")) + list(root.rglob("*.wxss"))
             if p.is_file() and not (skip & set(p.parts))]
    for p in list(root.rglob("*.html")) + list(root.rglob("*.wxml")):
        if p.is_file() and not (skip & set(p.parts)):
            parts += re.findall(r"<style[^>]*>(.*?)</style>",
                                p.read_text("utf-8", errors="ignore"), re.S | re.I)
    return "\n".join(parts)


CSS = _all_css(ROOT)
HTML = "".join(p.read_text("utf-8") for p in sorted(ROOT.glob("*.html")))
fails = []

# ── 浏览器表面（六项）──────────────────────────────
browsers = [
    ("文本选中色", r"::selection\s*\{"),
    ("自定义滚动条", r"::-webkit-scrollbar|scrollbar-width"),
    ("占位文字样式", r"::placeholder\s*\{"),
    ("焦点环", r":focus-visible\s*\{[^}]*outline"),
    ("光标/表单控件色", r"caret-color|accent-color"),
    ("等宽数字", r"tabular-nums|font-variant-numeric"),
]
for label, pat in browsers:
    if not re.search(pat, CSS, re.S):
        fails.append(f"缺「{label}」——浏览器表面没接管，页面像拼装的")

# ── 拒绝清单（四项）──────────────────────────────
if re.search(r"background-clip:\s*text|bg-clip-text", CSS):
    fails.append("渐变文字：强调应来自字重或字号")
if re.search(r"border-(left|right)\s*:\s*[2-9]px", CSS):
    fails.append("大于 1px 的彩色侧边框：卡片/提示条上的装饰条")
if re.search(r"box-shadow:\s*\d+px\s+\d+px\s+0", CSS):
    fails.append("硬偏移阴影：zero-blur 块状阴影是服装，不是深度系统")

# 幽灵卡：同一条规则里既有 1px 描边又有阴影
for block in re.findall(r"([^{}]+)\{([^}]*)\}", CSS):
    sel, body = block
    if "." not in sel:
        continue
    if re.search(r"border\s*:\s*1px", body) and "box-shadow" in body:
        fails.append(f"幽灵卡：`{sel.strip()[:40]}` 同时有描边与阴影——高度只声明一次")

# 圆角：卡片半径应在 12–16，胶囊只给小控件
for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", CSS):
    if not re.search(r"\.card|\[class\*=\"card\"\]", sel):
        continue
    m = re.search(r"border-radius:\s*var\(--r-(\w+)\)", body)
    if m and m.group(1) not in ("sm", "md"):
        fails.append(f"卡片圆角用了 --r-{m.group(1)}：卡片建议 12–16px，胶囊只给小控件")

# 字距下限
for m in re.finditer(r"letter-spacing:\s*(-?[\d.]+)em", CSS):
    if float(m.group(1)) < -0.04:
        fails.append(f"字距 {m.group(1)}em 低于下限 -0.04em")

# 真实图像：营销/内容页应有位图；后台类不必（只警告，不阻断）
raster = len(re.findall(r'<img[^>]+src="[^"]+\.(?:jpg|jpeg|png|webp|avif)', HTML, re.I))
sections = len(re.findall(r"<section\b", HTML))
warn = None
if raster == 0 and sections >= 4:
    warn = "无真实位图：只有矢量图标/线稿。营销页与内容页应有照片或插画；若这是后台类界面可忽略。"

print("工艺底线检查（浏览器表面 6 项 + 拒绝清单 4 项）\n")
if fails:
    for f in fails[:16]:
        print("  FAIL  " + f)
    print(f"\n[FAIL] {len(fails)} 处")
    sys.exit(1)
print("  PASS  六项浏览器表面已接管；四条拒绝清单未命中")
if warn:
    print("  WARN  " + warn)
print("\n[OK] 工艺底线通过")
