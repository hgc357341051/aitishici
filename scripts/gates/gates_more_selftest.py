#!/usr/bin/env python3
"""其余门禁的契约基线：不崩 + 该报必报 + 静默通过必须说明理由。

为什么需要：
    包里 36 个门禁，之前只有 9 个有"该报/不该报"的回归样本。
    其余 26 个改坏了没人知道——它们会安静地不再报错，看起来像"这个项目很干净"。

这一份比"逐条造夹具"更便宜，但能挡住三类真事故：
    1. **崩**：语法错、导入错、路径错（空目录跑一遍立刻暴露）；
    2. **该报不报**：拿一个"明显有问题"的项目跑，必须报；
    3. **假通过**：没东西可查时返回 0（等于告诉用户"查过了，没问题"）——
       必须显式 SKIP(3) 或写明为什么 0 分是成立的。

用法:
    python3 gates_more_selftest.py
    python3 gates_more_selftest.py --json
退出码: 0 全过 / 1 有契约被破坏
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 26 个此前没有回归样本的门禁
MANY = ("api_contract_check backup_check checkpoint coherence_check craft_baseline_check "
        "deps_check design_choice_check design_doc_check design_drift_check dom_probe "
        "dom_render handbook_check handoff_check launch_check question_bank_check "
        "ref_check repo_map research_brief_check review_coverage spec_check "
        "spec_official_check state_check test_strategy_check ux_score visual_diff "
        "waiver_check").split()

# 在"明显有问题的项目"上必须报（exit 1）的
MUST_FIRE = {
    "api_contract_check", "coherence_check", "craft_baseline_check", "deps_check",
    "design_choice_check", "design_doc_check", "handbook_check",
    "launch_check", "review_coverage", "spec_official_check", "state_check",
}

# 允许在坏项目上返回 0 的，必须写明理由（"查了，确实没问题"或"这项不针对项目"）
EXPLAINED_ZERO = {
    "question_bank_check": "校验的是**包内**弹窗题库，不看用户项目",
    "repo_map": "认不出仓库类型时 SKIP(3)，认得出来才画图——不针对空项目",
    "checkpoint": "交互式检查点工具，非判定型门禁",
    "dom_probe": "采集脚本，没有 .design/metrics.json 时 SKIP",
    "dom_render": "渲染采集，没有 html 时 SKIP",
    "backup_check": "需备份目录结构，空项目 SKIP",
    "research_brief_check": "需 research 产物，空项目 SKIP",
    "spec_check": "需 SPEC.md，空项目 SKIP",
    "test_strategy_check": "需测试策略文档，空项目 SKIP",
    "visual_diff": "需两份截图，空项目 SKIP",
    "waiver_check": "需豁免清单，空项目 SKIP",
    "ux_score": "评分表：证据不足时打 [WARN] 并说明分数不可用，不是静默 PASS",
}


def bad_project() -> Path:
    """一个"明显有问题"的最小项目：UI 有硬伤、依赖没锁版本、接口没契约、缺工程文档。"""
    td = Path(tempfile.mkdtemp())
    (td / "src").mkdir()
    (td / "index.html").write_text(
        '<!doctype html><html><head><meta charset="utf-8"><style>\n'
        'body{font-family:Arial;font-size:13px;color:#333}\n'
        '.card{border:1px solid #ddd;border-radius:6px;padding:10px}\n'
        'h1{font-size:16px;color:#1D4ED8}\n'
        '</style></head><body><h1 style="color:#1D4ED8">t</h1>\n'
        '<div class="card">a</div><div class="card">b</div><div class="card">c</div>\n'
        '<img src="missing.png"><a href="nope.html">x</a></body></html>\n',
        encoding="utf-8")
    (td / "package.json").write_text(json.dumps({
        "name": "t", "version": "0.0.1",
        "dependencies": {"react": "*", "lodash": "latest", "express": "^4"},
        "devDependencies": {"typescript": "*"}}), encoding="utf-8")
    (td / "src" / "app.ts").write_text(
        "router.post('/api/orders', async (req,res)=>{\n"
        "  const rows = await db.findMany({});\n  res.json(rows);\n});\n"
        "export function pay(){ return fetch('https://x') }\n", encoding="utf-8")
    (td / "README.md").write_text("# t\n", encoding="utf-8")
    return td


def run(gate: str, root: Path, extra: tuple = ()):
    sp = HERE / f"{gate}.py"
    if not sp.exists():
        return None, "脚本不存在"
    try:
        r = subprocess.run([sys.executable, str(sp), "--root", str(root), *extra],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None, "超时"
    err = (r.stderr or "")
    if "Traceback" in err:
        tail = err.strip().splitlines()[-1]
        return None, f"崩溃：{tail[:60]}"
    return r.returncode, (r.stdout or "")


def main(argv):
    rows, ok, fail = [], 0, 0

    empty = Path(tempfile.mkdtemp())
    bad = bad_project()
    try:
        # ① 空目录：不许崩
        for g in MANY:
            code, out = run(g, empty)
            if code is None:
                rows.append((g, "CRASH", out))
                fail += 1
            else:
                rows.append((g, "OK", f"空目录 exit={code}"))
                ok += 1

        # ② 坏项目：该报必报
        for g in sorted(MUST_FIRE):
            code, out = run(g, bad)
            if code == 1:
                ok += 1
                continue
            rows.append((g, "MISS", f"坏项目上 exit={code}（应报 1）"))
            fail += 1

        # ②b design_drift 专用：有设计系统但代码跑偏，必须报
        drift = Path(tempfile.mkdtemp())
        try:
            (drift / "DESIGN.md").write_text(
                "# Design\n\n```css\n:root{--color-ink:#111111;--radius:8px}\n```\n",
                encoding="utf-8")
            (drift / "index.html").write_text(
                '<!doctype html><html><body>'
                '<h1 style="color:#1D4ED8;border-radius:6px">t</h1>'
                '</body></html>', encoding="utf-8")
            # --strict：漂移默认只报 P1 不阻断，严格模式才退 1（发布前自检用）
            code, out = run("design_drift_check", drift, ("--strict",))
            if code == 1:
                ok += 1
            else:
                rows.append(("design_drift_check", "MISS",
                             f"有 DESIGN.md 但代码用 #1D4ED8 / 6px 圆角时 exit={code}（应报 1）"))
                fail += 1
        finally:
            shutil.rmtree(drift, ignore_errors=True)

        # ③ 其余：不许冒充 PASS（0 必须解释过）
        for g in MANY:
            if g in MUST_FIRE:
                continue
            code, out = run(g, bad)
            if code == 1:
                ok += 1
                continue
            if code in (2, 3):
                ok += 1
                continue
            if code == 0 and g in EXPLAINED_ZERO:
                ok += 1
                continue
            rows.append((g, "SILENT", f"坏项目上 exit=0，但没登记理由——"
                                       f"等于告诉用户「查过了没问题」"))
            fail += 1
    finally:
        shutil.rmtree(empty, ignore_errors=True)
        shutil.rmtree(bad, ignore_errors=True)

    if "--json" in argv:
        print(json.dumps({"ok": ok, "fail": fail,
                          "rows": [{"id": a, "state": b, "note": c} for a, b, c in rows]},
                         ensure_ascii=False, indent=2))
        return 1 if fail else 0

    bads = [r for r in rows if r[1] != "OK"]
    if bads:
        print("\n── 其余门禁契约基线：未通过项 ──")
        for g, state, note in bads:
            print(f"  [{state:<6}] {g:<22} {note}")
    print(f"\n合计 {ok} 项契约成立 / {fail} 项被破坏"
          f"（覆盖 {len(MANY)} 个门禁：不崩 + 该报必报 + 不许假通过）")
    if fail:
        print("[FAIL] 有门禁的契约被破坏。")
        return 1
    print("[PASS] 26 个门禁的空目录/坏项目/假通过三侧契约都成立。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
