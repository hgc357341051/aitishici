#!/usr/bin/env python3
"""best_so_far 检查点 —— 让"越改越差"变成看得见的事实。

原理（对应 arXiv 2607.24604）：强制多轮修订会让正确率从 0.820 掉到 0.673。
所以不要"再改改看"，要**每通过一次验证就存快照，后续不许比它差**。

用法:
    python3 checkpoint.py init                初始化 .gates/ 与默认配置
    python3 checkpoint.py save <label>        跑验证并保存快照
    python3 checkpoint.py list                列出所有快照
    python3 checkpoint.py show <id>           查看快照详情
    python3 checkpoint.py diff <a> <b>        比较两个快照（b 相对 a）
    python3 checkpoint.py check               跑验证并与 best 比较；变差则退出码 1
    python3 checkpoint.py best                显示当前 best_so_far
    python3 checkpoint.py plateau             检测平台期（连续无进展 → 遗忘协议）

配置（项目根 gates.config.json）:
    "verify": [
      {"name": "gates",     "cmd": "python3 scripts/gates/gates.py --json"},
      {"name": "typecheck", "cmd": "npm run typecheck"},
      {"name": "test",      "cmd": "npm test -- --coverage --silent"}
    ]
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

DIR = Path(".gates")
CKPT = DIR / "checkpoints"
BEST = DIR / "best.json"
CFG = Path("gates.config.json")

DEFAULT_VERIFY = [
    {"name": "gates", "cmd": "python3 scripts/gates/gates.py --json"},
]


def load_cfg():
    cfg = {"verify": DEFAULT_VERIFY, "exclude": ["node_modules", ".git", "dist", "build", ".gates", "coverage"]}
    if CFG.exists():
        try:
            cfg.update(json.loads(CFG.read_text("utf-8")))
        except Exception as e:
            print(f"[warn] 配置解析失败：{e}")
    return cfg


def ensure():
    CKPT.mkdir(parents=True, exist_ok=True)


def git_head() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def fingerprint(root: Path, cfg) -> dict:
    skip = set(cfg.get("exclude", []))
    out = {}
    exts = {".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte", ".css", ".scss", ".py", ".go", ".java"}
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix not in exts:
            continue
        if any(part in skip for part in p.parts):
            continue
        try:
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        except Exception:
            continue
    return dict(sorted(out.items()))


def run_checks(cfg):
    checks = []
    for item in cfg["verify"]:
        name, cmd = item["name"], item["cmd"]
        t0 = time.time()
        try:
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=item.get("timeout", 900))
            tail = (r.stdout + r.stderr)[-2000:]
            checks.append({"name": name, "ok": r.returncode == 0, "exit": r.returncode,
                           "sec": round(time.time() - t0, 1), "tail": tail})
        except subprocess.TimeoutExpired:
            checks.append({"name": name, "ok": False, "exit": -1,
                           "sec": round(time.time() - t0, 1), "tail": "[timeout]"})
        except Exception as e:
            checks.append({"name": name, "ok": False, "exit": -2, "sec": 0,
                           "tail": f"[error] {type(e).__name__}: {e}"})
    return checks


def snap_id(label: str) -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + "".join(c for c in label if c.isalnum() or c in "-_")[:30]


def save(label: str) -> dict:
    ensure()
    cfg = load_cfg()
    root = Path.cwd()
    sid = snap_id(label or "snap")
    data = {"id": sid, "label": label, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "git": git_head(), "checks": run_checks(cfg), "files": fingerprint(root, cfg)}
    (CKPT / f"{sid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    return data


def load_all():
    ensure()
    out = []
    for f in sorted(CKPT.glob("*.json")):
        try:
            out.append(json.loads(f.read_text("utf-8")))
        except Exception:
            continue
    return out


def score(s: dict) -> int:
    return sum(1 for c in s["checks"] if c["ok"])


def print_summary(s: dict):
    total = len(s["checks"])
    print(f"  {s['id']}  {s['label'] or '-'}  {s['ts']}  git:{s['git'] or '-'}  {score(s)}/{total}")
    for c in s["checks"]:
        print(f"      {'PASS' if c['ok'] else 'FAIL'}  {c['name']:<14} {c['sec']}s")


def cmd_init():
    ensure()
    print(f"已初始化 {DIR}/（快照目录 {CKPT}/）")
    if not CFG.exists():
        CFG.write_text(json.dumps({"verify": DEFAULT_VERIFY}, ensure_ascii=False, indent=2), "utf-8")
        print("已生成 gates.config.json —— 请把 verify 改成你项目的真实命令")
    return 0


def cmd_save(label):
    s = save(label)
    print(f"快照已保存：{s['id']}")
    print_summary(s)
    return 0


def cmd_list():
    alls = load_all()
    if not alls:
        print("还没有快照。先跑 python3 checkpoint.py save <label>")
        return 0
    for s in alls:
        print(f"{s['id']:<28} {score(s)}/{len(s['checks'])}  {s['git'] or '-':<8} {s['label'] or ''}")
    return 0


def cmd_show(sid):
    for s in load_all():
        if s["id"] == sid or s["id"].startswith(sid):
            print_summary(s)
            for c in s["checks"]:
                if not c["ok"]:
                    print(f"\n--- {c['name']} 失败尾部 ---\n{c['tail'][-800:]}")
            return 0
    print(f"找不到快照 {sid}")
    return 2


def compare(a, b):
    """返回 (regressions, improvements)"""
    amap = {c["name"]: c["ok"] for c in a["checks"]}
    bmap = {c["name"]: c["ok"] for c in b["checks"]}
    reg, imp = [], []
    for name in sorted(set(amap) & set(bmap)):
        if amap[name] and not bmap[name]:
            reg.append(name)
        elif not amap[name] and bmap[name]:
            imp.append(name)
    return reg, imp


def cmd_diff(a_id, b_id):
    alls = {s["id"]: s for s in load_all()}
    a = next((s for k, s in alls.items() if k.startswith(a_id)), None)
    b = next((s for k, s in alls.items() if k.startswith(b_id)), None)
    if not a or not b:
        print("找不到指定快照"); return 2
    reg, imp = compare(a, b)
    print(f"{a['id']} → {b['id']}")
    print(f"  分数 {score(a)}/{len(a['checks'])} → {score(b)}/{len(b['checks'])}")
    print(f"  变好：{', '.join(imp) if imp else '无'}")
    print(f"  变差：{', '.join(reg) if reg else '无'}")
    if reg:
        print("\n判定：**比之前差** —— 回退到上一个检查点，换策略。不要继续叠加修改。")
        return 1
    if imp:
        print("\n判定：更好，应更新 best_so_far。")
    else:
        print("\n判定：无进展（不算改进）。连续 2 轮无进展 → 停止修订，升级。")
    return 0


def best_of(alls):
    if not alls:
        return None
    return max(alls, key=lambda s: (score(s), -len(s["files"]), s["ts"]))


def cmd_best():
    b = best_of(load_all())
    if not b:
        print("还没有快照"); return 0
    print("当前 best_so_far：")
    print_summary(b)
    return 0


def cmd_check():
    alls = load_all()
    best = best_of(alls)
    cur = save("check")
    print(f"本次：{score(cur)}/{len(cur['checks'])}")
    if not best:
        BEST.write_text(json.dumps(cur, ensure_ascii=False, indent=2), "utf-8")
        print("首次检查，已设为 best_so_far。")
        return 0
    print(f"历史 best：{score(best)}/{len(best['checks'])}（{best['id']}）")
    reg, imp = compare(best, cur)
    if reg:
        print(f"\n[BLOCK] 变差：{', '.join(reg)}")
        print("  回退到 best_so_far，不要继续叠加修改。")
        print("  若确认是 best 记录有误，用 python3 checkpoint.py best 核对后再决定。")
        return 1
    if score(cur) > score(best):
        BEST.write_text(json.dumps(cur, ensure_ascii=False, indent=2), "utf-8")
        print(f"\n[OK] 已更新 best_so_far（+{score(cur) - score(best)}）")
    else:
        print("\n[OK] 未变差（无进展）")
        is_p, scores = detect_plateau(3)
        if is_p:
            print(FORGET.format(n=len(scores), scores=scores))
            return 1
    return 0


def _signature(snap):
    """文件指纹签名：用来判断两次检查是不是同一个代码状态。"""
    files = snap.get("files") or {}
    return tuple(sorted(files.items()))


def distinct_attempts(alls):
    """只保留"代码状态变了"的快照。同一状态重复检查不算新尝试。"""
    out, prev = [], None
    for s in alls:
        sig = _signature(s)
        if prev is not None and sig == prev:
            continue          # 同一状态，重复验证 → 不计入尝试
        out.append(s)
        prev = sig
    return out


def detect_plateau(window=3):
    """连续 window 次"不同代码状态"分数不变 → 平台期。

    必须按不同状态算：同一份代码反复跑检查，不是"原地打转"。
    """
    attempts = distinct_attempts(load_all())
    if len(attempts) < window:
        return False, [score(x) for x in attempts]
    recent = attempts[-window:]
    scores = [score(x) for x in recent]
    totals = [len(x["checks"]) for x in recent]
    # 全部满分不算平台期——已经没有可提升的空间
    if all(s == t for s, t in zip(scores, totals)):
        return False, scores
    return len(set(scores)) == 1, scores


FORGET = """
[PLATEAU] 连续 {n} 次验证分数不变（{scores}）——这是"原地打转"，不是进展。

按遗忘协议执行（arXiv 2610.20563：累积历史会让 agent 只做越来越小的修改）：
  1. 归档当前尝试（移出工作上下文，不是删除证据）
  2. 只保留三样：best 的结论 / 验收标准 / 已知失败路径（一句一条）
  3. 开新上下文，不读旧尝试记录
  4. 从 best 重新出发，且【换策略】——不是重试同一策略

数据：删除重启在同预算下比并行 agent 高 +15%，比单 agent 高 +39%。
"""


def cmd_plateau(window=3):
    is_p, scores = detect_plateau(window)
    if not is_p:
        print(f"未进入平台期（最近 {len(scores)} 次分数：{scores}）")
        return 0
    print(FORGET.format(n=len(scores), scores=scores))
    return 1


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "init":    return cmd_init()
    if cmd == "save":    return cmd_save(argv[2] if len(argv) > 2 else "snap")
    if cmd == "list":    return cmd_list()
    if cmd == "show":    return cmd_show(argv[2])
    if cmd == "diff":    return cmd_diff(argv[2], argv[3])
    if cmd == "best":    return cmd_best()
    if cmd == "check":   return cmd_check()
    if cmd == "plateau":
        w = int(argv[2]) if len(argv) > 2 else 3
        return cmd_plateau(w)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
