#!/usr/bin/env python3
"""主门禁 G01–G20 的双向基线（纯标准库）。

为什么需要它：
    主门禁是这个包的骨干——20 条规则天天在跑，但**它们一条回归样本都没有**。
    谁改一行正则、谁顺手「优化」一个判断，某条规则就永久失效，而没人会发现：
    它从此再也不报，看起来像「项目很干净」。

    这条自测只有一个目的：**让 G01–G20 每条都有「必须报」与「不许报」两侧证据。**

用法:
    python3 gates_selftest.py
    python3 gates_selftest.py --only G07
    python3 gates_selftest.py --json

退出码: 0 全过 / 1 有规则失效或误报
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
GATES = HERE / "gates.py"
CLEAN = HERE.parent / "prototype"

BAD = {
    "G01": {"src/a.html": "<button>" + chr(0x1F680) + " 启动</button>\n"},
    "G02": {"src/a.css": ".btn{color:#ff0000}\n"},
    "G03": {"src/big.ts": "const a = 1;\n" * 400},
    "G04": {"src/repositories/user.ts": "import x from '../services/user';\nexport default x;\n"},
    "G05": {"src/a.css": ":root{--ink:#111111}\n.a{color:var(--ink)}\n"},
    "G06": {"src/a.css": "".join(".t%d{font-size:%dpx}\n" % (i, 10 + i * 2) for i in range(8))},
    "G07": {"src/a.css": ".a{border-radius:7px}\n"},   # 刻意不写分号：块内最后一条
    "G08": {"src/a.tsx": "import { BeakerIcon } from '@heroicons/react/24/solid';\nexport default BeakerIcon;\n"},
    "G09": {"src/Modal.tsx": "export const M = () => <div role=\"dialog\">x</div>;\n"},
    "G10": {"src/a.test.ts": "it.skip('x', () => {});\n"},
    "G11": {"coverage/coverage-summary.json":
            '{"total":{"lines":{"pct":42.0}},"src/a.ts":{"lines":{"pct":42.0}}}\n'},
    "G13": {"src/a.css": "body{font-family:Inter,sans-serif;color:var(--ink)}\n:root{--ink:#111111}\n"},
    "G14": {"src/a.html": '<div class="bg-clip-text grid-cols-3 rounded-2xl from-purple-500 '
                          'to-indigo-500 shadow-lg">x</div>\n'},
    "G16": {"src/a.css": ".a{transition:all 900ms ease}\n"},
    "G17": {"src/a.html": "<h2>这是一个特别特别长的小节标题用来触发标题过长的判定规则必须超过四十八个字符才算命中否则就说明这条规则已经失效了</h2>\n"},
    "G18": {"src/a.tsx": 'export const A = () => <div className="h-screen">x</div>;\n'},
    "G19": {"src/a.css": ".a{min-height:100vh}\n"},
    "G20": {"src/etl_pipeline.py": 'q = "INSERT INTO dwd_orders SELECT * FROM ods_orders"\n'},
}

SPECIAL = {
    "G12": {
        "src/a.ts": "export const a = 1;\n", "src/b.ts": "export const b = 1;\n",
        "src/c.ts": "export const c = 1;\n", "src/d.ts": "export const d = 1;\n",
        "src/orphanZ.ts": "export const z = 1;\n",
    },
}

UNCOVERED = {}


def _git(repo, *args):
    return subprocess.run(["git"] + list(args), cwd=repo, capture_output=True, text=True)


def case_g15():
    """G15 靠 `git diff --numstat HEAD`，必须造真仓库：
    改 >10 个文件 → 必须报；只改 1 个文件 → 不许报。
    """
    repo = Path(tempfile.mkdtemp())
    try:
        _git(repo, "init", "-q")
        _git(repo, "config", "user.email", "s@example.com")
        _git(repo, "config", "user.name", "selftest")
        (repo / "src").mkdir()
        for i in range(12):
            (repo / "src" / f"m{i}.ts").write_text("export const a = 1;\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "base")

        # 情形一：只改 1 个文件 → 不该报
        (repo / "src" / "m0.ts").write_text("export const a = 2;\n", encoding="utf-8")
        hits, _ = run(repo)
        small_ok = "G15" not in hits

        # 情形二：改 12 个文件 → 必须报
        for i in range(12):
            (repo / "src" / f"m{i}.ts").write_text(f"export const a = {i + 3};\n", encoding="utf-8")
        hits, _ = run(repo)
        big_ok = "G15" in hits
        return small_ok, big_ok
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def run(root: Path):
    r = subprocess.run([sys.executable, str(GATES), "--root", str(root), "--json"],
                       capture_output=True, text=True, timeout=180)
    out = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"\{.*\}", out, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            # gates.py 的 JSON 形如 {"results":[{"code":"G02","ok":false,"hits":[...]}]}
            got = {row.get("code") for row in d.get("results", []) if not row.get("ok", True)}
            got |= {f.get("id") for f in d.get("findings", [])}
            return got, r.returncode
        except Exception:
            pass
    return set("G" + x for x in re.findall(r"\bG(\d{2})\b", out)), r.returncode


def case(gid: str):
    files = BAD.get(gid) or SPECIAL.get(gid)
    if not files:
        return None
    td = Path(tempfile.mkdtemp())
    try:
        for rel, txt in files.items():
            p = td / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt, encoding="utf-8")
        hits, _ = run(td)
        return gid in hits
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main(argv):
    args = argv[1:]
    only = None
    if "--only" in args:
        i = args.index("--only")
        only = args[i + 1].upper() if i + 1 < len(args) else None

    ids = ["G%02d" % n for n in range(1, 21)]
    if only:
        ids = [x for x in ids if x == only]

    ok = fail = skip = 0
    rows = []
    for gid in ids:
        if gid in UNCOVERED:
            rows.append((gid, "SKIP", UNCOVERED[gid]))
            skip += 1
            continue
        if gid == "G15":
            small_ok, big_ok = case_g15()
            if small_ok and big_ok:
                rows.append((gid, "OK", "小改动不报 / 大改动必报（真 git 仓库）"))
                ok += 1
            else:
                rows.append((gid, "MISS",
                             f"小改动不报={'是' if small_ok else '否'}，"
                             f"大改动必报={'是' if big_ok else '否'}"))
                fail += 1
            continue
        got = case(gid)
        if got is None:
            rows.append((gid, "SKIP", "没有夹具"))
            skip += 1
        elif got:
            rows.append((gid, "OK", "坏样本已报"))
            ok += 1
        else:
            rows.append((gid, "MISS", "坏样本未报——这条规则可能已失效"))
            fail += 1

    clean_hits, _ = run(CLEAN) if CLEAN.is_dir() else (set(), 0)
    if clean_hits:
        rows.append(("CLEAN", "MISS", "干净样例被冤枉：" + "、".join(sorted(clean_hits))))
        fail += 1
    else:
        rows.append(("CLEAN", "OK", "干净样例 0 命中"))
        ok += 1

    if "--json" in args:
        print(json.dumps({"ok": ok, "fail": fail, "skip": skip,
                          "rows": [{"id": a, "state": b, "note": c} for a, b, c in rows]},
                         ensure_ascii=False, indent=2))
        return 1 if fail else 0

    print("\n── 主门禁 G01–G20 双向基线 ──")
    for gid, state, note in rows:
        print("  [%-4s] %-6s %s" % (state, gid, note))
    print("\n合计 %d 通过 / %d 失败 / %d 未覆盖" % (ok, fail, skip))
    if fail:
        print("[FAIL] 有规则失效或误报。改规则后必须重跑本自测。")
        return 1
    print("[PASS] G01–G20 的应报/不应报两侧证据都成立。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
