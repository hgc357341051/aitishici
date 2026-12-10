#!/usr/bin/env python3
"""评审替代覆盖率 —— 检查"谁来代替人类 review"这件事到底覆盖了多少。

背景：2026 年多项研究显示人类 review 对 AI 代码的漏检率约 30%，
且只有约 14% 的 review 评论与功能缺陷有关。所以"替代 review"不是要不要做，
是**替代到多少、哪里替代不了必须说清**。

本工具按风险域 × 五类证据，算出一个可核对的覆盖率。

用法:
    python3 review_coverage.py                报告
    python3 review_coverage.py --init         生成 evidence/ 模板
    python3 review_coverage.py --json         机器可读
    python3 review_coverage.py --strict       任一门类缺失即失败（默认只卡 P0）

退出码: 0 达标 / 1 有 P0 域覆盖不足 / 2 参数错误
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SRC_DIRS = ["src", "app", "pages", "components", "lib", "server", "api", "services", "packages"]
SKIP = {"node_modules", ".git", "dist", "build", ".next", ".gates", "coverage", "vendor"}
EXTS = {".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte", ".py", ".go", ".java", ".php", ".rb"}

AREAS = {
    "auth":     {"pat": r"(auth|login|session|permission|rbac|guard|acl|role)", "p0": True,
                 "label": "认证与权限"},
    "payment":  {"pat": r"(payment|order|refund|billing|checkout|invoice|subscribe)", "p0": True,
                 "label": "支付与订单"},
    "data":     {"pat": r"(migration|schema|repository|repositories|dao|entity)", "p0": True,
                 "label": "数据与迁移"},
    "contract": {"pat": r"(routes?|handlers?|openapi|controllers?|api)", "p0": False,
                 "label": "对外契约"},
    "upload":   {"pat": r"(upload|attachment|storage|file)", "p0": False,
                 "label": "文件上传"},
    "ai":       {"pat": r"(llm|prompt|embedding|rag|agent)", "p0": False,
                 "label": "AI 调用"},
}

LENSES = ["gate", "test", "qa", "user"]
LENS_LABEL = {"gate": "门禁", "test": "测试", "qa": "对抗审查", "user": "用户确认"}


def src_files(root: Path):
    bases = [root / d for d in SRC_DIRS if (root / d).is_dir()] or [root]
    out = []
    for b in bases:
        for p in b.rglob("*"):
            if p.is_file() and p.suffix in EXTS and not any(x in SKIP for x in p.parts):
                out.append(p)
    return sorted(set(out))


def detect_areas(root: Path):
    files = src_files(root)
    found = {}
    for key, meta in AREAS.items():
        pat = re.compile(meta["pat"], re.I)
        hit = [p for p in files if pat.search(str(p.relative_to(root)))]
        if hit:
            found[key] = {"meta": meta, "files": hit}
    return found, files


def check_gate(root: Path):
    """门禁证据：.gates/checkpoints 里有快照，且最近一次全绿。"""
    ck = root / ".gates" / "checkpoints"
    if not ck.is_dir():
        return False, "无门禁快照（先跑 checkpoint.py save）"
    snaps = sorted(ck.glob("*.json"))
    if not snaps:
        return False, "门禁快照为空"
    try:
        latest = json.loads(snaps[-1].read_text("utf-8"))
        checks = latest.get("checks", [])
        bad = [c["name"] for c in checks if not c.get("ok")]
        if bad:
            return False, f"最近快照未全绿：{', '.join(bad)}"
        return True, f"{len(checks)} 项全绿"
    except Exception:
        return False, "快照无法解析"


def check_test(root: Path, area_key: str, files):
    """测试证据：存在引用该域的测试文件，且断言数 ≥3。"""
    pat = re.compile(AREAS[area_key]["pat"], re.I)
    test_files = [p for p in root.rglob("*")
                  if p.is_file() and re.search(r"(test|spec)", p.name, re.I)
                  and p.suffix in EXTS and not any(x in SKIP for x in p.parts)]
    if not test_files:
        return False, "无测试文件"
    hits = 0
    asserts = 0
    for p in test_files:
        try:
            t = p.read_text("utf-8", errors="ignore")
        except Exception:
            continue
        if pat.search(t) or pat.search(p.name):
            hits += 1
            asserts += len(re.findall(r"\b(expect|assert|should)\b", t))
    if not hits:
        return False, "无针对该域的测试"
    if asserts < 3:
        return False, f"{hits} 个测试文件但断言仅 {asserts} 处"
    return True, f"{hits} 个测试文件 / {asserts} 处断言"


def check_md(root: Path, name: str, need: str):
    f = root / "evidence" / name
    if not f.exists():
        return False, "缺 evidence/" + name
    t = f.read_text("utf-8", errors="ignore")
    if need not in t:
        return False, f"{name} 缺『{need}』"
    if re.search(r"待补|TODO|待填", t):
        return False, f"{name} 仍有待补项"
    return True, f"{name} 已填"


def evaluate(root: Path, strict=False):
    found, files = detect_areas(root)
    rows = []
    for key, info in sorted(found.items(), key=lambda kv: (not kv[1]["meta"]["p0"], kv[0])):
        results = {}
        results["gate"] = check_gate(root)
        results["test"] = check_test(root, key, files)
        results["qa"] = check_md(root, f"qa-{key}.md", "结论")
        results["user"] = check_md(root, f"acceptance-{key}.md", "确认")
        passed = sum(1 for l in LENSES if results[l][0])
        rows.append({
            "area": key, "label": info["meta"]["label"], "p0": info["meta"]["p0"],
            "files": len(info["files"]), "lenses": results,
            "score": passed, "total": len(LENSES),
            "pct": round(passed * 100 / len(LENSES)),
        })
    return rows


def report(rows, strict=False, allow_none=False):
    if not rows:
        print("未检测到风险域。")
        print()
        print("[无法评估] 这不等于「没有风险」，可能是：")
        print("  - 确实没有认证/支付/数据写入等功能（简单工具）")
        print("  - 或文件命名不像这几个域，导致漏检")
        print()
        # 纯静态页（无后端、无登录/支付/写数据）判「不适用」，而不是逼人放行
        backend_ext = {".py", ".go", ".java", ".rb", ".php", ".sql"}
        skip = {"node_modules", ".git", "dist", "build", "__pycache__"}
        base = Path.cwd()
        has_backend = any(p.suffix in backend_ext for p in base.rglob("*")
                          if p.is_file() and not (skip & set(p.parts)))
        risky = False
        for f in list(base.rglob("*.html")) + list(base.rglob("*.js")):
            if skip & set(f.parts):
                continue
            t = f.read_text("utf-8", errors="ignore").lower()
            if any(k in t for k in ("fetch(", "/api/", "login", "password", "checkout", "payment")):
                risky = True
                break
        if not has_backend and not risky:
            print("  → 本项目是纯静态页（无后端、无登录/支付/写数据），风险域检查不适用。")
            return 3
        print("请人工确认属于哪种。确认无风险后加 --allow-none 放行。")
        return 0 if allow_none else 1
    print("评审替代覆盖率　（每域 4 类证据：门禁 / 测试 / 对抗审查 / 用户确认）\n")
    head = f"{'风险域':<12}{'P0':<4}{'文件':<6}" + "".join(f"{LENS_LABEL[l]:<8}" for l in LENSES) + "覆盖"
    print(head)
    print("-" * (len(head) + 6))
    for r in rows:
        cells = "".join(("  ✔   " if r["lenses"][l][0] else "  ✘   ") + "  " for l in LENSES)
        flag = "★" if r["p0"] else ""
        print(f"{r['label']:<12}{flag:<4}{r['files']:<6}{cells}{r['pct']}%")
    total = round(sum(r["score"] for r in rows) * 100 / (len(rows) * len(LENSES)))
    print(f"\n总覆盖 {total}%（{sum(r['score'] for r in rows)}/{len(rows) * len(LENSES)} 项证据）")

    gaps = [r for r in rows if r["pct"] < 100]
    if gaps:
        print("\n缺口：")
        for r in gaps:
            miss = [LENS_LABEL[l] for l in LENSES if not r["lenses"][l][0]]
            detail = "；".join(f"{LENS_LABEL[l]}={r['lenses'][l][1]}" for l in LENSES if not r["lenses"][l][0])
            print(f"  - {r['label']}（{r['pct']}%）：缺 {', '.join(miss)}")
            print(f"      {detail}")

    p0_bad = [r for r in rows if r["p0"] and r["pct"] < 50]
    if p0_bad:
        print("\n[FAIL] P0 风险域覆盖不足 50%：" + "、".join(r["label"] for r in p0_bad))
        print("  这些域漏检一次就是资损/越权/数据事故。补齐证据后再交付。")
        return 1
    if strict and gaps:
        print("\n[FAIL] --strict：存在未覆盖 100% 的域。")
        return 1

    print("\n提醒：覆盖率衡量的是『证据是否在场』，不是『代码是否真的对』。")
    print("业务规则的对错仍只能由用户确认——这一项不可替代。")
    return 0


TEMPLATE = """# {label} · 对抗审查记录

> 由谁审：QA（必须与写实现的角色不同）
> 审查方式：按九类失效出题，逐条给结论

## 检查项

- [ ] 越权：换一个账号打开同一条记录的链接，是否 404/403
- [ ] 并发：同一资源两个请求同时提交，是否只生效一次
- [ ] 失败路径：依赖服务挂了，接口返回什么、数据是否还在
- [ ] 边界：空 / 0 / 超大 / 超长字符串
- [ ] 静默吞异常：注入一个失败，是否有日志与错误返回

## 结论

结论：待补

## 证据

- 测试用例：
- 运行输出：
- 截图/日志路径：
"""


def init_templates(root: Path):
    found, _ = detect_areas(root)
    ev = root / "evidence"
    if not ev.is_dir():
        ev.mkdir(parents=True, exist_ok=True)
    n = 0
    for key, info in found.items():
        qa = ev / f"qa-{key}.md"
        if not qa.exists():
            qa.write_text(TEMPLATE.format(label=info["meta"]["label"]), "utf-8")
            n += 1
        acc = ev / f"acceptance-{key}.md"
        if not acc.exists():
            acc.write_text(
                f"# {info['meta']['label']} · 用户确认\n\n"
                "> 由用户本人确认，不能用『应该没问题』代替\n\n"
                "## 我确认的是\n\n"
                "- [ ] 我按说明书走通了这个功能\n"
                "- [ ] 我看到了失败时的表现，且能接受\n"
                "- [ ] 业务规则符合我的预期（这一项只有我能判）\n\n"
                "## 确认人 / 日期\n\n姓名：\n日期：\n\n## 我不确定的地方\n\n待补\n",
                "utf-8")
            n += 1
    print(f"已生成 {n} 个证据模板到 evidence/")
    print("填完后重跑本工具，覆盖率会上升。")
    return 0


def main(argv):
    root = Path.cwd()
    if "--root" in argv:
        i = argv.index("--root")
        root = Path(argv[i + 1]).resolve()
    if "--init" in argv:
        return init_templates(root)
    rows = evaluate(root, "--strict" in argv)
    if "--json" in argv:
        print(json.dumps({"root": str(root), "rows": rows,
                          "total": round(sum(r["score"] for r in rows) * 100 / max(len(rows) * 4, 1))},
                         ensure_ascii=False, indent=2))
        return 0
    return report(rows, "--strict" in argv, "--allow-none" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
