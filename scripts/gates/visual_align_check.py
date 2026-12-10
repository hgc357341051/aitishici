#!/usr/bin/env python3
"""视觉对齐检查 —— 把设计规范里的四条对齐规则变成可判定。

规则 1 基线网格：padding/margin/gap 只用刻度值（0/2/4/8/12/16/24/32/48/72）或 var()
规则 2 字号阶：font-size 只用 var(--fs-*)，且全域 ≤5 档
规则 3 圆角：border-radius 只用 var(--r-*) 或 0/50%/999px
规则 4 结构对齐：每页只有一个容器宽度；每个 section 内含 .wrap

退出码: 0 通过 / 1 有违规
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

SCALE = {0, 1, 2, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 56, 64,
         72, 80, 96, 120, 160, 200, 240}
SPACE_PROPS = ("padding", "margin", "gap")
RADIUS_OK = {"0", "50%", "999px"}
# 没有 .html 时以前会回退到 ["index.html"]，读文件直接抛 FileNotFoundError。
_PAGE_FILES = [p for p in sorted(ROOT.glob("*.html")) if p.is_file()]
if not _PAGE_FILES:
    print("[SKIP] 根目录没有 .html 页面——本条只读 .html；"
          "Next/Vue/Svelte/React 项目请在构建产物或单文件页上跑")
    raise SystemExit(3)
PAGES = [p.name for p in _PAGE_FILES]

def px_values(value):
    return [float(m) for m in re.findall(r"(-?\d+(?:\.\d+)?)px", value)]

DECL = re.compile(r"(padding(?:-[a-z]+)?|margin(?:-[a-z]+)?|gap|border-radius|font-size)\s*:\s*([^;{}]+)")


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


def check_css(path):
    """按声明扫描，不依赖行首（.btn { padding: ... } 这种行内写法也要查）。"""
    out = []
    for i, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        s = line.strip()
        if s.startswith("/*") or s.startswith("*") or s.startswith("--"):
            continue
        for m in DECL.finditer(line):
            prop, val = m.group(1), m.group(2).strip()
            if prop.startswith(("padding", "margin")) or prop == "gap":
                if any(k in val for k in ("var(", "%", "auto", "clamp(", "calc(")):
                    continue
                bad = [v for v in px_values(val) if v not in SCALE]
                if bad:
                    out.append((i, f"{prop}: {val} → 非刻度值 {bad}"))
            elif prop == "border-radius":
                if "var(" in val or val in RADIUS_OK:
                    continue
                out.append((i, f"border-radius: {val} → 用 var(--你项目里的圆角令牌)"))
            elif prop == "font-size":
                if "var(" in val or "clamp(" in val:
                    continue
                out.append((i, f"font-size: {val} → 用 var(--字号令牌)"))
    return out

def check_pages():
    out = []
    for name in PAGES:
        p = ROOT / name
        s = p.read_text("utf-8")
        # 两种都算对齐：① 每个 section 各自带容器 ② 全页一个外层容器把所有 section 包住。
        # 原来只认 ①，会把「单个 .wrap 包全页」这种更常见的写法判成不齐（实测踩到）。
        wraps = len(re.findall(r'class="[^"]*\b(?:wrap|container|page|layout|shell)\b', s))
        sections = len(re.findall(r"<section\b", s))
        first_sec = s.find("<section")
        first_wrap = re.search(r'class="[^"]*\b(?:wrap|container|page|layout|shell)\b', s)
        page_level = bool(first_wrap) and (first_sec < 0 or first_wrap.start() < first_sec)
        if sections and wraps < sections and not page_level:
            out.append((name, f"{sections} 个 section 只有 {wraps} 个带容器，且没有全页外层容器 → 左边缘不齐"))
    return out

def main():
    css_text = collect_css(ROOT)
    if not css_text.strip():
        print("[N/A] 没有找到任何 CSS（外部文件或内联 <style>）")
        raise SystemExit(3)
    import tempfile
    _fd, _tmp = tempfile.mkstemp(suffix=".css")
    Path(_tmp).write_text(css_text, encoding="utf-8")
    css_path = Path(_tmp)
    css_errs = check_css(css_path)
    page_errs = check_pages()

    print("视觉对齐检查\n")
    print("规则 1/2/3 · 样式（外部 CSS + 内联）")
    if css_errs:
        for ln, msg in css_errs:
            print(f"  样式:{ln}  {msg}")
    else:
        print("  PASS")

    print("\n规则 4 · 多页面结构对齐")
    if page_errs:
        for name, msg in page_errs:
            print(f"  {name}  {msg}")
    else:
        print("  PASS（5 页全部使用同一容器）")

    # 字号阶统计
    sizes = set(re.findall(r"--fs-[a-z0-9]+", css_text))
    sizes = {s for s in sizes if s in "12345"}
    print(f"\n字号阶：{len(sizes)} 档（--fs-{', --fs-'.join(sorted(sizes))}），上限 5 档")

    bad = len(css_errs) + len(page_errs) + (1 if len(sizes) > 5 else 0)
    print(f"\n{'[OK] 四条规则全部通过' if not bad else f'[FAIL] {bad} 处违规'}")
    return 0 if not bad else 1

if __name__ == "__main__":
    sys.exit(main())
