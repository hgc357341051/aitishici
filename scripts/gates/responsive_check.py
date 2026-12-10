#!/usr/bin/env python3
"""响应式检查 —— 把"浏览器自适应"变成可判定。

1 视口声明：每页必须有 width=device-width
2 断点覆盖：CSS 至少 3 个 min-width 断点
3 字号下限：不允许 <13px 的字面量（小字必须走 token）
4 触控目标：按钮/图标按钮/导航项/summary 高度 ≥44
5 媒体约束：img/svg/table 有 max-width:100%
6 主容器宽度：≥900px（否则宽屏是一条窄带）
7 宽屏断点：必须有 min-width ≥1200
6 无页面级横滚：body 有 overflow-x 兜底，且无 >360px 的固定宽度
7 表格容器：所有 table.table 都被 .table-wrap 包住

退出码: 0 通过 / 1 有违规
"""
import re, sys
from pathlib import Path

def collect_css(root: Path) -> str:
    """把项目里所有 CSS 收成一份：外部 .css + 单文件 HTML 的 <style>。
    单文件 HTML 是我们最常见的交付形态，不能只认 assets/site.css。"""
    skip = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}
    parts = []
    for p in list(root.rglob("*.css")) + list(root.rglob("*.wxss")):
        if p.is_file() and not (skip & set(p.parts)):
            parts.append(p.read_text("utf-8", errors="ignore"))
    for p in list(root.rglob("*.html")) + list(root.rglob("*.wxml")):
        if p.is_file() and not (skip & set(p.parts)):
            text = p.read_text("utf-8", errors="ignore")
            parts += re.findall(r"<style[^>]*>(.*?)</style>", text, re.S | re.I)
    return "\n".join(parts)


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

# 没有 .html 时以前会回退到 ["index.html"]，读文件直接抛 FileNotFoundError。
_PAGE_FILES = [p for p in sorted(ROOT.glob("*.html")) if p.is_file()]
if not _PAGE_FILES:
    print("[SKIP] 根目录没有 .html 页面——本条只读 .html；"
          "Next/Vue/Svelte/React 项目请在构建产物或单文件页上跑")
    raise SystemExit(3)
PAGES = [p.name for p in _PAGE_FILES]
css = collect_css(ROOT)
if not css.strip():
    print("[N/A] 没有找到任何 CSS（外部文件或内联 <style>）")
    raise SystemExit(3)
fails = []

# 1 视口
for n in PAGES:
    t = (ROOT / n).read_text("utf-8")
    if not re.search(r'name="viewport"[^>]*width=device-width', t):
        fails.append(f"{n}: 缺 viewport width=device-width")

# 2 断点
bps = sorted(set(re.findall(r"@media[^{]*\((?:min|max)-width:\s*(\d+)px\)", css)))
if len(bps) < 3:
    fails.append(f"断点只有 {len(bps)} 个（{bps}），至少要 3 个")

# 6 主容器宽度：窄条居中是最常见的"看起来没做完"
_ctr = re.findall(r"\.(?:wrap|container|page|shell|layout)[\w-]*[^{}]*\{[^}]*max-width:\s*(\d+)px", css)
if _ctr:
    _w = max(int(x) for x in _ctr)
    if _w < 900:
        fails.append(
            f"主容器只有 {_w}px —— 在 1280/1440 屏上会变成中间一条窄带、两侧大片空白")
# 7 宽屏断点：只在 640/1024 断点里调，1440 以上等于没适配
if not re.search(r"min-width:\s*(?:1[2-9]\d\d|[2-9]\d{3})px", css):
    fails.append("缺 min-width ≥1200 的断点 —— 宽屏（1440/1600）没有适配规则")

# 3 字号下限
for m in re.finditer(r"font-size:\s*(\d+(?:\.\d+)?)px", css):
    if float(m.group(1)) < 13:
        fails.append(f"font-size: {m.group(1)}px 小于 13px 下限")

# 4 触控目标
for sel, need in [(".btn", 44), (".icon-btn", 44), (".tab", 44), ("summary", 44)]:
    block = re.search(r"(?<![.\w-])" + re.escape(sel) + r"\s*\{(.*?)\}", css, re.S)
    if not block:
        continue
    body = block.group(1)
    hit = re.search(r"min-height:\s*(\d+)px", body) or re.search(r"height:\s*(\d+)px", body)
    if not hit or int(hit.group(1)) < need:
        fails.append(f"{sel} 触控高度不足 {need}px")
nav = re.search(r"\.nav a\s*\{(.*?)\}", css, re.S)
if nav and "min-height: 44px" not in nav.group(1):
    fails.append(".nav a 触控高度不足 44px")

# 5 媒体约束
if not re.search(r"img,\s*svg,\s*table\s*\{\s*max-width:\s*100%", css):
    fails.append("img/svg/table 缺 max-width:100%")

# 6 横滚兜底 + 固定宽度
if not re.search(r"overflow-x\s*:\s*hidden", css):
    fails.append("body 缺 overflow-x 兜底")
for m in re.finditer(r"(?<!max-)(?<!min-)width:\s*(\d{3,})px", css):
    if int(m.group(1)) > 360:
        fails.append(f"固定宽度 {m.group(1)}px 超 360，会撑破小屏")

# 7 表格容器
for n in PAGES:
    t = (ROOT / n).read_text("utf-8")
    tables = len(re.findall(r'<table class="table"', t))
    wraps = len(re.findall(r'<div class="table-wrap">', t))
    if tables > wraps:
        fails.append(f"{n}: {tables} 个表格只有 {wraps} 个包了 .table-wrap")

print("响应式检查\n")
if fails:
    for f in fails:
        print("  FAIL  " + f)
    print(f"\n[FAIL] {len(fails)} 处")
    return_code = 1
else:
    print(f"  PASS  断点 {bps}（{len(bps)} 个）")
    print("  PASS  视口声明 / 字号下限 / 触控 44px / 媒体约束 / 横滚兜底 / 表格容器")
    print("\n[OK] 六类检查全部通过")
    return_code = 0
sys.exit(return_code)
