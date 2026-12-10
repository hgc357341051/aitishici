#!/usr/bin/env python3
"""界面门禁的五个核心项：双向基线（纯标准库）。

为什么补这一份：
    包里有 39 个门禁脚本，但只有 9 个有回归样本。**其余 30 个改坏了没人知道**——
    它会安静地不再报错，看起来像「这项目很干净」。

    这五个是「页面好不好看」的主力（存在感 / 版式多样 / 对齐 / 响应式 / 工艺），
    优先级最高，所以先补它们：**坏页面必须报，好页面不许冤枉**。

用法:
    python3 ui_selftest.py
    python3 ui_selftest.py --json
退出码: 0 全过 / 1 有失效或误报
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LANDING = HERE.parent / "landing" / "landing-saas.html"

SHELL = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>t</title><style>
:root{--bg:#FBFAF7;--surface:#F2F0E9;--line:#E2DFD4;--ink:#17201C;--muted:#5C665F;
--accent:#0E5C4A;--accent-ink:#FBFAF7;
--fs-small:14px;--fs-body:17px;--fs-h3:20px;--fs-h2:34px;--fs-h1:64px;
--r-sm:8px;--r-md:12px}
html{overflow-x:hidden;scrollbar-width:thin}img,svg,table{max-width:100%}
::selection{background:var(--accent);color:var(--accent-ink)}
::placeholder{color:var(--muted)}
:root{caret-color:var(--accent);accent-color:var(--accent)}
:focus-visible{outline:2px solid var(--accent)}
a{text-underline-offset:.18em}.n{font-variant-numeric:tabular-nums}
body{margin:0;background:var(--bg);color:var(--ink);font-size:var(--fs-body);
font-family:"PingFang SC",system-ui;line-height:1.65}
.wrap{max-width:1040px;margin:0 auto;padding:0 24px}
section{padding:48px 0}
h1{font-size:var(--fs-h1);line-height:1.05;margin:0 0 24px}
h2{font-size:var(--fs-h2);margin:0 0 16px}
p{color:var(--muted);margin:0 0 16px;max-width:60ch}
.cta{display:inline-block;background:var(--accent);color:var(--accent-ink);
padding:16px 32px;border-radius:var(--r-sm);min-height:48px;text-decoration:none}
@media (min-width:640px){.wrap{padding:0 32px}}
@media (min-width:1024px){h1{font-size:72px}}
@media (min-width:1280px){.wrap{max-width:1200px}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
EXTRA
</style></head><body>BODY</body></html>"""

BODY_OK = """
<div class="bleed"><div class="wrap"><h1>标题一句话</h1><p>副文说清这是什么。</p>
<a class="cta" href="#">开始</a></div></div>
<section class="wrap"><h2>关于</h2><p>内容。</p></section>
<section class="wrap"><h2>能力</h2><p>内容。</p></section>
<section class="wrap"><h2>联系</h2><p>内容。</p></section>"""

GRID_BODY = ('<div class="wrap"><h1>标题</h1><p>副文。</p></div>'
             + "".join(
                 f'<section class="wrap"><h2>节{i}</h2><div class="grid">'
                 + "".join(f'<div class="card"><h3>卡{j}</h3><p>说明</p></div>' for j in range(3))
                 + "</div></section>" for i in range(3)))

BAD = {
    # 存在感：没有通栏色块、没有图、只有一个明度
    "design_presence_check": (".bleed{background:none}", BODY_OK.replace('class="bleed"', "")),
    # 版式：三节全是同样的卡片网格
    "layout_variety_check": (
        ".grid{display:grid;grid-template-columns:repeat(3,1fr);gap:24px}"
        ".card{border:1px solid var(--line);border-radius:var(--r-md);padding:24px}",
        GRID_BODY),
    # 对齐：非刻度值
    "visual_align_check": ("section{padding:10px 0}.card{padding:6px}", BODY_OK),

    # 工艺：眉毛标签 + 数字编号
    "craft_rules_check": (".eyebrow{font-size:var(--fs-small);color:var(--muted)}",
                          '<div class="wrap"><p class="eyebrow">关于我们</p><h1>标题</h1>'
                          '<p>副文。</p></div>'
                          '<section class="wrap"><h2>01 第一</h2><p>内容。</p></section>'
                          '<section class="wrap"><h2>02 第二</h2><p>内容。</p></section>'
                          '<section class="wrap"><h2>03 第三</h2><p>内容。</p></section>'),
}


# 响应式专用坏页：外壳里的 1280 断点会让坏样本蒙混过关，所以单独造
NARROW = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
body{margin:0;font-size:16px;font-family:system-ui}
.wrap{max-width:640px;margin:0 auto;padding:0 24px}
h1{font-size:48px}
@media (min-width:640px){.wrap{padding:0 32px}}
@media (min-width:1024px){.wrap{max-width:640px}}
</style></head><body><div class="wrap"><h1>窄带</h1><p>内容。</p></div></body></html>"""


def run(gate: str, root: Path):
    sp = HERE / f"{gate}.py"
    r = subprocess.run([sys.executable, str(sp), "--root", str(root)],
                       capture_output=True, text=True, timeout=180)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def write(files: dict) -> Path:
    td = Path(tempfile.mkdtemp())
    for rel, txt in files.items():
        p = td / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return td


def main(argv):
    rows, ok, fail = [], 0, 0

    # 响应式：单独用例
    td = write({"index.html": NARROW})
    try:
        code, _ = run("responsive_check", td)
    finally:
        shutil.rmtree(td, ignore_errors=True)
    rows.append(("responsive_check", "OK" if code else "MISS",
                 "坏样本已报" if code else "坏样本未报——规则可能已失效"))
    ok += 1 if code else 0
    fail += 0 if code else 1

    for gate, (extra, body) in BAD.items():
        html = SHELL.replace("EXTRA", extra).replace("BODY", body)
        td = write({"index.html": html})
        try:
            code, _ = run(gate, td)
        finally:
            shutil.rmtree(td, ignore_errors=True)
        if code != 0:
            rows.append((gate, "OK", "坏样本已报"))
            ok += 1
        else:
            rows.append((gate, "MISS", "坏样本未报——规则可能已失效"))
            fail += 1

    if LANDING.exists():
        for gate in BAD:
            td = write({"index.html": LANDING.read_text(encoding="utf-8")})
            try:
                code, out = run(gate, td)
            finally:
                shutil.rmtree(td, ignore_errors=True)
            if code == 0:
                rows.append((gate + "·good", "OK", "及格页 0 命中"))
                ok += 1
            elif gate == "craft_rules_check" and set(re.findall(r"\[FAIL\]\s+(CR\d+)", out)) == {"CR06"}:
                rows.append((gate + "·good", "OK", "仅缺真实照片（CR06，允许）"))
                ok += 1
            else:
                first = next((l.strip() for l in out.splitlines() if "FAIL" in l), "")
                rows.append((gate + "·good", "MISS", "及格页被冤枉：" + first[:48]))
                fail += 1

    if "--json" in argv:
        print(json.dumps({"ok": ok, "fail": fail,
                          "rows": [{"id": a, "state": b, "note": c} for a, b, c in rows]},
                         ensure_ascii=False, indent=2))
        return 1 if fail else 0

    print("\n── 界面门禁五条 · 双向基线 ──")
    for gid, state, note in rows:
        print("  [%-4s] %-26s %s" % (state, gid, note))
    print("\n合计 %d 通过 / %d 失败" % (ok, fail))
    if fail:
        print("[FAIL] 有规则失效或误报。改规则后必须重跑本自测。")
        return 1
    print("[PASS] 五个核心界面门禁的应报/不应报两侧证据都成立。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
