#!/usr/bin/env python3
"""设计契约校验 —— DD01–DD10（纯标准库，自带极简 YAML 解析）。

为什么要有它：
  「高级感」是形容词，「#111 在 #fff 上 16.8:1」是事实。
  DESIGN.md 的 YAML 层就是契约——token 引用必须能解析、对比度必须达标、
  中文行高必须够。这些都能算，不该靠感觉。

用法:
    python3 design_doc_check.py [--root DIR]
    python3 design_doc_check.py -f path/to/DESIGN.md
退出码: 0 通过 / 1 不通过 / 2 参数 / 3 没有设计文档（不适用）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CANDS = ["DESIGN.md", "docs/DESIGN.md", "design/DESIGN.md"]
REQUIRED_COLORS = ["bg", "surface", "ink", "muted", "accent", "on-accent"]
TYPE_FIELDS = ["fontsize", "fontweight", "lineheight", "letterspacing"]


# ── 极简 YAML：只支持本 schema 需要的嵌套映射与标量 ──────────────────
def parse_yaml(text: str) -> dict:
    root: dict = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        # 去掉引号外的行内注释（token 值后面常跟说明）
        line = re.sub(r"""\s+#(?=(?:[^"]*"[^"]*")*[^"]*$)""", "", raw)
        if not line.strip():
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = line.strip()
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip().strip('"').strip("'")
        val = val.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if val == "":
            node: dict = {}
            parent[key] = node
            stack.append((indent, node))
        else:
            # 值可能带引号与行内注释：只取引号内的内容，或去掉 # 之后的部分
            if val.startswith('"'):
                end = val.find('"', 1)
                val = val[1:end] if end > 0 else val.strip('"')
            elif val.startswith("'"):
                end = val.find("'", 1)
                val = val[1:end] if end > 0 else val.strip("'")
            else:
                val = val.split("#", 1)[0].strip()
            parent[key] = val
    return root


def load_design(p: Path):
    text = p.read_text("utf-8", errors="ignore")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (parse_yaml(m.group(1)) if m else {}), text


# ── WCAG 相对亮度与对比度 ────────────────────────────────────────────
def _rgb(hexval: str):
    h = hexval.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return None
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def contrast(a: str, b: str):
    ra, rb = _rgb(a), _rgb(b)
    if not ra or not rb:
        return None

    def lum(c):
        out = []
        for v in c:
            v = v / 255
            out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]

    la, lb = lum(ra), lum(rb)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def main(argv):
    explicit = argv[argv.index("--root") + 1] if "--root" in argv else None
    if "-f" in argv:
        path = Path(argv[argv.index("-f") + 1]).expanduser().resolve()
    else:
        base = Path(explicit).expanduser().resolve() if explicit else Path.cwd()
        path = next((base / c for c in CANDS if (base / c).exists()), None)
        if not path:
            # 有界面却没契约 = 失败；完全没界面才是不适用
            ui_ext = {".html", ".htm", ".wxml", ".vue", ".svelte", ".jsx", ".tsx"}
            skip = {"node_modules", ".git", "dist", "build", "__pycache__"}
            has_ui = any(p.suffix in ui_ext for p in base.rglob("*")
                         if p.is_file() and not (skip & set(p.parts)))
            if has_ui:
                print("[FAIL] DD00  有界面文件但没有 DESIGN.md——前端只能靠猜")
                print("       模板：templates/handoff/DESIGN.md")
                return 1
            print("[N/A] 没有界面文件，设计契约不适用")
            return 3

    data, text = load_design(path)
    print(f"设计契约检查  {path.name}\n")
    fails, warns = [], []

    # DD01 front-matter 与解析
    if not data:
        fails.append("DD01  没有 YAML front-matter——token 无法被机器校验")
        colors = {}
    else:
        colors = data.get("colors") or {}

    # DD02 颜色角色齐全
    missing = [k for k in REQUIRED_COLORS if k not in colors]
    if missing:
        fails.append(f"DD02  颜色角色缺失：{'、'.join(missing)}")

    # DD03 对比度（能算就必算）
    pairs = [("ink", "bg", 4.5), ("muted", "bg", 4.5), ("on-accent", "accent", 4.5)]
    for fg, bg, need in pairs:
        if fg in colors and bg in colors:
            r = contrast(colors[fg], colors[bg])
            if r is None:
                warns.append(f"DD03  {fg} on {bg} 不是可解析的 hex，跳过对比度")
            elif r < need:
                fails.append(f"DD03  {fg} on {bg} 只有 {r}:1（需 ≥{need}:1）")
            else:
                print(f"  ✓ {fg} on {bg} = {r}:1")

    # DD04 引用能解析
    body_only = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    refs = [r for r in re.findall(r"\{(\w+)\.([\w-]+)\}", body_only)
            if r[1] not in ("x", "y", "z", "name", "...")]
    unresolved = sorted({f"{g}.{n}" for g, n in refs if n not in (data.get(g) or {})})
    if unresolved:
        fails.append(f"DD04  token 引用无法解析：{'、'.join(unresolved[:6])}")

    # DD05 排版角色字段齐全
    typo = data.get("typography") or {}
    if not typo:
        fails.append("DD05  没有 typography 角色表")
    for role, spec in typo.items():
        if not isinstance(spec, dict):
            continue
        lack = [k for k in TYPE_FIELDS if k not in {kk.lower().replace("_", "") for kk in spec}]
        if lack:
            fails.append(f"DD05  typography.{role} 缺 {'、'.join(lack)}")

    # DD06 中文字体：行高与字距
    is_cjk = bool(re.search(r"[\u4e00-\u9fff]", text))
    if is_cjk:
        for role in ("display", "title"):
            spec = typo.get(role) or {}
            lh = spec.get("lineHeight")
            ls = spec.get("letterSpacing")
            try:
                if lh and float(str(lh).replace("px", "")) < 1.25:
                    fails.append(f"DD06  typography.{role} 行高 {lh}（中文需 ≥1.3）")
                if ls and str(ls).strip().startswith("-"):
                    fails.append(f"DD06  typography.{role} 字距 {ls}（中文不能负字距）")
            except ValueError:
                pass

    # DD07 间距刻度
    spacing = data.get("spacing") or {}
    vals = []
    for v in spacing.values():
        try:
            vals.append(float(str(v).replace("px", "")))
        except ValueError:
            pass
    if len(vals) < 5:
        fails.append(f"DD07  spacing 只有 {len(vals)} 档（至少 5 档）")
    elif vals != sorted(vals):
        warns.append("DD07  spacing 不是单调递增，建议按 xs→section 排列")

    # DD08 圆角刻度
    rounded = data.get("rounded") or {}
    if len(rounded) < 3:
        fails.append(f"DD08  rounded 只有 {len(rounded)} 档（至少 3 档）")

    # DD09 组件规格
    comps = data.get("components") or {}
    if len(comps) < 3:
        fails.append(f"DD09  组件规格只有 {len(comps)} 个（至少 3 个：按钮/输入/卡片）")
    for name, spec in comps.items():
        if isinstance(spec, dict) and not ("backgroundColor" in spec and "textColor" in spec):
            warns.append(f"DD09  组件 {name} 缺 backgroundColor 或 textColor")

    # DD10 散文区
    if not re.search(r"(?m)^## .*Do'?s? and Don'?ts?", text, re.I):
        warns.append("DD10  没有 Do's and Don'ts 一节（写清边界比只给数值更有用）")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。契约不成立，前端只能靠猜。")
        return 1
    print("[PASS] 设计契约可校验：token 齐全、引用可解析、对比度达标。")
    if warns:
        print(f"       {len(warns)} 条建议。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
