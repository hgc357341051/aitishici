#!/usr/bin/env python3
"""构建 Windows 单文件桌面版 exe —— 与 fnOS 应用完全隔离，只读原项目文件。

隔离原则（防止破坏飞牛 .fpk 打包与安装）：
  1. 不修改 server/、web/、package/、scripts/、Makefile、.github/、根 .gitignore；
  2. 在 desktop/.build/src/ 生成一份 server/ 的临时副本，把 desktop/main.go 与
     web/dist 复制进副本的 cmd/desktop/，在副本内编译，满足 Go internal 可见性；
  3. 构建子进程清空 PORT / DEV_UID / TRIM_* 等 fnOS 运行时变量；
  4. 产物只写 desktop/dist/，fnpack 只认 package/，两者零交集。

用法（项目根或 desktop/ 目录均可执行）：
    python desktop/build.py
    python desktop/build.py --console --selftest
    python desktop/build.py --arch amd64 --output desktop/dist/my.exe
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STAGING = HERE / ".build"
STAGED_SRC = STAGING / "src"
DEFAULT_OUTPUT = HERE / "dist" / "prompt-enhancer-desktop.exe"

# 桌面壳（WebView2 窗口）使用的第三方依赖；仅写入 desktop/.build/src 的 go.mod，
# 原始 server/go.mod 保持零第三方依赖（fnOS 打包链路不受影响）。
DESKTOP_WEBVIEW2_MODULE = "github.com/jchv/go-webview2"

# fnOS 运行时变量禁止出现在构建/打包环境，避免任何形式污染（release.yml 同理）
FORBIDDEN_ENV = (
    "PORT", "DEV_UID", "WWW_DIR", "SOCKET_PATH", "GATEWAY_PREFIX",
    "TRIM_DATA_SHARE_PATHS", "TRIM_SYS_MACHINE_ID", "TRIM_SYS_ARCH",
    "TRIM_APPDEST", "TRIM_TEMP_LOGFILE", "TRIM_API_TOKEN",
)

def clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in FORBIDDEN_ENV}
    return env


def read_version() -> str:
    manifest = ROOT / "package" / "manifest"
    for line in manifest.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("version="):
            return line.strip().split("=", 1)[1].strip()
    raise RuntimeError("无法从 package/manifest 读取 version")


def ensure_web_dist(force_build: bool) -> Path:
    dist = ROOT / "web" / "dist"
    if force_build or not (dist / "index.html").is_file():
        if not (ROOT / "web" / "package.json").is_file():
            raise RuntimeError("缺少 web/package.json")
        print("==> 构建前端产物（仅写 gitignored 的 web/dist，不改源码）")
        subprocess.run(["npm", "run", "build"], cwd=ROOT / "web", env=clean_env(), check=True)
    if not (dist / "index.html").is_file():
        raise RuntimeError("web/dist/index.html 不存在")
    return dist


def prepare_staging(web_dist: Path) -> None:
    if STAGING.exists():
        shutil.rmtree(STAGING)
    STAGED_SRC.mkdir(parents=True)

    # 只复制 server/ 的源码与 go.mod；原始目录全程只读
    server_src = ROOT / "server"
    for item in server_src.iterdir():
        if item.name in {"users", "app.sock", "app.pid"} or item.suffix in {".exe", ".fpk"}:
            continue
        dst = STAGED_SRC / item.name
        if item.is_dir():
            shutil.copytree(item, dst)
        else:
            shutil.copy2(item, dst)

    desktop_cmd = STAGED_SRC / "cmd" / "desktop"
    www = desktop_cmd / "www"
    www.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / "main.go", desktop_cmd / "main.go")
    shutil.copytree(web_dist, www, dirs_exist_ok=True)
    diag = www / "diag.html"
    if diag.exists():
        diag.unlink()

    # 桌面壳新增的第三方依赖只进构建副本的 go.mod，绝不改动原始 server/go.mod。
    # 版本在此锁定；go.sum 由下方 go get 在副本内生成。
    subprocess.run(["go", "get", DESKTOP_WEBVIEW2_MODULE], cwd=STAGED_SRC,
                   env=clean_env(), check=True, capture_output=True)
    subprocess.run(["go", "mod", "tidy"], cwd=STAGED_SRC,
                   env=clean_env(), check=True, capture_output=True)

    # 护栏：构建副本内必须只有 go 源码、go.mod/sum 与静态资源，绝不含飞牛包目录
    forbidden = [p for p in STAGED_SRC.rglob("*") if p.suffix in {".fpk", ".exe", ".sock"}]
    if forbidden:
        raise RuntimeError(f"构建副本混入非源码文件: {forbidden}")


def pe_subsystem(path: Path) -> tuple[int, int]:
    """返回 PE 的 (machine, subsystem)，用于确认产物是 Windows 可执行文件。"""
    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise RuntimeError("产物不是有效的 Windows PE（缺少 MZ 头）")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off:pe_off + 4] != b"PE\0\0":
        raise RuntimeError("产物不是有效的 Windows PE（缺少 PE 签名）")
    machine = struct.unpack_from("<H", data, pe_off + 4)[0]
    opt_off = pe_off + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic not in (0x10B, 0x20B):
        raise RuntimeError(f"PE Optional Header magic 非法: {magic:#x}")
    subsystem = struct.unpack_from("<H", data, opt_off + 68)[0]
    return machine, subsystem


def run_selftest(exe: Path, arch: str) -> None:
    if arch != "amd64":
        print("==> 跳过自检：当前主机不是目标架构的 Windows（仅 amd64 本机可执行）")
        return
    tmp = STAGING / "selftest-data"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    print("==> 运行 exe --selftest（真实启动、静态资源释放、API 与加密存储链路）")
    subprocess.run([str(exe), "--selftest", "--data-dir", str(tmp)], env=clean_env(), check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 Windows 单文件桌面版 exe（隔离构建，不动 fnOS 工程）")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="产物路径")
    ap.add_argument("--arch", choices=("amd64", "arm64"), default="amd64", help="目标架构")
    ap.add_argument("--console", action="store_true", help="保留控制台窗口（默认 windowsgui 无黑框）")
    ap.add_argument("--build-web", action="store_true", help="强制重新构建前端产物")
    ap.add_argument("--no-selftest", action="store_true", help="构建后不运行 --selftest")
    args = ap.parse_args()

    if sys.platform != "win32" and not args.no_selftest:
        print("提示：非 Windows 主机不运行本机自检，可用 --no-selftest 显式关闭", file=sys.stderr)

    version = read_version()
    web_dist = ensure_web_dist(args.build_web)
    prepare_staging(web_dist)

    out = args.output if args.output.is_absolute() else ROOT / args.output
    out.parent.mkdir(parents=True, exist_ok=True)

    ldflags = f"-s -w -X main.appVersion={version}"
    if not args.console:
        ldflags += " -H=windowsgui"
    cmd = [
        "go", "build", "-trimpath", f"-ldflags={ldflags}",
        "-o", str(out), "./cmd/desktop",
    ]
    env = clean_env()
    env.update({"GOOS": "windows", "GOARCH": args.arch, "CGO_ENABLED": "0"})
    print(f"==> 隔离编译: GOOS=windows GOARCH={args.arch} version={version}")
    subprocess.run(cmd, cwd=STAGED_SRC, env=env, check=True)

    machine, subsystem = pe_subsystem(out)
    expected_machine = 0x8664 if args.arch == "amd64" else 0xAA64
    expected_subsystem = 3 if args.console else 2
    if machine != expected_machine or subsystem != expected_subsystem:
        raise RuntimeError(
            f"PE 校验失败: machine={machine:#x}（期望 {expected_machine:#x}）, "
            f"subsystem={subsystem}（期望 {expected_subsystem}）"
        )

    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"==> 产物: {out}")
    print(f"    size={out.stat().st_size} bytes  sha256={digest}")
    print(f"    PE machine={machine:#x} subsystem={subsystem} ({'GUI' if subsystem == 2 else 'CUI'})")

    if not args.no_selftest and sys.platform == "win32":
        run_selftest(out, args.arch)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"构建失败: {exc}", file=sys.stderr)
        raise SystemExit(1)
