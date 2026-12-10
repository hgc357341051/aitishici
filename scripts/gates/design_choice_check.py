#!/usr/bin/env python3
"""设计选择检查 —— 10 项（纯标准库）。

解决一个具体问题：**「查过设计库」和「按库做了」之间没有任何证据。**
没有证据时，AI 会绕开库直接凭感觉配色，最后又回到同质化。

所以要求项目根有一份 `design-choice.json`（由 design_query.py --apply 生成），
并把所选 id 与库对账：库里有、家族不重复、token 与配色一致。

用法:
    python3 design_choice_check.py
    python3 design_choice_check.py --init          生成空白模板
    python3 design_choice_check.py -f 其他路径.json
    python3 design_choice_check.py --json

退出码: 0 通过 / 1 不通过 / 2 参数错误 / 3 不适用（本项目无界面）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CHOICE_CANDS = ["design-choice.json", "docs/design-choice.json",
                ".design/design-choice.json"]
HERE = Path(__file__).resolve().parent
LIB_CANDS = ["scripts/design/library", "design/library",
             "templates/design/library", "library"]
# 项目里没复制设计库时，回落到专家包自带的库（否则每个项目都要复制一份才能对账）
PKG_LIB = HERE.parent / "design" / "library"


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


def has_ui(root: Path) -> bool:
    skip = {"node_modules", ".git", "dist", "build", ".next", "vendor"}
    for pat in ("*.html", "*.css", "*.scss", "*.vue", "*.svelte", "*.tsx", "*.jsx"):
        for p in root.rglob(pat):
            if not (skip & set(p.parts)):
                return True
    return False


def load_lib(root: Path):
    cands = [root / c for c in LIB_CANDS]
    if PKG_LIB not in cands:
        cands.append(PKG_LIB)          # 回落到专家包自带的库
    for d in cands:
        if (d / "styles.json").exists():
            return {
                "dir": d,
                "styles": {x["id"]: x for x in json.loads((d / "styles.json").read_text("utf-8"))},
                "palettes": {x["id"]: x for x in json.loads((d / "palettes.json").read_text("utf-8"))},
                "types": {x["id"]: x for x in json.loads((d / "type-pairs.json").read_text("utf-8"))},
                "layouts": {x["id"]: x for x in json.loads((d / "layout-recipes.json").read_text("utf-8"))},
                "ux": {x["id"]: x for x in json.loads((d / "ux-rules.json").read_text("utf-8"))},
            }
    return None


TEMPLATE = """{
  "library": "1.0.0",
  "product": "",
  "style": "",
  "styleContrast": "",
  "palette": "",
  "paletteDark": "",
  "typePair": "",
  "layouts": [],
  "uxRules": []
}
"""


def main(argv):
    if "--init" in argv:
        p = Path("design-choice.json")
        if p.exists():
            print(f"{p} 已存在，未覆盖。")
            return 0
        p.write_text(TEMPLATE, encoding="utf-8")
        print("已生成 design-choice.json。")
        print("推荐用：python3 scripts/design/design_query.py --brief \"产品名\" "
              "--industry 行业 --mood 情绪 --apply design-choice.json")
        return 0

    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    print(f"设计选择检查  root={root}")

    if not has_ui(root):
        print("\n[N/A] 本项目没有界面文件（html/css/vue/tsx…），设计选择不适用。")
        return 3

    fails, warns = [], []

    # D01 选择文件
    choice_path = None
    if "-f" in argv:
        choice_path = Path(argv[argv.index("-f") + 1])
        data = json.loads(choice_path.read_text("utf-8"))
    else:
        for c in CHOICE_CANDS:
            if (root / c).exists():
                choice_path = root / c
                data = json.loads(choice_path.read_text("utf-8"))
                break
    if not choice_path:
        print("  [FAIL] D01  找不到 design-choice.json")
        print("        跑：python3 scripts/design/design_query.py --brief \"产品名\" \\")
        print("              --industry 行业 --mood 情绪 --apply design-choice.json")
        print("\n[FAIL] 1 项：有界面却没有登记设计方向。")
        print("       凭感觉配色是 AI 同质化的起点，必须留下选择依据。")
        return 1

    print(f"选择文件：{choice_path}")

    lib = load_lib(root)
    if not lib:
        print("  [FAIL] D02  找不到设计库（scripts/design/library/）")
        print("        把 templates/design/library 复制到项目 scripts/design/library/")
        print("\n[FAIL] 无法对账：库不在项目里，选了什么都无法验证。")
        return 1

    def need(code, field, pool, label):
        v = data.get(field)
        if not v:
            fails.append(f"{code}  {field} 未填（用 --apply 生成）")
            return None
        if v not in pool:
            fails.append(f"{code}  {field}={v} 不在库里（{label}）")
            return None
        return pool[v]

    style = need("D02", "style", lib["styles"], "风格")
    palette = need("D03", "palette", lib["palettes"], "配色")
    tpair = need("D04", "typePair", lib["types"], "字体对")

    if tpair and tpair.get("overused"):
        warns.append(f"字体对「{tpair['display']} + {tpair['body']}」含高频默认字体，"
                     "确认是刻意选择（而不是没做决策）")

    if data.get("styleContrast"):
        if data["styleContrast"] not in lib["styles"]:
            warns.append(f"styleContrast={data['styleContrast']} 不在库里")
        elif data["styleContrast"] == data.get("style"):
            warns.append("styleContrast 与 style 相同，起不到对比作用")

    if data.get("paletteDark") and data["paletteDark"] not in lib["palettes"]:
        warns.append(f"paletteDark={data['paletteDark']} 不在库里")

    # 版式：≥3 个且家族不重复
    layouts = data.get("layouts") or []
    bad_l = [l for l in layouts if l not in lib["layouts"]]
    if bad_l:
        fails.append(f"D05  layouts 里有库中没有的 id：{', '.join(bad_l)}")
    fams = {lib["layouts"][l]["family"] for l in layouts if l in lib["layouts"]}
    if len(layouts) < 3:
        fails.append(f"D05  layouts 只有 {len(layouts)} 个，至少 3 个")
    elif len(fams) < 3:
        fails.append(f"D06  layouts 家族只有 {len(fams)} 种（{', '.join(sorted(fams))}），至少 3 种")

    ux = data.get("uxRules") or []
    if len(ux) < 4:
        warns.append(f"uxRules 只列了 {len(ux)} 条，建议 ≥4")
    bad_ux = [u for u in ux if u not in lib["ux"]]
    if bad_ux:
        warns.append(f"uxRules 里有库中没有的 id：{', '.join(bad_ux)}")

    # 配色 token 是否真的落到了 CSS（有 CSS 才查）
    if palette:
        css_files = [p for p in root.rglob("*.css")
                     if not {"node_modules", ".git", "dist", "build"} & set(p.parts)][:20]
        found = False
        want = palette["colors"]["primary"].lower()
        for p in css_files:
            txt = p.read_text("utf-8", errors="ignore").lower()
            if want in txt:
                found = True
                break
            m = re.search(r"--primary\s*:\s*(#[0-9a-f]{3,8})", txt)
            if m and m.group(1) != want:
                warns.append(f"{p.relative_to(root)} 的 --primary={m.group(1)} 与所选配色 {want} 不同")
                found = True
                break
        if css_files and not found:
            warns.append(f"CSS 里没找到所选配色的主色 {want}——选了但没用上？")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)

    if "--json" in argv:
        print(json.dumps({"choice": str(choice_path), "fail": fails, "warn": warns},
                         ensure_ascii=False, indent=2))

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。设计方向没有落到可对账的程度。")
        return 1
    print(f"[PASS] 设计方向已登记：{style['name']} / {palette['name']} / "
          f"{tpair['display']}+{tpair['body']} / {len(fams)} 种版式家族")
    if warns:
        print(f"       {len(warns)} 条建议待确认。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
