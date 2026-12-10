#!/usr/bin/env python3
"""弹窗题库校验与取题（纯标准库）。

两个用途：
  1. 校验题库是否合规（header 超长、选项过多、推荐项不在首位……都会让弹窗变难用）
  2. `--pick <phase>` 直接输出**可粘贴进提问弹窗的 JSON**，agent 不用记 schema

用法:
    python3 question_bank_check.py                 # 校验
    python3 question_bank_check.py --list          # 列出全部题目
    python3 question_bank_check.py --pick 0        # 取 Phase 0 的前 3 题（可直接用于弹窗）
    python3 question_bank_check.py --pick 1 --limit 2 --json
    python3 question_bank_check.py --search 登录   # 搜题

退出码: 0 通过 / 1 有不符项 / 2 参数错误
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAND = [
    HERE / "questions.json",
    HERE.parent / "dialog" / "questions.json",
    Path("templates/dialog/questions.json"),
]

HEADER_MAX = 12
LABEL_MAX = 20
OPT_MIN, OPT_MAX = 2, 4
DESC_MIN = 8

# 用户看不懂就不该出现在弹窗里的词
JARGON = [
    "JWT", "Session", "RBAC", "ABAC", "SSR", "SSG", "CSR", "API", "SDK", "CRUD",
    "ORM", "Redis", "MQ", "Webhook", "OAuth", "PKCE", "CORS", "CDN", "DNS",
    "K8s", "Kubernetes", "Docker", "CI/CD", "REST", "GraphQL", "gRPC",
    "中间件", "微服务", "容器化", "幂等", "灰度", "埋点", "索引", "缓存", "事务",
    "分库分表", "读写分离", "限流", "熔断", "降级", "多租户", "状态机",
]
EMPTY_DESC = {"是", "否", "可以", "不行", "好的", "更好", "更优", "推荐", "无", "-"}


def load():
    for p in CAND:
        if p.exists():
            return p, json.loads(p.read_text(encoding="utf-8"))
    return None, None


def check(data) -> list[str]:
    errs: list[str] = []
    qs = data.get("questions", [])
    if not qs:
        return ["questions 为空"]

    seen = set()
    phase_count: dict[str, int] = {}

    for i, q in enumerate(qs, 1):
        tag = q.get("id") or f"第{i}条"

        for f in ("id", "phase", "when", "question", "header", "options", "multiSelect"):
            if f not in q:
                errs.append(f"[Q01] {tag} 缺字段 {f}")
        if not isinstance(q.get("options"), list):
            continue

        if q["id"] in seen:
            errs.append(f"[Q10] {tag} id 重复")
        seen.add(q["id"])

        if str(q.get("phase")) not in {"0", "1", "2", "3", "4", "5"}:
            errs.append(f"[Q10] {tag} phase 非法：{q.get('phase')}")
        phase_count[str(q.get("phase"))] = phase_count.get(str(q.get("phase")), 0) + 1

        if not isinstance(q.get("multiSelect"), bool):
            errs.append(f"[Q10] {tag} multiSelect 不是布尔值")

        h = q.get("header", "")
        if len(h) > HEADER_MAX:
            errs.append(f"[Q02] {tag} header「{h}」{len(h)} 字，上限 {HEADER_MAX}")

        qtext = q.get("question", "")
        if not qtext.rstrip().endswith(("？", "?")):
            errs.append(f"[Q08] {tag} question 未以问号结尾")

        opts = q["options"]
        if not (OPT_MIN <= len(opts) <= OPT_MAX):
            errs.append(f"[Q03] {tag} 选项 {len(opts)} 个，要求 {OPT_MIN}–{OPT_MAX}")

        rec = [o for o in opts if "（推荐）" in o.get("label", "") or "(推荐)" in o.get("label", "")]
        if len(rec) != 1:
            errs.append(f"[Q06] {tag} 「（推荐）」出现 {len(rec)} 次，必须恰好 1 次")
        elif rec[0] is not opts[0]:
            errs.append(f"[Q06] {tag} 推荐项不在第一位（用户习惯选第一个）")

        for o in opts:
            lab = o.get("label", "")
            desc = o.get("description", "")
            if not lab:
                errs.append(f"[Q04] {tag} 有选项缺 label")
            if lab != lab.strip():
                errs.append(f"[Q04] {tag} 选项「{lab}」有首尾空格")
            if len(lab) > LABEL_MAX:
                errs.append(f"[Q04] {tag} 选项「{lab}」{len(lab)} 字，上限 {LABEL_MAX}")
            if any(w in lab for w in ("其他", "其它", "Other", "other")):
                errs.append(f"[Q07] {tag} 出现「其他」选项（界面自带输入框，写了就重复）")
            if len(desc.strip()) < DESC_MIN:
                errs.append(f"[Q05] {tag} 选项「{lab}」描述太短，要说清代价")
            if desc.strip() in EMPTY_DESC:
                errs.append(f"[Q05] {tag} 选项「{lab}」描述是空话：{desc}")

        blob = qtext + h + "".join(o.get("label", "") + o.get("description", "") for o in opts)
        hit = [w for w in JARGON if w in blob]
        if hit:
            errs.append(f"[Q09] {tag} 出现技术词：{'、'.join(hit)}（用户看不懂，换成业务后果）")

    for ph in ("0", "1", "2", "4", "5"):
        if phase_count.get(ph, 0) < 3:
            errs.append(f"[Q11] Phase {ph} 只有 {phase_count.get(ph, 0)} 题，至少 3 题")

    return errs


def emit(qs, limit, as_json):
    picked = qs[:limit]
    payload = {
        "questions": [
            {
                "question": q["question"],
                "header": q["header"],
                "multiSelect": q["multiSelect"],
                "options": [{"label": o["label"], "description": o["description"]}
                            for o in q["options"]],
            }
            for q in picked
        ]
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if not as_json:
        print(f"\n# 上面 {len(picked)} 题可直接作为提问弹窗的参数。"
              "改一下 question 里的具体名词即可。", file=sys.stderr)
    return 0


def main(argv):
    path, data = load()
    if not data:
        print("[缺少题库] 找不到 templates/dialog/questions.json")
        return 2
    qs = data["questions"]

    if "--list" in argv:
        print(f"题库 {path} · 共 {len(qs)} 题\n")
        for q in qs:
            print(f"  P{q['phase']}  {q['id']:<22}{q['header']:<14}{q['question']}")
        return 0

    if "--pick" in argv:
        i = argv.index("--pick")
        if i + 1 >= len(argv):
            print("--pick 需要阶段号（0/1/2/4/5）")
            return 2
        phase = str(argv[i + 1])
        limit = 3
        if "--limit" in argv:
            j = argv.index("--limit")
            try:
                limit = int(argv[j + 1])
            except (IndexError, ValueError):
                print("--limit 需要数字")
                return 2
        picked = [q for q in qs if str(q["phase"]) == phase]
        if not picked:
            print(f"[无题] Phase {phase}")
            return 1
        return emit(picked, min(limit, 4), "--json" in argv)

    if "--search" in argv:
        i = argv.index("--search")
        kw = " ".join(argv[i + 1:])
        hit = [q for q in qs if kw in json.dumps(q, ensure_ascii=False)]
        if not hit:
            print(f"[无结果] {kw}")
            return 1
        for q in hit:
            print(f"  P{q['phase']}  {q['id']:<22}{q['header']:<14}{q['question']}")
        return 0

    errs = check(data)
    print(f"弹窗题库校验 · {path}\n")
    if errs:
        for e in errs:
            print("  " + e)
        print(f"\n[FAIL] {len(errs)} 项。这些问题会让弹窗变难用或被截断。")
        return 1

    print(f"[PASS] {len(qs)} 题全部合规。")
    print("       取题：python3 question_bank_check.py --pick 0")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
