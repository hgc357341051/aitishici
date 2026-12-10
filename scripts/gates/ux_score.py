#!/usr/bin/env python3
"""UX 评分表 —— 采用 Nielsen 10 项 0–4 量表。

**只提取证据并给出建议区间，不替你打分。**
设计好坏不能由写代码的一方自评（我们的铁律），脚本只负责把证据摆出来。

用法: python3 ux_score.py [--md]
退出码: 0 总是（这是评估工具，不是门禁）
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

HTML = "".join(p.read_text("utf-8") for p in sorted(ROOT.glob("*.html")))
CSS = "".join(p.read_text("utf-8") for p in (ROOT / "assets").glob("*.css"))

H = [
    ("1 系统状态可见", [
        ("加载态", r"skeleton|加载中|aria-busy|spinner"),
        ("操作确认", r"已保存|已提交|成功|toast|role=\"status\""),
        ("多步进度", r"step-dot|steps|第 [123] 步|aria-valuenow"),
        ("当前位置", r"aria-current|breadcrumb|aria-selected=\"true\""),
        ("即时校验", r"\.err|role=\"alert\"|aria-invalid"),
    ]),
    ("2 贴合真实世界", [
        ("无术语泄漏", r"^(?!.*(?:JWT|幂等|多租户|RBAC|SSO|CRUD)).*$"),
        ("业务语言标签", r"<label[^>]*>[^<]{2,}</label>"),
        ("自然顺序", r"<h1[\s\S]*?<h2"),
    ]),
    ("3 用户控制与自由", [
        ("取消/返回", r"取消|返回|上一步|data-back"),
        ("清除筛选", r"全部|重置|清除"),
        ("可关闭浮层", r"关闭|Escape|aria-label=\"关闭"),
    ]),
    ("4 一致性与标准", [
        ("设计 token", r"--[a-z]+:"),
        ("组件复用", r"class=\"card"),
        ("导航一致", r"data-nav"),
    ]),
    ("5 错误预防", [
        ("输入约束", r"type=\"(?:number|date|tel|email)\"|min=|max=|inputmode="),
        ("必填标记", r"required|aria-required"),
        ("破坏性确认", r"确认|不可撤销|将删除"),
    ]),
    ("6 识别而非回忆", [
        ("可见标签", r"<label[^>]*for="),
        ("占位不替代标签", r"<label[^>]*for=[\s\S]{0,120}<input[^>]*placeholder"),
        ("选项可见", r"<select|<datalist|role=\"listbox\""),
    ]),
    ("7 灵活高效", [
        ("筛选/排序", r"data-filter|筛选|排序"),
        ("默认值", r"value=\"[^\"]+\""),
        ("快捷路径", r"快捷|常用|一键"),
    ]),
    ("8 美学与极简", [
        ("无渐变文字", r"background-clip", True),
        ("层级清晰", r"--fs-[1-6]"),
        ("留白节奏", r"section-tight|--s[4-7]"),
    ]),
    ("9 帮用户识别错误", [
        ("具体错误文案", r"请(?:填|选择|输入)|需要 \d+ 位|不能在"),
        ("恢复路径", r"重试|换个|联系|拨打"),
    ]),
    ("10 帮助与文档", [
        ("FAQ", r"<details|<summary|常见问题"),
        ("联系方式", r"tel:|mailto:|联系"),
    ]),
]


def band(hits, total):
    ratio = hits / total if total else 0
    if ratio >= 1: return "3–4"
    if ratio >= 0.6: return "2–3"
    if ratio > 0: return "1–2"
    return "0–1"


rows = []
total_hit = total_all = 0
for name, items in H:
    hit, detail = 0, []
    for item in items:
        label, pat = item[0], item[1]
        invert = len(item) > 2 and item[2]
        found = bool(re.search(pat, HTML + CSS, re.S))
        ok = (not found) if invert else found
        hit += ok
        detail.append(f"{label}{'✓' if ok else '✗'}")
    total_hit += hit
    total_all += len(items)
    rows.append((name, hit, len(items), band(hit, len(items)), "  ".join(detail)))

print("UX 评分表 · Nielsen 10 项（0–4）\n")
print(f"{'启发式':<16}{'证据':<8}{'建议区间':<10}明细")
print("-" * 78)
for name, hit, total, b, detail in rows:
    print(f"{name:<16}{hit}/{total:<6}{b:<10}{detail}")
print("-" * 78)
if total_hit == 0:
    # 一条证据都没有，就别输出"0 分"——那会被误读成"体验合格"
    print("[SKIP] 没有可评分的证据（本项要先有走查记录/评审结论）")
    raise SystemExit(3)

ratio = total_hit / total_all
mid = round(ratio * 40)
print(f"证据覆盖 {total_hit}/{total_all}（{ratio*100:.0f}%）；按覆盖推算总分约 {mid}，区间 {max(0,mid-4)}–{min(40,mid+4)}，需人复核")
if ratio < 0.4:
    # 证据覆盖太低时，"分数"没有意义，必须说清楚，否则会被当成"体验合格"
    print(f"[WARN] 证据覆盖只有 {ratio*100:.0f}%（低于 40%），这个分数不可用——"
          f"先按明细逐条补证据，再评分")
print("\n注意：这是证据清单，不是分数。最终评分必须由不写代码的人给定。")
