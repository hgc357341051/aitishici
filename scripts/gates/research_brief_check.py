#!/usr/bin/env python3
"""调研简报检查 —— R01–R10（纯标准库）。

解决的问题：调研最常失效的地方不是「搜不到」，而是**分不清哪句是事实、哪句是推断**。
这份检查强制：结论带标签、来源有类型与日期、做过反证检索、产出落到决策。

用法:
    python3 research_brief_check.py --init       生成 research/brief.md 模板
    python3 research_brief_check.py              检查
    python3 research_brief_check.py -f 路径.md
    python3 research_brief_check.py --json

退出码: 0 通过 / 1 不通过 / 2 参数错误 / 3 未开展调研（没有简报文件）

为什么 3 而不是 0：小工具类项目可以不调研，但那是「不适用」，
不能显示成 PASS——否则「没做过调研」会被当成「调研通过了」。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANDS = ["research/brief.md", "docs/research/brief.md", "调研简报.md", "research-brief.md"]

TAGS = ("[FACT]", "[INFER]", "[MISSING]")
STALE_WARN, STALE_FAIL = 90, 180
PRICE_STALE = 30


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
            if cur:
                out[cur] = "\n".join(buf)
            cur, buf = m.group(1).strip(), []
        elif cur:
            buf.append(line)
    if cur:
        out[cur] = "\n".join(buf)
    return out


def parse_date(s: str):
    m = re.search(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def main(argv):
    if "--init" in argv:
        root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
        dst = root / "research" / "brief.md"
        src = HERE.parent / "research" / "brief.md"
        if dst.exists():
            print(f"{dst} 已存在，未覆盖。")
            return 0
        dst.parent.mkdir(parents=True, exist_ok=True)
        # 模板可能在三处：包内 templates/research/、项目里 scripts/research/、或与脚本同级
        cands = [src, HERE.parent / "research" / "brief.md",
                 HERE / "research" / "brief.md", HERE.parent.parent / "templates" / "research" / "brief.md"]
        tpl = next((c for c in cands if c.exists()), None)
        if not tpl:
            print("[缺少模板] 找不到 research/brief.md 模板")
            return 2
        dst.write_text(tpl.read_text("utf-8"), encoding="utf-8")
        print(f"已生成 {dst}。填空后跑：python3 scripts/gates/research_brief_check.py")
        return 0

    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    print(f"调研简报检查  root={root}")

    path = None
    data = ""
    if "-f" in argv:
        path = Path(argv[argv.index("-f") + 1])
        data = path.read_text("utf-8")
    else:
        for c in CANDS:
            if (root / c).exists():
                path = root / c
                data = path.read_text("utf-8")
                break

    if not path:
        print("\n[N/A] 没有调研简报（research/brief.md）。")
        print("      纯内部工具可以不做调研；但只要涉及竞品、付费或市场判断，就应该做。")
        print("      开始：python3 scripts/gates/research_brief_check.py --init")
        return 3

    print(f"简报：{path}")
    fails, warns = [], []
    sec = sections(data)

    # R01 模板占位是否填完（排除说明行与代码块里的示例）
    body_lines = [l for l in data.splitlines()
                  if not l.lstrip().startswith(">") and not l.lstrip().startswith("```")]
    left = sum(l.count("___") for l in body_lines)
    if left:
        fails.append(f"R01  还有 {left} 处 `___` 未填写")

    # R02 研究问题 1–3 个且是问句
    rq_block = next((v for k, v in sec.items() if "研究问题" in k), "")
    rqs = [l.strip() for l in rq_block.splitlines() if re.match(r"^-\s*RQ", l.strip())]
    if not rqs:
        fails.append("R02  没有研究问题（RQ）")
    elif len(rqs) > 3:
        warns.append(f"R02  研究问题有 {len(rqs)} 个，建议 ≤3，多了会摊薄")
    for q in rqs:
        if not q.rstrip().endswith(("？", "?")):
            fails.append(f"R02  研究问题不是问句：{q[:30]}")

    # R03/R04 结论与标签
    con_block = next((v for k, v in sec.items() if "结论" in k), "")
    items = [l.strip() for l in con_block.splitlines() if re.match(r"^\d+[.、]", l.strip())]
    if len(items) < 3:
        fails.append(f"R03  结论只有 {len(items)} 条，至少 3 条")
    for it in items:
        if not any(t in it for t in TAGS):
            fails.append(f"R04  结论缺标签（[FACT]/[INFER]/[MISSING]）：{it[:28]}")
    if "[MISSING]" not in con_block:
        warns.append("R04  一条 [MISSING] 都没有——通常意味着「不知道的部分被省略了」")

    # R05/R06/R07 来源表
    src_block = next((v for k, v in sec.items() if "来源" in k), "")
    rows = []
    for line in src_block.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or set(cells[0]) <= set("-: "):
            continue
        if cells[0] in ("#",) or "类型" in cells[0]:
            continue
        rows.append(cells)

    if len(rows) < 3:
        fails.append(f"R05  来源只有 {len(rows)} 条，至少 3 条")

    types = {r[1] for r in rows if len(r) > 1 and r[1] and "___" not in r[1]}
    if len(types) < 2:
        fails.append(f"R06  来源类型只有 {len(types)} 类（{('、'.join(types) or '无')}），事实类结论要跨 ≥2 类")

    today = date.today()
    for r in rows:
        dl = r[3] if len(r) > 3 else ""
        d = parse_date(dl)
        if not d:
            fails.append(f"R07  来源缺抓取日期：{(r[2][:26] if len(r) > 2 else '?')}")
            continue
        age = (today - d).days
        if age > STALE_FAIL:
            fails.append(f"R07  来源 {age} 天前抓取（>{STALE_FAIL}），必须重查：{r[2][:26]}")
        elif age > STALE_WARN:
            warns.append(f"R07  来源 {age} 天前抓取，结论需注明可能已变化：{r[2][:26]}")
        if re.search(r"(价格|定价|万元|元/月|融资|份额)", data) and age > PRICE_STALE:
            warns.append(f"R07  涉及价格/规模，但来源已 {age} 天（窗口 {PRICE_STALE} 天）")

    # R08 反证检索
    rv_block = next((v for k, v in sec.items() if "反证" in k), "")
    if not rv_block.strip():
        fails.append("R08  没有「反证检索」小节")
    else:
        body = re.sub(r"^[-*\s].*?：", "", rv_block, flags=re.M)
        if len(re.sub(r"\s", "", body)) < 20:
            fails.append("R08  反证检索内容过短，要写「搜了什么、搜到什么、结论是否修正」")

    # R09 三条决策
    dec_block = next((v for k, v in sec.items() if "决策" in k), "")
    for kw in ("做", "不做", "待验证"):
        if not re.search(rf"^[-*]?\s*{kw}\s*[：:]", dec_block, re.M):
            fails.append(f"R09  决策缺「{kw}」一条")

    # R10 竞品八维表无空格
    comp_block = next((v for k, v in sec.items() if "竞品" in k), "")
    if not comp_block.strip():
        warns.append("R10  没有竞品对比表")
    else:
        for line in comp_block.splitlines():
            if not line.strip().startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 3 and any(c == "" for c in cells[1:]):
                fails.append(f"R10  竞品表有空单元格（应写 [MISSING]）：{cells[0][:16]}")
                break

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)

    if "--json" in argv:
        print(json.dumps({"brief": str(path), "fail": fails, "warn": warns},
                         ensure_ascii=False, indent=2))

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。调研不标来源与日期，三周后就分不清事实和推断。")
        return 1
    print(f"[PASS] 简报合规：{len(rqs)} 个研究问题 / {len(items)} 条结论 / "
          f"{len(rows)} 条来源（{len(types)} 类）")
    if warns:
        print(f"       {len(warns)} 条建议待确认。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
