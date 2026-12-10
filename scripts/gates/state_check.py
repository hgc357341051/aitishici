#!/usr/bin/env python3
"""项目状态检查 —— ST01–ST06（纯标准库）。

解决的问题：用户第二天回来说「继续」，团队完全不记得昨天做到哪。
`PROJECT_STATE.md` 是唯一的续接依据，所以它必须结构完整、可执行。

用法:
    python3 state_check.py
    python3 state_check.py --root <项目目录>

退出码: 0 通过 / 1 不通过 / 2 参数错误 / 3 项目还没开始（无代码且无状态文件）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CANDS = ["PROJECT_STATE.md", ".project/PROJECT_STATE.md", "docs/PROJECT_STATE.md"]
CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".vue", ".py", ".go", ".java", ".html", ".sql"}
SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor", ".visual"}
PHASES = ("Phase 0", "Phase 1", "Phase 2", "Phase 3", "Phase 4", "Phase 5")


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


def sections(text: str) -> dict[str, str]:
    out, cur, buf = {}, None, []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+)$", line)
        if m:
            if cur is not None:
                out[cur] = "\n".join(buf)
            cur, buf = m.group(1).strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out[cur] = "\n".join(buf)
    return out


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    print(f"项目状态检查  root={root}")

    path = next((root / c for c in CANDS if (root / c).exists()), None)
    has_code = any(
        p.suffix in CODE_EXT and not (SKIP & set(p.parts))
        for p in root.rglob("*") if p.is_file()
    )

    if not path:
        if not has_code:
            print("\n[N/A] 还没有代码，也没有 PROJECT_STATE.md —— 项目尚未开始。")
            return 3
        print("\n[FAIL] ST01  已有代码但缺 `PROJECT_STATE.md`")
        print("       后果：用户下次回来说「继续」，团队会从头再问一遍。")
        print("       模板：python3 scripts/gates/state_check.py --init")
        return 1

    text = path.read_text("utf-8", errors="ignore")
    sec = sections(text)
    fails, warns = [], []

    # ST02 五段齐全
    need = {
        "目标": "目标与阶段",
        "已完成": "已完成",
        "进行中": "进行中",
        "待决策": "待决策",
        "下一步": "下一步",
    }
    for label, key in need.items():
        if not any(key in k for k in sec):
            fails.append(f"ST02  缺「{key}」小节")

    # ST03 阶段合法
    stage_block = next((v for k, v in sec.items() if "目标" in k), "")
    stage = next((p for p in PHASES if p in stage_block), None)
    if not stage:
        fails.append("ST03  没有写当前阶段（Phase 0–5）")

    # ST04 下一步 1–3 条
    nxt = next((v for k, v in sec.items() if "下一步" in k), "")
    items = [l for l in nxt.splitlines() if re.match(r"^\s*(\d+[\.\)]|-\s)", l)]
    if len(items) == 0:
        fails.append("ST04  「下一步」为空")
    elif len(items) > 3:
        warns.append(f"ST04  「下一步」有 {len(items)} 条，建议 ≤3（多了等于没有优先级）")

    # ST05 待决策每条带推荐
    todo = next((v for k, v in sec.items() if "待决策" in k), "")
    rows = [l for l in todo.splitlines() if l.strip().startswith("|") and "---" not in l]
    data_rows = [r for r in rows if not re.search(r"问题\s*\|", r)]  # 去掉表头
    if data_rows:
        no_rec = [r for r in data_rows if not r.rstrip().rstrip("|").split("|")[-1].strip()]
        if no_rec:
            warns.append(f"ST05  {len(no_rec)} 条待决策没有填「推荐」——用户无法拍板")

    # ST06 已完成必须是路径
    done = next((v for k, v in sec.items() if "已完成" in k), "")
    done_lines = [l for l in done.splitlines() if l.strip().startswith(("-", "*"))]
    if done_lines and not any(("`" in l) or ("/" in l) for l in done_lines):
        warns.append("ST06  「已完成」没写产物路径（只写「做完了」无法核对）")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。状态文件不完整，下次会话会断片。")
        return 1
    print(f"[PASS] 状态可续接（{stage}）。" + (f" {len(warns)} 条建议。" if warns else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
