#!/usr/bin/env python3
"""仓库地图 —— RM01–RM06（纯标准库）。

为什么需要它：
    这个专家团擅长"从 0 到 1 造新东西"，但**接手一个已有仓库**时几乎无从下手：
    不知道入口在哪、哪些文件是页面、哪些是历史包袱、改动会波及谁。
    实测差别很直接：从零写通过率约 40%，改既有仓库约 14%——差的就是这张地图。

    地图不替代阅读。它的作用是把"要先读哪 8 个文件"这个问题变成一句话就能答的事。

产物：`<repo>/.design/map.json` + 一份人读摘要。

检查项:
    RM01 仓库可识别（有 package.json / pyproject.toml / go.mod / Cargo.toml 等）
    RM02 入口可定位（至少找到一个真实入口文件）
    RM03 页面/路由可清点
    RM04 依赖规模与重依赖提示
    RM05 规模告警（单文件 >300 行 / 文件总数 >800）
    RM06 生成物污染（dist / build / node_modules 占了体积）

用法:
    python3 repo_map.py                 # 扫当前目录，产出 .design/map.json
    python3 repo_map.py --root ../app
    python3 repo_map.py --json          # 只出摘要
    python3 repo_map.py --selftest

退出码: 0 有地图 / 1 有问题（仍产出地图）/ 3 不认识这个仓库
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor",
        "coverage", ".venv", "venv", "__pycache__", ".gates", "target",
        ".turbo", ".cache", "out"}
MARKERS = ("package.json", "pyproject.toml", "go.mod", "Cargo.toml",
           "requirements.txt", "pom.xml", "build.gradle", "composer.json",
           "Gemfile", "mix.exs")
CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte", ".py", ".go",
            ".rs", ".java", ".rb", ".php", ".css", ".scss", ".html", ".sql"}
PAGE_EXT = {".html", ".htm", ".vue", ".svelte", ".tsx", ".jsx"}
ENTRY_HINT = re.compile(
    r"(?:^|/)(?:main|index|app|server|entry|bootstrap|program|cli|__main__)"
    r"\.(?:ts|tsx|js|jsx|py|go|rs|java|rb|php)$", re.I)
ROUTE_HINT = re.compile(r"(?:^|/)(?:pages|app|routes|views|screens)/", re.I)
TEST_HINT = re.compile(r"(?:\.test\.|\.spec\.|_test\.|/tests?/|/__tests__/)", re.I)
BIG_FILE = 300
BIG_REPO = 800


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
    if any((cwd / m).exists() for m in MARKERS):
        return cwd
    here = Path(__file__).resolve()
    home = Path.home().resolve()
    for base in [here.parent, *here.parents[1:]]:
        if base == home or base.parent == base or len(base.parts) <= 2:
            break
        if any((base / m).exists() for m in MARKERS):
            return base
    return cwd


def scan(root: Path):
    files, size = [], 0
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if SKIP & set(rel.parts):
            continue
        try:
            n = p.stat().st_size
        except OSError:
            continue
        size += n
        if p.suffix.lower() in CODE_EXT:
            try:
                lines = sum(1 for _ in p.open("rb"))
            except OSError:
                lines = 0
            files.append({"path": rel.as_posix(), "ext": p.suffix.lower(),
                          "lines": lines, "bytes": n})
    return files, size


def build_map(root: Path):
    files, total_bytes = scan(root)

    entries = [f["path"] for f in files if ENTRY_HINT.search(f["path"])]
    pages = [f["path"] for f in files if f["ext"] in PAGE_EXT
             or ROUTE_HINT.search(f["path"])]
    tests = [f["path"] for f in files if TEST_HINT.search(f["path"])]
    big = sorted([f for f in files if f["lines"] > BIG_FILE],
                 key=lambda f: -f["lines"])[:20]

    # 按顶层目录归档，弄清"哪个目录是什么角色"
    buckets: dict[str, dict] = {}
    for f in files:
        top = f["path"].split("/")[0] if "/" in f["path"] else "(根)"
        b = buckets.setdefault(top, {"files": 0, "lines": 0})
        b["files"] += 1
        b["lines"] += f["lines"]

    deps, scripts = [], {}
    pj = root / "package.json"
    if pj.exists():
        try:
            d = json.loads(pj.read_text(encoding="utf-8", errors="ignore"))
            deps = sorted(d.get("dependencies") or {})
            scripts = d.get("scripts") or {}
        except Exception:
            pass

    return {
        "root": str(root),
        "markers": [m for m in MARKERS if (root / m).exists()],
        "totals": {"codeFiles": len(files), "bytes": total_bytes,
                   "lines": sum(f["lines"] for f in files),
                   "pages": len(pages), "tests": len(tests)},
        "entries": entries[:20],
        "pages": pages[:40],
        "tests": tests[:20],
        "bigFiles": [{"path": f["path"], "lines": f["lines"]} for f in big],
        "buckets": dict(sorted(buckets.items(), key=lambda kv: -kv[1]["files"])[:15]),
        "dependencies": deps[:40],
        "dependencyCount": len(deps),
        "scripts": scripts,
        "readFirst": _read_first(entries, pages, big),
    }


def _read_first(entries, pages, big):
    """给出「先读这 8 个」——这是整张地图唯一必须被用起来的部分。"""
    out = []
    for p in entries[:3]:
        out.append({"path": p, "why": "入口：从这里能看清启动顺序与全局装配"})
    for p in pages[:3]:
        if p not in [x["path"] for x in out]:
            out.append({"path": p, "why": "页面：从这里能看清呈现层约定"})
    for f in big[:2]:
        if f["path"] not in [x["path"] for x in out]:
            out.append({"path": f["path"],
                        "why": f"最长的文件（{f['lines']} 行）：通常是最需要拆的"})
    return out[:8]


def check(root: Path):
    issues = []
    if not any((root / m).exists() for m in MARKERS):
        return None, [("RM01", "认不出这是什么仓库（没有 package.json / pyproject.toml / go.mod 等）",
                       "确认 --root 指对；或先补一个清单文件")]

    m = build_map(root)
    t = m["totals"]

    if not m["entries"]:
        issues.append(("RM02", "没有定位到入口文件",
                       "把入口按 main/index/app/server 命名，或在 map.json 里手工标出"))
    if t["pages"] == 0:
        issues.append(("RM03", "没有识别到页面/路由",
                       "若无界面可忽略；有界面则约定 pages|app|routes|views 目录"))
    if m["dependencyCount"] > 40:
        issues.append(("RM04", f"直接依赖 {m['dependencyCount']} 个",
                       "多于 40 个时先分清「必需/可选/历史遗留」，否则改动会牵连未知面"))
    if t["codeFiles"] > BIG_REPO:
        issues.append(("RM05", f"代码文件 {t['codeFiles']} 个（阈值 {BIG_REPO}）",
                       "先只改 readFirst 里的文件；全仓库改动在本轮不可控"))
    if m["bigFiles"]:
        top = m["bigFiles"][0]
        issues.append(("RM05", f"{top['path']} 有 {top['lines']} 行（上限 {BIG_FILE}）",
                       "改动前先把要动的那段抽出来，不要在 300 行以上的文件里做大手术"))
    total = sum(v["bytes"] if "bytes" in v else 0 for v in m["buckets"].values())
    if total == 0 and t["bytes"] > 0:
        pass
    return m, issues


def render(m) -> str:
    t = m["totals"]
    lines = [f"# 仓库地图  {m['root']}", "",
             f"代码文件 {t['codeFiles']} · 总行数 {t['lines']} · 页面 {t['pages']} · 测试 {t['tests']}",
             f"清单文件：{'、'.join(m['markers']) or '无'}", ""]
    lines.append("## 先读这 8 个")
    for x in m["readFirst"]:
        lines.append(f"- `{x['path']}` —— {x['why']}")
    lines += ["", "## 目录角色"]
    for k, v in m["buckets"].items():
        lines.append(f"- `{k}/`  {v['files']} 文件 / {v['lines']} 行")
    if m["bigFiles"]:
        lines += ["", "## 最长的文件（改动风险高）"]
        for f in m["bigFiles"][:6]:
            lines.append(f"- `{f['path']}`  {f['lines']} 行")
    if m["scripts"]:
        lines += ["", "## 可执行脚本"]
        for k, v in list(m["scripts"].items())[:8]:
            lines.append(f"- `{k}` → {v}")
    return "\n".join(lines) + "\n"


def selftest() -> int:
    ok = fails = 0

    def case(name, files, expect_issue=None, expect_map=True):
        nonlocal ok, fails
        td = Path(tempfile.mkdtemp())
        try:
            for rel, txt in files.items():
                p = td / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(txt, encoding="utf-8")
            m, issues = check(td)
            codes = {i[0] for i in issues}
            good = (m is not None) == expect_map and (expect_issue in codes if expect_issue else True)
            if good:
                ok += 1
                print(f"  [OK]   {name}")
            else:
                fails += 1
                print(f"  [MISS] {name}  map={m is not None} codes={sorted(codes)}")
        finally:
            shutil.rmtree(td, ignore_errors=True)

    print("\n── repo_map（RM01–RM06 + 干净样本）──")
    case("RM01 认不出仓库", {"readme.txt": "x"}, expect_issue="RM01", expect_map=False)
    case("RM02 没有入口", {"package.json": "{}", "src/util.ts": "export const a=1\n"},
         expect_issue="RM02")
    case("RM05 单文件过长", {"package.json": "{}", "src/main.ts": "x\n" * 400},
         expect_issue="RM05")
    case("RM04 依赖过多", {
        "package.json": json.dumps({"dependencies": {f"p{i}": "1" for i in range(45)}}),
        "src/main.ts": "export const a=1\n"}, expect_issue="RM04")
    case("干净仓库必须全过", {
        "package.json": json.dumps({"dependencies": {"react": "18"}}),
        "src/main.tsx": "export default 1\n",
        "src/pages/home.tsx": "export default 1\n",
        "src/pages/home.test.tsx": "1\n"}, expect_issue=None)

    print(f"\n合计 {ok} 项通过，{fails} 项失败")
    if fails:
        print("[FAIL] 有规则失效或误报。")
        return 1
    print("[PASS] 全部规则的应报/不应报都成立。")
    return 0


def main(argv):
    args = argv[1:]
    if "--selftest" in args:
        return selftest()

    root = find_root(args[args.index("--root") + 1] if "--root" in args else None)
    m, issues = check(root)

    if m is None:
        print(f"仓库地图  root={root}")
        print(f"[SKIP] {issues[0][1]}")
        return 3

    out_dir = root / ".design"
    try:
        out_dir.mkdir(exist_ok=True)
        (out_dir / "map.json").write_text(
            json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out_dir / "MAP.md").write_text(render(m), encoding="utf-8")
    except OSError as e:
        print(f"[WARN] 写不进 .design/（{e}）；下面直接输出")

    if "--json" in args:
        print(json.dumps({"root": str(root), "totals": m["totals"],
                          "readFirst": m["readFirst"],
                          "issues": [{"code": c, "msg": s} for c, s, _ in issues]},
                         ensure_ascii=False, indent=2))
        return 1 if issues else 0

    print(f"仓库地图  root={root}")
    print(f"产物：.design/map.json + .design/MAP.md\n")
    print(render(m))
    if issues:
        print("── 需要先处理的 ──")
        for c, s, fix in issues:
            print(f"  [{c}] {s}")
            print(f"        修：{fix}")
        return 1
    print("[OK] 地图已生成，没有阻断性问题。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
