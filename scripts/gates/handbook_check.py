#!/usr/bin/env python3
"""交付说明书检查 —— 六节齐不齐、有没有内容、有没有术语泄漏。

背景：交付一份代码库给不懂代码的人，等于什么都没交付。
说明书必须回答六件事；本工具把"写了没"变成可判定。

用法:
    python3 handbook_check.py                 检查默认文件（DELIVERY.md / 交付说明书.md）
    python3 handbook_check.py -f 说明书.md     指定文件
    python3 handbook_check.py --init          生成模板
    python3 handbook_check.py --json

退出码: 0 通过 / 1 有必填项不合格 / 2 参数错误
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CANDIDATES = ["DELIVERY.md", "交付说明书.md", "README-交付.md", "handbook.md"]

SECTIONS = [
    {"key": "what", "label": "这是什么", "kw": ["这是什么", "产品是什么", "它是什么"],
     "critical": True, "min_chars": 40, "jargon": True},
    {"key": "how", "label": "怎么用", "kw": ["怎么用", "使用方法", "快速开始", "如何开始"],
     "critical": True, "min_chars": 40, "jargon": True},
    {"key": "scope", "label": "能做到什么程度", "kw": ["能做到什么", "能力边界", "能做什么"],
     "critical": True, "min_chars": 80, "jargon": True, "need_cannot": 3},
    {"key": "data", "label": "钱和数据在哪", "kw": ["钱和数据", "数据在哪", "费用与数据", "成本与数据"],
     "critical": True, "min_chars": 80, "jargon": False, "need_words": ["备份", "恢复"]},
    {"key": "trouble", "label": "出问题怎么办", "kw": ["出问题", "故障", "坏了怎么办"],
     "critical": True, "min_chars": 60, "jargon": True, "need_words": ["联系"]},
    {"key": "change", "label": "以后怎么改", "kw": ["以后怎么改", "如何修改", "后续修改", "维护"],
     "critical": False, "min_chars": 60, "jargon": False},
]

# 用户可见文案里不该出现的术语（自包含，不依赖 terms.json）
JARGON = [
    "JWT", "RBAC", "API", "SDK", "WebSocket", "CRUD", "SQL", "ORM", "CDN", "CI/CD",
    "幂等", "多租户", "中间件", "缓存", "索引", "事务", "灰度", "熔断", "限流",
    "分页", "容器", "鉴权", "序列化", "反序列化", "负载均衡", "消息队列",
]


def split_sections(text: str):
    """按标题切段。返回 [(level, title, body)]，body 含更低级别的子节内容。"""
    lines = text.splitlines()
    heads = []
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2).strip()))
    blocks = []
    for idx, (i, lvl, title) in enumerate(heads):
        end = len(lines)
        for j, lvl2, _ in heads[idx + 1:]:
            if lvl2 <= lvl:
                end = j
                break
        blocks.append((lvl, title, "\n".join(lines[i + 1:end])))
    return blocks


def find_section(parts, kws):
    """返回 (title, body)；body 包含该节下的子节。"""
    for lvl, title, body in parts:
        if any(k in title for k in kws):
            return title, body
    return None, ""


def count_list_items(body: str) -> int:
    return len([l for l in body.splitlines() if re.match(r"^\s*([-*+]|\d+[.)])\s+\S", l)])


def count_cannot(body: str) -> int:
    idx = -1
    for k in ["暂时做不到", "做不到", "暂不支持", "不能做"]:
        idx = body.find(k)
        if idx >= 0:
            break
    if idx < 0:
        return 0
    tail = body[idx:]
    return count_list_items(tail)


def lint_jargon(body: str):
    hits = []
    low = body.lower()
    for w in JARGON:
        if w.lower() in low:
            hits.append(w)
    return hits


def check_text(text: str):
    parts = split_sections(text)
    results = []

    for spec in SECTIONS:
        title, body = find_section(parts, spec["kw"])
        problems = []
        if title is None:
            problems.append("缺这一节")
        else:
            content = body.strip()
            if len(content) < spec["min_chars"]:
                problems.append(f"内容过短（{len(content)} 字 < {spec['min_chars']}）")
            if spec.get("need_cannot"):
                n = count_cannot(body)
                if n < spec["need_cannot"]:
                    problems.append(f"『暂时做不到』只列了 {n} 条 < {spec['need_cannot']}")
            for w in spec.get("need_words", []):
                if w not in body:
                    problems.append(f"缺关键词『{w}』")
            if spec.get("jargon"):
                hits = lint_jargon(body)
                if hits:
                    problems.append("出现术语：" + "、".join(hits[:5]))
        results.append({"key": spec["key"], "label": spec["label"],
                        "critical": spec["critical"], "ok": not problems,
                        "problems": problems})

    # 附件三项（要求标签后真有内容，不能只是占位符）
    def filled(kw, min_tail=2):
        for line in text.splitlines():
            if kw in line:
                tail = line.split(kw, 1)[1].lstrip("：: ").strip()
                if len(tail) >= min_tail and not tail.startswith("（") and "谁" not in tail \
                        and not re.fullmatch(r"[\s\-—:：]*", tail):
                    return True
        return False

    attach = [
        ("可用地址", bool(re.search(r"https?://[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)), "没写可打开的真实网址"),
        ("账号归属", filled("归属", 2) or filled("名下", 2), "没说账号/域名/代码库在谁名下"),
        ("一页纸系统图", filled("系统图", 2) or filled("架构图", 2), "没有一页纸系统图"),
    ]
    for label, ok, msg in attach:
        results.append({"key": "attach-" + label, "label": "附件·" + label,
                        "critical": label != "一页纸系统图", "ok": ok,
                        "problems": [] if ok else [msg]})

    # 签字清单
    signed = len(re.findall(r"^\s*-\s*\[x\]", text, re.I | re.M))
    results.append({"key": "signoff", "label": "签字清单", "critical": True,
                    "ok": signed >= 8,
                    "problems": [] if signed >= 8 else [f"只勾了 {signed} 项 < 8 项"]})
    return results


def report(results):
    total = len(results)
    passed = sum(1 for r in results if r["ok"])
    print("交付说明书检查\n")
    print(f"{'检查项':<22}{'必要性':<8}结果")
    print("-" * 46)
    for r in results:
        need = "必填" if r["critical"] else "建议"
        mark = "PASS" if r["ok"] else "FAIL"
        print(f"{r['label']:<22}{need:<8}{mark}")
        for p in r["problems"]:
            print(f"    - {p}")
    print(f"\n{passed}/{total} 通过")

    critical_bad = [r for r in results if r["critical"] and not r["ok"]]
    if critical_bad:
        print("\n[FAIL] 必填项未通过：" + "、".join(r["label"] for r in critical_bad))
        print("  说明书是交付物的一部分——缺一节等于没交付。")
        return 1
    if passed < total:
        print("\n[WARN] 建议项未通过，可以交付但要在说明里标注。")
    else:
        print("\n[OK] 六节齐全，附件与签字完整。")
    return 0


TEMPLATE = """# {name} · 交付说明书

## 1. 这是什么

（三句话，不许出现技术名词）


## 2. 怎么用

（第一次使用，五步以内，每步一个动作）

1.
2.
3.


## 3. 能做到什么程度

### 能做

-

### 暂时做不到

- （至少写三条；越具体越可信）
-
-
-

## 4. 钱和数据在哪

- 费用：
- 数据存在哪：
- 备份策略：
- 恢复演练：做过吗？多久？结果如何？


## 5. 出问题怎么办

| 现象 | 先做什么 |
|------|---------|
|  |  |

- 联系谁：
- 最坏情况：


## 6. 以后怎么改

### 改文案/价格/图片

### 加一个字段

### 加一个新功能


## 附件

- 可用地址：https://
- 账号归属：（域名 / 云账号 / 代码库都在谁名下）
- 一页纸系统图：


## 签字

- [ ] 我能用一句话说清这是什么
- [ ] 我按「怎么用」走通了一遍
- [ ] 我看到了「暂时做不到」的清单，并接受
- [ ] 我知道钱花在哪、数据存在哪
- [ ] 我知道出问题找谁
- [ ] 我试过用另一个账号访问别人的数据，看不到
- [ ] 我确认域名/云账号/代码库在我名下
- [ ] 我拿到了能打开的真实地址
"""


def main(argv):
    root = Path.cwd()
    if "--root" in argv:
        i = argv.index("--root")
        root = Path(argv[i + 1])
    target = None
    if "-f" in argv:
        i = argv.index("-f")
        target = root / argv[i + 1]
    if "--init" in argv:
        name = "这个产品"
        if "--name" in argv:
            name = argv[argv.index("--name") + 1]
        out = root / "DELIVERY.md"
        if out.exists():
            print(f"{out.name} 已存在，未覆盖。")
            return 0
        out.write_text(TEMPLATE.format(name=name), "utf-8")
        print(f"已生成 {out.name}。按模板填，填完跑本工具检查。")
        return 0

    if target is None:
        for c in CANDIDATES:
            if (root / c).exists():
                target = root / c
                break
    if target is None or not target.exists():
        print("找不到说明书。先跑：python3 handbook_check.py --init")
        return 1
    text = target.read_text("utf-8", errors="ignore")
    results = check_text(text)

    if "--json" in argv:
        print(json.dumps({"file": str(target), "results": results}, ensure_ascii=False, indent=2))
        return 0
    print(f"文件：{target.name}\n")
    return report(results)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
