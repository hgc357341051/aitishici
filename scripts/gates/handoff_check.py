#!/usr/bin/env python3
"""交接物完整性检查 —— HF01–HF12（纯标准库）。

真团队靠交接物互相约束：上游没交齐，下游不许开工。
这个脚本按阶段检查「该有的交接物是否在、是否含必含字段」。

用法:
    python3 handoff_check.py --phase 1
    python3 handoff_check.py --phase 3 --root <项目目录>
    python3 handoff_check.py --all          # 全阶段检查（适合交付前）

退出码: 0 通过 / 1 不通过 / 2 参数错误 / 3 该阶段无必查项
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# (阶段, 文件名候选, 必含关键词, 说明)
REQUIRED = {
    1: [
        (["PRD.md"], ["问题", "非目标", "验收"], "PRD 六段"),
        (["opportunity-tree.md", "discovery/opportunity-tree.md"], ["机会", "方案"], "机会树"),
        (["ARCH.md"], ["约束", "方案"], "架构约束与对比"),
        (["SPEC.md"], ["必做", "证据"], "技术规格"),
    ],
    2: [
        (["DESIGN.md"], ["信息架构", "流程"], "设计说明"),
        (["tokens.json"], [], "设计 token"),
    ],
    3: [
        (["API.md"], ["端点", "错误"], "接口契约"),
    ],
    4: [
        (["TEST-STRATEGY.md"], ["不测", "风险"], "测试策略（含不测什么）"),
        (["QA-REPORT.md", "QA报告.md"], ["P0", "结论"], "质量报告"),
    ],
    5: [
        (["SLO.md"], ["SLI", "SLO"], "SLO 定义"),
        (["DELIVERY.md"], ["回滚", "怎么打开"], "交付说明"),
        (["PROJECT_STATE.md"], ["下一步"], "项目状态"),
    ],
}
RUNBOOK = "runbooks"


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


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)

    if "--all" in argv:
        phases = sorted(REQUIRED)
    elif "--phase" in argv:
        try:
            phases = [int(argv[argv.index("--phase") + 1])]
        except (IndexError, ValueError):
            print("--phase 需要 1–5")
            return 2
    else:
        print("用法：--phase <1-5> 或 --all")
        return 2

    print(f"交接物检查  root={root}  阶段={phases}\n")
    fails, warns = [], []
    checked = 0

    for ph in phases:
        items = REQUIRED.get(ph, [])
        if not items:
            continue
        print(f"— Phase {ph} —")
        for cands, keys, label in items:
            checked += 1
            path = next((root / c for c in cands if (root / c).exists()), None)
            if not path:
                fails.append(f"HF{ph}0{len(fails) % 9 + 1}  缺 {label}（{' 或 '.join(cands)}）")
                print(f"  [缺]  {label}")
                continue
            text = path.read_text("utf-8", errors="ignore")
            missing = [k for k in keys if k not in text]
            if missing:
                fails.append(f"HF{ph}0{len(fails) % 9 + 1}  {path.name} 缺关键内容：{'、'.join(missing)}")
                print(f"  [缺字段] {label} → 少 {'、'.join(missing)}")
            else:
                print(f"  [OK]  {label}")

        # Phase 5 额外要求 runbooks 目录至少 1 个文件
        if ph == 5:
            rb = root / RUNBOOK
            if not rb.is_dir() or not any(rb.glob("*.md")):
                warns.append("HF50  没有 runbooks/*.md —— 出事时没人知道怎么止血")
                print("  [建议] runbooks/ 为空")
        print()

    if checked == 0:
        print("[N/A] 该阶段没有必查交接物")
        return 3

    if fails:
        print(f"[FAIL] {len(fails)} 项缺失。上游没交齐，下游不得开工。")
        return 1
    print(f"[PASS] Phase {'/'.join(map(str, phases))} 交接物齐全。")
    if warns:
        print("       " + "；".join(warns))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
