#!/usr/bin/env python3
"""上线就绪检查 —— LA01–LA08（纯标准库）。

来源：Sentry 对 1.8 万个 AI 生成应用的统计——73% 在上线 6 个月内出现严重故障，
五类原因是：本地存储、无限流/鉴权、成本爆炸、幻觉依赖、零可观测。
这八条就是把这五类变成可查项。

用法: python3 launch_check.py [--root DIR]
退出码: 0 全过 / 1 有阻断 / 2 参数 / 3 不是可部署应用（不适用）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", "vendor"}
AUTH = ("next-auth", "@clerk", "@supabase/auth", "passport", "auth0", "firebase/auth",
        "bcrypt", "argon2", "jsonwebtoken", "jose", "django.contrib.auth", "flask-login")
OBS = ("@sentry", "sentry", "posthog", "datadog", "newrelic", "bugsnag", "opentelemetry")
RATELIMIT = ("ratelimit", "rate_limit", "express-rate-limit", "slowapi", "throttle", "limiter")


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


def deps_text(root: Path) -> str:
    out = []
    for name in ("package.json", "requirements.txt", "pyproject.toml", "go.mod"):
        p = root / name
        if p.exists():
            out.append(p.read_text("utf-8", errors="ignore"))
    return "\n".join(out).lower()


def code_text(root: Path) -> str:
    out = []
    for p in root.rglob("*"):
        if p.suffix in {".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".java"} and p.is_file() \
                and not (SKIP & set(p.parts)):
            out.append(p.read_text("utf-8", errors="ignore"))
    return "\n".join(out)


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    deps, code = deps_text(root), code_text(root)
    if not deps and not code:
        print("[N/A] 没有可识别的应用（无依赖清单、无源码）")
        return 3

    allmd = "\n".join(
        p.read_text("utf-8", errors="ignore")
        for p in root.rglob("*.md") if p.is_file() and not (SKIP & set(p.parts))
    )
    fails, warns = [], []

    # LA01 托管数据库（不是 SQLite / 本地文件）
    uses_sqlite = bool(re.search(r"(?i)sqlite|better-sqlite3", deps + code))
    has_db_url = bool(re.search(r"(?i)DATABASE_URL|postgres|mysql|mongodb|supabase", deps + code))
    if uses_sqlite and not has_db_url:
        fails.append("LA01  用 SQLite/本地文件当主库——多用户或重启后数据会丢")

    # LA02 鉴权用成熟方案
    has_routes = bool(re.search(r"(?i)app\.(get|post)|router\.(get|post)|@app\.(get|post)", code))
    if has_routes and not any(a in deps or a in code for a in AUTH):
        fails.append("LA02  有接口但没看到成熟鉴权方案（自研鉴权是最常见的漏洞来源）")

    # LA03 限流
    if has_routes and not any(r in deps or r in code.lower() for r in RATELIMIT):
        fails.append("LA03  接口没有限流——一次爬虫就能刷爆额度")

    # LA04 成本预算
    if not re.search(r"(?i)预算|budget|上限|告警阈值", allmd):
        warns.append("LA04  没写成本预算与告警（付费 API 容易一夜烧穿）")

    # LA05 错误上报
    if not any(o in deps or o in code for o in OBS):
        fails.append("LA05  没有错误上报——线上炸了没人知道")

    # LA06 依赖锁定
    has_lock = any((root / f).exists() for f in
                   ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "go.sum"))
    if not has_lock:
        warns.append("LA06  没有锁文件，同一份清单会装出不同版本")

    # LA07 核心流程集成测试
    has_int = any((root / d).is_dir() for d in ("tests", "test", "__tests__", "e2e"))
    if not has_int:
        fails.append("LA07  没有任何自动化测试，核心流程只能靠手点")

    # LA08 预发与生产同构
    if not re.search(r"(?i)staging|预发|preview|同构", allmd + deps):
        warns.append("LA08  没提预发环境——上线等于直接在人身上试")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)
    print()
    hard = len(fails)
    if hard:
        print(f"[FAIL] {hard} 条阻断项。现在还不到能上线的状态。")
        return 1
    print("[PASS] 上线八条无阻断项。")
    if warns:
        print(f"       {len(warns)} 条建议待判断（不阻断上线）。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
