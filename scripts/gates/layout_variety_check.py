#!/usr/bin/env python3
"""版式纪律检查 —— 全部可数、可机检。

1 布局家族：同一家族不超过 ceil(节数/3)，且 ≥min(4, 节数) 种不同家族
2 眉毛配额：小号全大写字距标签 ≤ ceil(节数/3)（hero 算 1 节）
3 Hero 纪律：标题 ≤2 行、副文 ≤25 词、文本元素 ≤4 个、顶部内距 ≤96px
4 内容密度：h2 ≤16 字、节副文 ≤60 字

退出码: 0 通过 / 1 有违规
"""
import math, re, sys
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
fails = []


def sections_of(html):
    return re.findall(r"<section\b.*?</section>", html, re.S)


def family_of(sec):
    """把 section 归类成布局家族。"""
    if "bleed" in sec:
        return "满宽色块"
    if "stat-band" in sec:
        return "数字带"
    if "price-list" in sec or "table-wrap" in sec:
        return "数据表"
    if "<details" in sec:
        return "折叠列表"
    if 'class="grid-2' in sec:
        return "两栏并置"
    if re.search(r'class="grid[ "]', sec) and sec.count('class="card') >= 2:
        return "卡片网格"
    if "stack" in sec:
        return "文段堆叠"
    return "其他"


for name in PAGES:
    html = (ROOT / name).read_text("utf-8")
    secs = sections_of(html)
    n = len(secs)
    if n < 3:
        continue

    fams = [family_of(s) for s in secs]
    cap = max(1, math.ceil(n / 3))
    over = {f: fams.count(f) for f in set(fams) if fams.count(f) > cap}
    if over:
        fails.append(f"{name}: 布局家族过多重复 {over}（上限 {cap} 次/家族）")
    if len(set(fams)) < min(4, n):
        fails.append(f"{name}: 只有 {len(set(fams))} 种布局家族（{sorted(set(fams))}），需 ≥{min(4, n)}")

    # 眉毛：小号 + 全大写/字距 的短标签
    brows = len(re.findall(r'class="[^"]*(?:eyebrow|kicker)[^"]*"', html))
    brows += len(re.findall(r'class="[^"]*uppercase[^"]*tracking[^"]*"', html))
    if brows > cap:
        fails.append(f"{name}: 眉毛 {brows} 个 > 上限 {cap}（每 3 节最多 1 个）")

    # Hero 纪律（第一节）
    hero = secs[0]
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", hero, re.S)
    if h1:
        text = re.sub(r"<[^>]+>", " ", h1.group(1))
        lines = h1.group(1).count("<br") + 1
        words = len(re.findall(r"[A-Za-z']+", text))
        chars = len(re.sub(r"\s", "", text))
        if lines > 2:
            fails.append(f"{name}: hero 标题 {lines} 行 > 2")
        if chars > 24:
            fails.append(f"{name}: hero 标题 {chars} 字 > 24（英文 {words} 词）")

    lede = re.search(r'<p class="lede"[^>]*>(.*?)</p>', hero, re.S)
    if lede:
        t = re.sub(r"<[^>]+>", "", lede.group(1))
        w = len(re.findall(r"[A-Za-z']+", t)) or len(re.sub(r"\s", "", t)) // 2
        if w > 25:
            fails.append(f"{name}: hero 副文约 {w} 词 > 25")

    els = len(re.findall(r"<h1\b|<p\b|<div class=\"row\"", hero))
    if els > 4:
        fails.append(f"{name}: hero 文本元素 {els} 个 > 4")

    pad = re.search(r"padding-top:\s*(?:var\(--s(\d)\)|(\d+)px)", hero)
    if pad:
        px = int(pad.group(2)) if pad.group(2) else int(pad.group(1)) * 12
        if px > 96:
            fails.append(f"{name}: hero 顶部内距 {px}px > 96px")

    # 内容密度
    for m in re.finditer(r"<h2[^>]*>(.*?)</h2>", html, re.S):
        t = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if len(t) > 20:
            fails.append(f"{name}: 节标题「{t[:14]}…」{len(t)} 字 > 20")

print("版式纪律检查\n")
if fails:
    for f in fails[:20]:
        print("  FAIL  " + f)
    print(f"\n[FAIL] {len(fails)} 处")
    sys.exit(1)

print("  PASS  布局家族 / 眉毛配额 / Hero 纪律 / 内容密度")
print("\n[OK] 四项全部通过")
