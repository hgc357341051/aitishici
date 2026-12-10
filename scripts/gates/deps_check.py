#!/usr/bin/env python3
"""依赖与供应链检查 —— L01–L08（纯标准库；审计部分按需调用 npm）。

背景：AI 生成的应用里，**依赖是漏洞的主要来源之一**。
Veracode 2025 报告 45% 的 AI 代码含 OWASP 前十漏洞，而依赖链通常没人看。

设计原则（重要）：
  · 没有 package.json → 不适用（exit 3），不是「通过」
  · 有 package.json 但没锁文件 → 审计无法进行，显式 SKIP 并说明原因
  · 没有 npm 或没有网络 → 同样 SKIP，**绝不静默当作通过**
  · 静态能查的先查完（版本漂移、重依赖、通配版本），不依赖网络

用法:
    python3 deps_check.py
    python3 deps_check.py --offline          只做静态检查，不联网
    python3 deps_check.py --max-high 2       允许 2 个 high
    python3 deps_check.py --json

退出码: 0 无 P0 / 1 有 P0 / 2 参数错误 / 3 不适用或无法审计
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

MANIFESTS = ["package.json", "app/package.json", "frontend/package.json"]
LOCKS = ["package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock"]
SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}

# 体积大、常被「顺手装上」但其实很少需要
HEAVY = {
    "moment": "换成 date-fns / dayjs（体积差 10 倍以上）",
    "jquery": "现代框架下通常不需要",
    "lodash": "改用按需引入 lodash-es 或原生方法",
    "request": "已废弃，换 undici / fetch",
    "node-sass": "换 sass（dart-sass）",
    "tslint": "已废弃，换 eslint",
}
MAX_DEPS_WARN = 80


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


def load_json(p: Path):
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:
        return None


def _audit_once(npm, root, registry=None, timeout=90):
    cmd = [npm, "audit", "--json", "--omit=dev"]
    if registry:
        cmd.append(f"--registry={registry}")
    try:
        r = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "超时"
    out = (r.stdout or "").strip()
    i = out.find("{")
    if i < 0:
        return None, (r.stderr or out or "无输出")[:160]
    try:
        data, _ = json.JSONDecoder().raw_decode(out[i:])
    except json.JSONDecodeError:
        return None, "审计输出无法解析"
    # 关键：审计源不支持时（如国内镜像 404 NOT_IMPLEMENTED），返回的是错误 JSON，
    # 里面没有 metadata.vulnerabilities。**不能把它当成 0 漏洞。**
    if "error" in data or "metadata" not in data or "vulnerabilities" not in data.get("metadata", {}):
        msg = str(data.get("error") or data.get("message") or "缺少 vulnerabilities 字段")
        return None, msg[:160]
    return data, None


def run_audit(root: Path, timeout=90):
    """返回 (status, payload)。status: ok | no_npm | no_lock | error"""
    npm = shutil.which("npm")
    if not npm:
        return "no_npm", None
    if not any((root / l).exists() for l in LOCKS):
        return "no_lock", None

    data, err = _audit_once(npm, root, timeout=timeout)
    if data is not None:
        return "ok", data

    # 有些国内镜像不实现审计端点。自动改走官方源再试一次。
    data2, err2 = _audit_once(npm, root, registry="https://registry.npmjs.org", timeout=timeout)
    if data2 is not None:
        print("  [提示] 默认 registry 不支持审计端点，已自动改用 registry.npmjs.org\n")
        return "ok", data2
    return "error", f"{err}；改走官方源仍失败：{err2}"


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    offline = "--offline" in argv
    max_high = 0
    if "--max-high" in argv:
        try:
            max_high = int(argv[argv.index("--max-high") + 1])
        except (IndexError, ValueError):
            print("--max-high 需要数字")
            return 2

    manifest = next((root / m for m in MANIFESTS if (root / m).exists()), None)
    if not manifest:
        print("[N/A] 没有 package.json（非 Node 项目），依赖检查不适用。")
        print("      Python / Go / Java 项目请用各自的审计命令，本脚本不代劳。")
        return 3

    pkg = load_json(manifest) or {}
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    prod = pkg.get("dependencies", {})

    print(f"依赖检查  root={root}  清单={manifest.relative_to(root)}")
    print(f"直接依赖 {len(deps)} 个（运行时 {len(prod)}）\n")

    fails, warns = [], []

    # L01 锁文件
    lock = next((l for l in LOCKS if (root / l).exists()), None)
    if not lock:
        warns.append("L01  没有锁文件（package-lock / pnpm-lock / yarn.lock）——"
                     "同一份清单在不同机器上会装出不同版本")

    # L02 通配/浮动版本
    floating = [k for k, v in deps.items() if str(v).strip() in ("*", "latest", "")]
    if floating:
        fails.append(f"L02  {len(floating)} 个依赖未固定版本：{'、'.join(floating[:5])}")

    # L03 依赖规模
    if len(deps) > MAX_DEPS_WARN:
        warns.append(f"L03  直接依赖 {len(deps)} 个超过 {MAX_DEPS_WARN}，"
                     "每个都是供应链风险面与体积")

    # L04 重依赖
    heavy = [k for k in HEAVY if k in deps]
    for h in heavy:
        warns.append(f"L04  {h}：{HEAVY[h]}")

    # L05 devDependencies 混入运行时依赖（常见误装）
    misplaced = [k for k in ("typescript", "eslint", "vitest", "jest", "@types/node")
                 if k in prod]
    if misplaced:
        warns.append(f"L05  {'、'.join(misplaced)} 应在 devDependencies")

    # L06–L08 安全审计
    audit_status = "skipped"
    vuln = {}
    skip_reason = ""
    if offline:
        audit_status = "offline"
    else:
        audit_status, payload = run_audit(root)

    if audit_status == "ok":
        vuln = (payload or {}).get("metadata", {}).get("vulnerabilities", {}) or {}
        crit = int(vuln.get("critical", 0))
        high = int(vuln.get("high", 0))
        mod = int(vuln.get("moderate", 0))
        print(f"npm audit：critical {crit} · high {high} · moderate {mod} · "
              f"low {int(vuln.get('low', 0))} · total {int(vuln.get('total', 0))}\n")
        if crit > 0:
            fails.append(f"L06  {crit} 个 critical 漏洞（运行时依赖）")
        if high > max_high:
            fails.append(f"L06  {high} 个 high 漏洞（允许 {max_high}）")
        # 列前几个具体条目，便于直接修
        advs = (payload or {}).get("vulnerabilities", {}) or {}
        bad = [(k, v.get("severity")) for k, v in advs.items()
               if v.get("severity") in ("critical", "high")]
        for name, sev in bad[:6]:
            warns.append(f"L07  {name}（{sev}）→ npm audit fix 或升级")
    else:
        reason = {
            "no_npm": "找不到 npm",
            "no_lock": "没有锁文件，npm audit 无法工作",
            "error": f"审计执行失败（{vuln}）",
            "offline": "本次以 --offline 运行",
        }.get(audit_status, audit_status)
        skip_reason = f"依赖漏洞未审计：{reason}"

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)

    if "--json" in argv:
        print(json.dumps({"manifest": str(manifest), "lock": lock, "deps": len(deps),
                          "audit": audit_status, "vuln": vuln,
                          "fail": fails, "warn": warns}, ensure_ascii=False, indent=2))

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项。依赖是供应链风险面，不是装上就完事。")
        return 1
    if skip_reason:
        # 没审计 ≠ 通过。显示成 SKIP，并在交付说明里写明没查什么。
        print(f"[SKIP] {skip_reason}")
        print("       静态项已过，但漏洞面没有检查。补锁文件或联网后重跑。")
        return 3
    print("[PASS] 依赖清单与漏洞审计均无阻断项。")
    if warns:
        print(f"       {len(warns)} 条建议待判断。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
