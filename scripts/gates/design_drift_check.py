#!/usr/bin/env python3
"""设计系统漂移门禁 —— DR01–DR08（纯标准库）。

为什么需要它：
    设计系统最典型的死法不是"写得不好"，而是**写完之后代码里又长出了第二套**。
    今天有人顺手写 `#1D4ED8`，明天有人写 `16.5px`，后天圆角出现 6/10/14 三个值。
    没有任何一个检查器会因此报错——页面看起来还是对的，只是设计系统已经不存在了。

    所以这条门禁的问题只有一个：**代码里出现的值，是不是都来自声明过的那套？**

阈值与令牌来源（按优先级）：
    1. `design-tokens.json` / `tokens.json`
    2. `DESIGN.md`（token 表 + 代码块里的 hex / px）
    3. 代码里的 CSS 自定义属性 `--name: value`（视为已声明）

检查项:
    DR01 声明源存在（都没有 → 退出码 3，不适用）
    DR02 硬编码颜色不在设计系统里
    DR03 字号不在刻度上
    DR04 圆角不在刻度上
    DR05 字体家族不在声明里
    DR06 声明了字重但没加载（或加载了没声明）
    DR07 `var(--x)` 引用了不存在的令牌（P0：会静默失效成初始值）
    DR08 定义了却从未被引用的令牌（提示，不算错）

用法:
    python3 design_drift_check.py
    python3 design_drift_check.py --root ../my-app
    python3 design_drift_check.py --json
    python3 design_drift_check.py --selftest      # 双向基线自测

退出码: 0 无 P0 / 1 有 P0 / 3 不适用（无声明源）
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor",
        "coverage", ".gates", "__pycache__"}
CODE_EXT = {".html", ".htm", ".css", ".scss", ".vue", ".svelte", ".tsx", ".jsx", ".ts"}
DECL_FILES = ("design-tokens.json", "tokens.json", "tokens.css", "DESIGN.md")

HEX = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
FS = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)\s*(px|rem|em)", re.I)
RADIUS = re.compile(r"border(?:-[a-z]+)?-radius\s*:\s*([^;}]+)", re.I)
FAMILY = re.compile(r"font-family\s*:\s*([^;}]+)", re.I)
CUSTOM_PROP = re.compile(r"(--[a-zA-Z][\w-]*)\s*:\s*([^;}]+)")
VAR_USE = re.compile(r"var\(\s*(--[a-zA-Z][\w-]*)")
WEIGHT = re.compile(r"font-weight\s*:\s*(\d{3})", re.I)

# 纯白/纯黑是墨与纸的端点，任何主题里都必须存在，不算"设计决定"
NEUTRAL_OK = {"#fff", "#ffffff", "#000", "#000000"}


def _is_gray(hx: str) -> bool:
    """严格中性灰（三通道相等）——它只表达明暗，不表达语义，永远允许。"""
    h = hx.lstrip("#").lower()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return False
    return h[0:2] == h[2:4] == h[4:6]

RADIUS_OK = {0.0, 999.0, 9999.0}


def find_root(explicit=None) -> Path:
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
    cwd = Path.cwd()
    if any((cwd / n).exists() for n in DECL_FILES) or (cwd / "package.json").exists():
        return cwd
    here = Path(__file__).resolve()
    home = Path.home().resolve()
    for base in [here.parent, *here.parents[1:]]:
        if base == home or base.parent == base or len(base.parts) <= 2:
            break
        if any((base / n).exists() for n in DECL_FILES):
            return base
    return cwd


def code_files(root: Path) -> list[Path]:
    out = []
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in CODE_EXT:
            continue
        if SKIP & set(p.parts):
            continue
        if p.stat().st_size > 800_000:
            continue
        out.append(p)
    return out


def _norm_hex(h: str) -> str:
    h = h.lower()
    if len(h) == 4:
        h = "#" + "".join(c * 2 for c in h[1:])
    return h


def declared_sets(root: Path):
    """返回 (colors, sizes, radii, families, weights) —— 五个已声明的值集合。"""
    colors: set[str] = set()
    sizes: set[float] = set()
    radii: set[float] = set()
    families: set[str] = set()
    weights: set[str] = set()

    # ── JSON 令牌 ──
    for name in ("design-tokens.json", "tokens.json"):
        p = root / name
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue

        def walk(node):
            if isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
            elif isinstance(node, str):
                for h in HEX.findall(node):
                    colors.add(_norm_hex("#" + h))
                m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)px\s*", node)
                if m:
                    sizes.add(float(m.group(1)))
                    radii.add(float(m.group(1)))
        walk(data)

    # ── DESIGN.md（表格 + 代码块）──
    p = root / "DESIGN.md"
    if p.exists():
        t = p.read_text(encoding="utf-8", errors="ignore")
        for h in HEX.findall(t):
            colors.add(_norm_hex("#" + h))
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(px|rem)\b", t):
            v = float(m.group(1)) * (16 if m.group(2) == "rem" else 1)
            sizes.add(round(v, 2))
            radii.add(round(v, 2))
        for m in re.finditer(r"font-family\s*:\s*([^;}\n]+)", t, re.I):
            first = m.group(1).split(",")[0].strip().strip("\"'").lower()
            if first:
                families.add(first)
        for m in WEIGHT.finditer(t):
            weights.add(m.group(1))

        # 表格行：「| 字体 | Public Sans |」这种写法很常见，光看 font-family: 会漏
        for line in t.splitlines():
            if not line.strip().startswith("|"):
                continue
            cells = [c.strip().strip("`* ") for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            key = cells[0].lower()
            if re.search(r"字体|字形|家族|typeface|font", key):
                for c in cells[1:]:
                    for name in re.split(r"[/,、+]", c):
                        name = name.strip().strip("`* \"'").lower()
                        if name and not re.search(r"[\u4e00-\u9fff]", name) and name not in (
                                "—", "-", "无", "n/a"):
                            families.add(name)
            elif re.search(r"字重|weight", key):
                for c in cells[1:]:
                    weights.update(re.findall(r"\b([1-9]00)\b", c))

    # ── 代码里的自定义属性视为已声明 ──
    for p in code_files(root):
        t = p.read_text(encoding="utf-8", errors="ignore")
        for m in CUSTOM_PROP.finditer(t):
            val = m.group(2).strip()
            for h in HEX.findall(val):
                colors.add(_norm_hex("#" + h))
            mv = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(px|rem)", val)
            if mv:
                v = float(mv.group(1)) * (16 if mv.group(2) == "rem" else 1)
                sizes.add(round(v, 2))
                radii.add(round(v, 2))

    return colors, sizes, radii, families, weights


def check(root: Path, rep):
    dec_colors, dec_sizes, dec_radii, dec_families, dec_weights = declared_sets(root)
    files = code_files(root)

    if not any((root / n).exists() for n in DECL_FILES) and not dec_colors:
        rep["skip"] = "没有 DESIGN.md / design-tokens.json / tokens.json，也没有自定义属性——无从判断"
        return

    used_colors: dict[str, list] = {}
    used_sizes: dict[float, list] = {}
    used_radii: dict[float, list] = {}
    used_families: dict[str, list] = {}
    var_uses: set[str] = set()
    defined_props: set[str] = set()
    used_weights: dict[str, list] = {}

    for p in files:
        t = p.read_text(encoding="utf-8", errors="ignore")
        relp = p.name

        for m in CUSTOM_PROP.finditer(t):
            defined_props.add(m.group(1))

        for m in HEX.finditer(t):
            hx = _norm_hex(m.group(0))
            used_colors.setdefault(hx, []).append(relp)

        for m in FS.finditer(t):
            v = float(m.group(1)) * (16 if m.group(2) == "rem" else 1)
            used_sizes.setdefault(round(v, 2), []).append(relp)

        for m in RADIUS.finditer(t):
            for px in re.finditer(r"(\d+(?:\.\d+)?)px", m.group(1)):
                used_radii.setdefault(float(px.group(1)), []).append(relp)

        for m in FAMILY.finditer(t):
            first = m.group(1).split(",")[0].strip().strip("\"'").lower()
            if first and not first.startswith("var("):
                used_families.setdefault(first, []).append(relp)

        for m in WEIGHT.finditer(t):
            used_weights.setdefault(m.group(1), []).append(relp)

        for m in VAR_USE.finditer(t):
            var_uses.add(m.group(1))

    def allow(hx: str) -> bool:
        return hx in NEUTRAL_OK or _is_gray(hx)

    # DR02 颜色漂移
    drift = {h: f for h, f in used_colors.items() if h not in dec_colors and not allow(h)}
    if drift:
        top = sorted(drift.items(), key=lambda kv: -len(kv[1]))[:6]
        rep["add"]("DR02", "P1", "硬编码颜色不在设计系统里",
                   "、".join(f for _, fs in top for f in fs[:1])[:80],
                   f"{len(drift)} 个色值未声明：" + "、".join(h for h, _ in top),
                   "要么换成 var(--color-*) 令牌，要么把新颜色登记进 DESIGN.md"
                   "（登记前先问：这个颜色承担了新语义吗？没有就用现有的）")

    # DR03 字号漂移（容差 0.1px：只吸收 rem↔px 的换算误差，不吸收"差不多"）
    if dec_sizes:
        off = {v: f for v, f in used_sizes.items()
               if not any(abs(v - d) <= 0.1 for d in dec_sizes)}
        if off:
            top = sorted(off.items())[:8]
            rep["add"]("DR03", "P1", "字号不在刻度上",
                       "、".join(f for _, fs in top for f in fs[:1])[:80],
                       f"{len(off)} 个字号未声明：" + "、".join(f"{v}px" for v, _ in top),
                       "收到已声明的刻度上（常见 12/13/14/16/18/20/24/32/40/48）；"
                       "刻度不够就先改刻度，不要在组件里发明新值")

    # DR04 圆角漂移
    if dec_radii:
        off = {v: f for v, f in used_radii.items()
               if v not in RADIUS_OK and not any(abs(v - d) <= 0.5 for d in dec_radii)}
        if off:
            top = sorted(off.items())
            rep["add"]("DR04", "P2", "圆角不在刻度上",
                       "、".join(f for _, fs in top for f in fs[:1])[:80],
                       f"{len(off)} 个圆角未声明：" + "、".join(f"{v}px" for v, _ in top),
                       "圆角只该有三种：0（方）、令牌里的中值、999（全圆）。中间值越多越像拼装")

    # DR05 字体家族漂移
    if dec_families:
        off = {f: v for f, v in used_families.items() if f not in dec_families}
        noise = {"inherit", "initial", "unset", "serif", "sans-serif", "monospace",
                 "system-ui", "revert", "currentcolor"}
        off = {f: v for f, v in off.items() if f not in noise}
        if off:
            rep["add"]("DR05", "P1", "字体家族不在声明里",
                       "、".join(list(off.values())[0][:1])[:80],
                       "未声明的家族：" + "、".join(sorted(off)[:6]),
                       "家族只能来自 DESIGN.md 的字体表。第三、第四个家族通常是"
                       "「这里想换个感觉」的临时决定，最后会变成四套嗓音")

    # DR06 字重声明与使用不一致
    if dec_weights:
        extra = {w for w in used_weights if w not in dec_weights}
        if extra:
            rep["add"]("DR06", "P2", "用了未声明的字重",
                       "、".join(list(used_weights[w])[0] for w in sorted(extra)[:3]),
                       "未声明字重：" + "、".join(sorted(extra)),
                       "只声明并加载真正用到的 2–3 个。用浏览器合成粗体会糊且宽度不对")

    # DR07 引用不存在的令牌（P0：静默失效）
    missing = sorted(v for v in var_uses if v not in defined_props)
    if missing:
        rep["add"]("DR07", "P0", "引用了不存在的令牌",
                   "全站 CSS",
                   f"{len(missing)} 个：{'、'.join(missing[:6])}"
                   + ("…" if len(missing) > 6 else ""),
                   "var() 找不到定义时不会报错，会静默回落到初始值——"
                   "颜色变黑、圆角归零、间距塌陷。补齐定义或改回已声明的令牌")

    # DR08 定义了却没人用（提示）
    unused = sorted(p for p in defined_props if p not in var_uses)
    if len(unused) >= 6:
        rep["add"]("DR08", "P2", "令牌定义了但从未引用",
                   "全站 CSS", f"{len(unused)} 个未被 var() 引用：{'、'.join(unused[:6])}…",
                   "删掉没人用的令牌，或把它们真正接到组件上。"
                   "只增不用的令牌表会在半年后变成没人敢动的化石")


class Rep:
    def __init__(self):
        self.findings = []
        self.skip = None

    def add(self, code, sev, name, where, msg, fix):
        self.findings.append({"id": code, "sev": sev, "name": name,
                              "where": where, "msg": msg, "fix": fix})


def run(root: Path):
    rep = Rep()
    holder = {"add": rep.add}
    check(root, holder)
    # check() 里写的是 holder["skip"]，不搬回来就等于 SKIP 永远不生效
    # （实测：没有 DESIGN.md 的项目一直被判 PASS）
    if holder.get("skip"):
        rep.skip = holder["skip"]
    return rep


def selftest() -> int:
    """双向基线：坏样本必须报，干净样本必须全过。"""
    ok = fails = 0

    def case(name, expect, files: dict, must_pass=False):
        nonlocal ok, fails
        td = Path(tempfile.mkdtemp())
        try:
            for rel, txt in files.items():
                p = td / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(txt, encoding="utf-8")
            rep = run(td)
            got = {f["id"] for f in rep.findings}
            if must_pass:
                good = not got
            else:
                good = expect in got
            if good:
                ok += 1
                print(f"  [OK]   {name}")
            else:
                fails += 1
                print(f"  [MISS] {name}  实际只报了 {sorted(got) or '无'}")
        finally:
            shutil.rmtree(td, ignore_errors=True)

    DESIGN = ("# 设计系统\n\n| 角色 | 值 |\n|---|---|\n"
              "| 墨 | #1A1A1A |\n| 纸 | #FAFAF7 |\n| 主色 | #0F766E |\n"
              "| 正文 | 16px |\n| 小字 | 13px |\n| 圆角 | 8px |\n"
              "| 字体 | Public Sans |\n| 字重 | 400 / 600 |\n")

    print("\n── design_drift_check（DR02–DR08 + 干净样本）──")
    case("DR02 未声明颜色", "DR02",
         {"DESIGN.md": DESIGN, "src/a.css": ".x{color:#1D4ED8}"})
    case("DR03 未声明字号", "DR03",
         {"DESIGN.md": DESIGN, "src/a.css": ".x{font-size:16.5px}"})
    case("DR04 未声明圆角", "DR04",
         {"DESIGN.md": DESIGN, "src/a.css": ".x{border-radius:6px}"})
    case("DR05 未声明字体", "DR05",
         {"DESIGN.md": DESIGN, "src/a.css": ".x{font-family:\"Comic Sans\",cursive}"})
    case("DR06 未声明字重", "DR06",
         {"DESIGN.md": DESIGN, "src/a.css": ".x{font-weight:300}"})
    case("DR07 引用不存在的令牌", "DR07",
         {"DESIGN.md": DESIGN, "src/a.css": ".x{color:var(--color-nope)}"})
    case("干净样本必须全过", "", {
        "DESIGN.md": DESIGN,
        "src/a.css": ("::selection{background:#0F766E;color:#FAFAF7}\n"
                      ":root{--color-ink:#1A1A1A;--color-brand:#0F766E}\n"
                      "body{font-size:16px;color:var(--color-ink);"
                      "font-family:\"Public Sans\",sans-serif;font-weight:400}\n"
                      "small{font-size:13px}\n"
                      ".card{border-radius:8px;font-weight:600}"),
    }, must_pass=True)

    print(f"\n合计 {ok} 项通过，{fails} 项失败")
    if fails:
        print("[FAIL] 有规则失效或误报。改规则后必须重跑本自测。")
        return 1
    print("[PASS] 全部规则的应报/不应报都成立。")
    return 0


def main(argv):
    args = argv[1:]
    if "--selftest" in args:
        return selftest()

    root = None
    if "--root" in args:
        i = args.index("--root")
        if i + 1 < len(args):
            root = args[i + 1]
    root_path = find_root(root)

    rep = run(root_path)

    if rep.skip:
        if "--json" in args:
            print(json.dumps({"root": str(root_path), "skip": rep.skip,
                              "findings": []}, ensure_ascii=False, indent=2))
        else:
            print(f"设计系统漂移检查  root={root_path}")
            print(f"[SKIP] {rep.skip}")
        return 3

    if "--json" in args:
        print(json.dumps({"root": str(root_path), "findings": rep.findings},
                         ensure_ascii=False, indent=2))
        if "--strict" in args:
            return 1 if rep.findings else 0
        return 1 if any(f["sev"] == "P0" for f in rep.findings) else 0

    print(f"设计系统漂移检查  root={root_path}")
    if not rep.findings:
        print("\n[PASS] 代码里出现的颜色/字号/圆角/字体/字重，全部来自设计系统。")
        return 0

    order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    for f in sorted(rep.findings, key=lambda x: order.get(x["sev"], 9)):
        print(f"\n[{f['sev']}] {f['id']} {f['name']}")
        print(f"   位置  {f['where']}")
        print(f"   实测  {f['msg']}")
        print(f"   怎么改 {f['fix']}")

    p0 = [f for f in rep.findings if f["sev"] == "P0"]
    print(f"\n合计 {len(rep.findings)} 处（P0 {len(p0)}）")
    if "--strict" in args:
        # 严格模式：任何一处发现都阻断（发布前自检/基线用；日常仍按 P0 阻断）
        return 1 if rep.findings else 0
    return 1 if p0 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
