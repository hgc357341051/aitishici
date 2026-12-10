#!/usr/bin/env python3
"""团队行为评测校验 —— 评测记录必须带证据，未测不许标通过。

为什么要有它：
    产物门禁验的是"做出来的东西对不对"；团队行为验的是"有没有按规则行事"。
    后者最容易写成"我都测过了"而没有证据。这个检查就是堵这句话。

用法:
    python3 team_eval_check.py [eval记录文件]
    默认找 _digest/team-evals-*.md 或 TEAM-EVALS.md
退出码: 0 通过 / 1 不通过 / 3 还没有评测记录
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CANDS = ["TEAM-EVALS.md", "team-evals.md"]


def main(argv):
    explicit = argv[1] if len(argv) > 1 else None
    if explicit:
        path = Path(explicit)
    else:
        hits = sorted(Path.cwd().glob("_digest/team-evals-*.md")) + \
            [Path.cwd() / c for c in CANDS if (Path.cwd() / c).exists()]
        if not hits:
            print("[N/A] 还没有团队行为评测记录（见 references/00-harness/team-evals.md）")
            return 3
        path = hits[-1]
    if not path.exists():
        print(f"[N/A] 文件不存在：{path}")
        return 3

    text = path.read_text("utf-8", errors="ignore")
    fails, warns = [], []

    # EV01 至少有一条场景记录
    if not re.search(r"(?m)^\s*场景", text) and "场景：" not in text:
        fails.append("EV01  没有任何场景记录")

    # EV02 每条都要有证据
    for m in re.finditer(r"场景[：:]\s*[^\n]+\n(.*?)(?=\n\s*场景[：:]|\Z)", text, re.S):
        block = m.group(1)
        if not re.search(r"证据", block):
            fails.append("EV02  有场景没有「证据」——说测过了不算")

    # EV03 未测不许标通过
    if re.search(r"未测", text) and re.search(r"(?i)通过率|通过率.*\d+%", text):
        warns.append("EV03  有未测场景：通过率里必须扣除，不能算进已通过")

    # EV04 失败必须有改动
    if re.search(r"判定[：:]\s*(失败|不通过)", text) and not re.search(r"(改|根因)", text):
        fails.append("EV04  有失败场景但没写根因或改动")

    # EV05 至少一个"最可能失败"的场景被测
    if not re.search(r"(最可能|高风险|故意|对抗)", text):
        warns.append("EV05  只测了顺利场景——每次至少挑一个最可能失败的")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。评测没有证据就等于没测。")
        return 1
    print("[PASS] 评测记录完整：有场景、有证据、失败有改动。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
