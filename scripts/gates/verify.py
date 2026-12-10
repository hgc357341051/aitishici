#!/usr/bin/env python3
"""一键验收 —— 按阶段跑齐所有检查，给一个总结论。

各脚本单独也能跑，但「记得跑哪个」本身就是失败点。这个入口按阶段编排。
界面类检查只在项目有页面时执行；纯后端/CLI/数据管道项目自动跳过。

用法:
    python3 verify.py --phase 3     开工/开发中：门禁 + 检查点
    python3 verify.py --phase 4     验收：+ 评审替代覆盖率
    python3 verify.py --phase 5     交付：+ 交付说明书
    python3 verify.py --all         全跑
    python3 verify.py --json

退出码: 0 全过 / 1 有阻断项 / 2 参数错误
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


MARKERS = ("package.json", "pyproject.toml", "requirements.txt", "go.mod",
           "src", "app", "assets", "PROJECT_STATE.md", "SPEC.md")


def _looks_like_project(p: Path) -> bool:
    return any((p / m).exists() for m in MARKERS) or bool(list(p.glob("*.html")))


def project_root() -> Path:
    # 优先用当前工作目录：脚本可能装在别处（如专家包的 templates/），
    # 若从脚本位置向上找，会跑到用户主目录这种超大范围，扫描直接卡死。
    cwd = Path.cwd()
    if _looks_like_project(cwd):
        return cwd
    for base in [HERE, *HERE.parents]:
        if (base / "assets").is_dir() or list(base.glob("*.html")) \
                or (base / "package.json").exists() or (base / "pyproject.toml").exists() \
                or (base / "src").is_dir() or (base / "app").is_dir():
            return base
    return Path.cwd()


ROOT = project_root()


def _has_ui(root: Path) -> bool:
    """判断项目有没有界面。

    旧口径只认「根目录 *.html」或「assets/ 目录」——这会让 Next.js / Vite / Vue /
    React 项目**整体跳过 20 条界面门禁**，而且只打 WARN 不阻断，最后还打印「全过」。
    这是最大的假通过面（实测踩到）。现在按框架配置 + 组件扩展名兜底。
    """
    if list(root.glob("*.html")) or (root / "assets").is_dir():
        return True
    for cfg in ("next.config.js", "next.config.mjs", "next.config.ts",
                "vite.config.js", "vite.config.ts", "vite.config.mjs",
                "nuxt.config.js", "nuxt.config.ts", "svelte.config.js",
                "angular.json", "remix.config.js", "astro.config.mjs",
                "vue.config.js", "webpack.config.js", "taro.config.js"):
        if (root / cfg).exists():
            return True
    skip = {"node_modules", ".git", "dist", "build", ".next", ".nuxt",
            "vendor", "coverage"}
    for p in root.rglob("*"):
        if p.suffix.lower() in (".html", ".vue", ".svelte", ".tsx", ".jsx"):
            if p.is_file() and not (skip & set(p.parts)):
                return True
    return False


# 纯后端 / CLI / 数据管道项目没有页面，界面类检查不适用——跳过，而不是判失败
HAS_UI = _has_ui(ROOT)


def _resolve(name):
    """脚本可能在同目录，也可能在上一级（如 scripts/）。"""
    for d in (HERE, HERE.parent):
        if (d / name).exists():
            return str(d / name)
    return str(HERE / name)

STEPS = {
    "gates": {
        "label": "界面门禁（G01–G20）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("gates.py")],
        "critical": True, "ui": True, "why": "emoji/色值/分层/动效/改动范围…",
    },
    "engineering": {
        "label": "工程门禁（E01–E32）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("gates_engineering.py")],
        "critical": True, "why": "注入/越权/金额/事务/幂等/超时/并发/泄敏/迁移/密钥/限流/XSS/CORS/重复代码",
    },
    "coherence": {
        "label": "全局一致性", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("coherence_check.py")],
        "critical": True, "ui": False,
        "why": "命名/归属/金额/时区是否漂移；缺 INVARIANTS.md 直接失败",
    },
    "api": {
        "label": "接口契约八维", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("api_contract_check.py")],
        "critical": True, "ui": False,
        "why": "API.md 八维是否填全；列表分页、写操作幂等",
    },
    "test_strategy": {
        "label": "测试策略", "phases": {4, 5},
        "cmd": ["{py}", _resolve("test_strategy_check.py")],
        "critical": True, "ui": False,
        "why": "说清测什么/不测什么/变异测试",
    },
    "launch": {
        "label": "上线就绪八条", "phases": {5},
        "cmd": ["{py}", _resolve("launch_check.py")],
        "critical": True, "ui": False,
        "why": "托管库/鉴权/限流/错误上报/测试/预算",
    },
    "state": {
        "label": "项目状态可续接", "phases": {2, 3, 4, 5},
        "cmd": ["{py}", _resolve("state_check.py")],
        "critical": True, "ui": False,
        "why": "PROJECT_STATE.md 五段齐全；否则下次会话断片",
    },
    "handoff": {
        "label": "交接物完整性", "phases": {2, 3, 4, 5},
        "cmd": ["{py}", _resolve("handoff_check.py"), "--phase", "{phase_no}"],
        "critical": False, "ui": False,
        "why": "按阶段检查上游交接物是否交齐；缺则不阻断但会提示",
    },
    "deps": {
        "label": "依赖与供应链", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("deps_check.py")],
        "critical": True, "ui": False,
        "why": "锁文件/浮动版本/重依赖/漏洞审计；无锁文件或无网络显式 SKIP",
    },
    "spec": {
        "label": "规格一致性（S01–S10）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("spec_check.py")],
        "critical": True,
        "why": "每条必做项在代码里有没有证据；归属/金额/事务/RPO 是否声明",
    },
    "research": {
        "label": "调研简报", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("research_brief_check.py")],
        "critical": True,
        "why": "结论要带 FACT/INFER/MISSING 标签、来源有类型与日期、做过反证",
    },
    "design_choice": {
        "label": "设计方向登记", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("design_choice_check.py")],
        "critical": True, "ui": True,
        "why": "风格/配色/字体是否来自设计库，版式家族是否够分散",
    },
    "measure": {
        "label": "视觉阈值（M01–M16）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("measure_check.py")],
        "critical": True, "ui": True,
        "why": "字号/行高/描边/三列卡/渐变文字/空话/动效下限；P0 才阻断",
    },
    "metrics": {
        "label": "视觉度量（VM01–VM35 静态子集）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("visual_metrics_check.py")],
        "critical": True, "ui": True,
        "why": "字号/字体数/负字距/行高/强调色/动效时长/降级/触控/数字对齐/占位/标题层级",
    },
    "design_contract": {
        "label": "设计库数据契约（DC01–DC12）", "phases": {2, 3, 4, 5},
        "cmd": ["{py}", _resolve("design_contract_check.py")],
        "critical": True, "ui": False,
        "why": "对比度按 hex 真实重算、id 唯一、计数对账、反模式必须有替代、度量必须有出处",
    },
    "repo_map": {
        "label": "仓库地图（RM01–RM06）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("repo_map.py")],
        "critical": False, "ui": False,
        "why": "改既有仓库前先出地图：入口/页面/最长文件/依赖规模；认不出仓库则 SKIP",
    },
    "design_drift": {
        "label": "设计系统漂移（DR01–DR08）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("design_drift_check.py")],
        "critical": True, "ui": True,
        "why": "代码里的颜色/字号/圆角/字体/字重是否都来自设计系统；"
               "var() 引用不存在的令牌会静默回落（P0）；无声明源则 SKIP",
    },
    "waiver": {
        "label": "豁免登记（WV01–WV06）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("waiver_check.py")],
        "critical": True, "ui": False,
        "why": "豁免必须留痕：编号合法、理由具体、有复审日期、不许豁免 P0、总量 ≤5；无文件则 SKIP",
    },
    "visual_diff": {
        "label": "视觉退化比对", "phases": {4, 5},
        "cmd": ["{py}", _resolve("visual_diff.py")],
        "critical": True, "ui": True,
        "why": "与已验收基线比相似度；没基线则跳过（首次使用需人工建基线）",
    },
    "layout": {
        "label": "版式纪律（四项）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("layout_variety_check.py")],
        "critical": True, "ui": True, "why": "布局家族/眉毛配额/Hero/密度",
    },
    "design_doc": {
        "label": "设计契约（DD01–DD10）", "phases": {2, 3, 4, 5},
        "cmd": ["{py}", _resolve("design_doc_check.py")],
        "critical": True, "ui": True,
        "why": "DESIGN.md 的 token 可解析、对比度达标、中文行高够、刻度完整",
    },
    "craft_rules": {
        "label": "设计禁物与无障碍（CR01–CR22）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("craft_rules_check.py")],
        "critical": True, "ui": True,
        "why": "AI 模板/中文行高/全大写字距/靛蓝/裸a标签/表单无名称/删焦点",
    },
    "craft": {
        "label": "工艺底线（十项）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("craft_baseline_check.py")],
        "critical": True, "ui": True, "why": "浏览器表面 + 拒绝清单",
    },
    "ux": {
        "label": "UX 评分表（报告）", "phases": {4, 5},
        "cmd": ["{py}", _resolve("ux_score.py")],
        "critical": False, "ui": True, "why": "Nielsen 10 项证据，供人评分",
    },
    "presence": {
        "label": "设计存在感（七项）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("design_presence_check.py")],
        "critical": True, "ui": True, "why": "展示字号/色块/插画/构图多样性/节奏",
    },
    "visual": {
        "label": "视觉对齐（四条）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("visual_align_check.py")],
        "critical": True, "ui": True, "why": "基线网格 / 左边缘 / 光学对齐 / 字号阶",
    },
    "responsive": {
        "label": "响应式（六类）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("responsive_check.py")],
        "critical": True, "ui": True, "why": "视口 / 断点 / 触控 44 / 横滚 / 表格容器",
    },
    "checkpoint": {
        "label": "检查点（是否变差/打转）", "phases": {3, 4, 5},
        "cmd": ["{py}", _resolve("checkpoint.py"), "check"],
        "critical": True, "why": "与历史最好比：变差要回退，同分三次要遗忘重启",
    },
    "team_eval": {
        "label": "团队行为评测（12 场景）", "phases": {5},
        "cmd": ["{py}", _resolve("team_eval_check.py")],
        "critical": False, "why": "验产物之外，还要验团队有没有按规则行事",
    },
    "coverage": {
        "label": "评审替代覆盖率", "phases": {4, 5},
        "cmd": ["{py}", _resolve("review_coverage.py")],
        "critical": True, "why": "P0 三域（认证/支付/数据）证据是否齐",
    },
    "backup": {
        "label": "备份与恢复（十项）", "phases": {4, 5},
        "cmd": ["{py}", _resolve("backup_check.py")],
        "critical": True, "why": "RPO/RTO/异地/演练记录；无数据存储的项目自动判不适用",
    },
    "handbook": {
        "label": "交付说明书", "phases": {5},
        "cmd": ["{py}", _resolve("handbook_check.py")],
        "critical": True, "why": "六节 + 附件 + 签字 + 无术语泄漏",
    },
}


def run(step, py, phase=4):
    # 支持 {py} 与 {phase_no}；用 safe dict 避免未知占位符直接抛 KeyError
    cmd = [c.format(py=py, phase_no=phase) for c in step["cmd"]]
    if not Path(cmd[1]).exists():
        return {"ok": None, "out": f"[skip] 找不到 {Path(cmd[1]).name}", "code": 0}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        out = (r.stdout + r.stderr).strip()
        if r.returncode == 3:
            # 退出码 3 = 检查明确判定「本项目不适用」。显示 SKIP，不能算 PASS。
            return {"ok": None, "out": out or "[skip] 本项目不适用", "code": 3}
        return {"ok": r.returncode == 0, "out": out, "code": r.returncode}
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "[timeout] 超过 900 秒", "code": -1}
    except Exception as e:
        return {"ok": False, "out": f"[error] {type(e).__name__}: {e}", "code": -2}


def main(argv):
    phase = None
    if "--phase" in argv:
        try:
            phase = int(argv[argv.index("--phase") + 1])
        except Exception:
            print("--phase 需要数字（3/4/5）")
            return 2
    if phase is None and "--all" not in argv:
        phase = 4
        print("[提示] 未指定阶段，按 Phase 4（验收）执行\n")

    py = sys.executable
    picked = [(k, v) for k, v in STEPS.items()
              if "--all" in argv or (phase is not None and phase in v["phases"])]

    results = []
    for key, step in picked:
        print(f"▶ {step['label']}")
        if step.get("ui") and not HAS_UI:
            r = {"ok": None, "out": "[skip] 本项目未发现页面（.html / assets），界面类检查不适用", "code": 0}
        else:
            r = run(step, py, phase or 4)
        results.append({"key": key, "label": step["label"], "critical": step["critical"], **r})
        state = "SKIP" if r["ok"] is None else ("PASS" if r["ok"] else "FAIL")
        print(f"  {state}")
        if r["ok"] is None and r["out"]:
            print("  " + r["out"])
        if r["ok"] is False:
            tail = "\n".join(r["out"].splitlines()[-8:])
            print("  " + tail.replace("\n", "\n  "))
        print()

    if "--json" in argv:
        print(json.dumps({"phase": phase, "results": [
            {k: v for k, v in r.items() if k != "out"} for r in results]}, ensure_ascii=False, indent=2))

    blocked = [r for r in results if r["critical"] and r["ok"] is False]
    skipped = [r for r in results if r["ok"] is None]

    print("=" * 52)
    for r in results:
        state = "SKIP" if r["ok"] is None else ("PASS" if r["ok"] else "FAIL")
        print(f"{r['label']:<24}{state}")
    print("=" * 52)

    if blocked:
        print(f"\n[BLOCK] {len(blocked)} 项阻断：" + "、".join(r["label"] for r in blocked))
        print("修完再往下走。跳过检查等于把风险留给用户。")
        return 1
    if skipped:
        print(f"\n[WARN] {len(skipped)} 项未执行：" + "、".join(r["label"] for r in skipped))
        print("      原因已逐条打印。跳过不等于通过——交付说明里要写清哪些检查没跑。")
    print("\n[OK] 本阶段检查全过。")
    print("提醒：检查过 ≠ 代码对。业务规则仍需用户确认。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
