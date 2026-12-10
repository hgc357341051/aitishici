#!/usr/bin/env python3
"""构建 fnOS 测试包：fnpack --nosign 出包后修正 tar header 权限。

背景（Windows 构建机专用）：
- fnpack 1.3.4-windows-amd64 读 Windows 文件属性，感知不到 Git Bash 的 chmod +x，
  包内所有文件写成 mode=0666、目录 0777。cmd/main 里的 [ ! -x "$APP_BIN" ]
  会在缺 x 位的 ELF 上确定性失败，装机后应用起不来。
- 官方文档未承诺安装器会自动补 x 位；Linux 版 fnpack 在原生 ext4 上可避免，
  但本机无 Linux 环境（WSL 被禁用），故在打包后修正归档 header。
- fnpack 会往包内 manifest 写 `checksum = md5(app.tgz 的 gzip 字节)`，
  内层 app.tgz 因权限修正重新压缩后字节变化，必须同步重算该值。

只改 tar header 的 mode 字段，不改任何文件内容；--nosign 包无签名/校验清单。

用法（在项目根执行）：
    python scripts/pack_fpk.py
    python scripts/pack_fpk.py --output dist/prompt-enhancer-x86-0.2.0.fpk
    python scripts/pack_fpk.py --no-permission-fix    # 保留 fnpack 原始 666（仅调试对比）
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FNPACK = ROOT / ".tools" / "fnpack.exe"
PKG_DIR = ROOT / "package"
DEFAULT_OUTPUT = ROOT / "dist" / "prompt-enhancer-x86-0.2.0.fpk"
RAW_NAME = "prompt-enhancer.fpk"  # fnpack 固定输出到 cwd 的文件名

# 需要可执行位的文件：生命周期脚本（相对外层）与 ELF（相对内层 app.tgz）
EXEC_OUTER = lambda name: name.startswith("cmd/") and not name.endswith("/")
EXEC_INNER = lambda name: name in ("server/prompt-enhancer-amd64", "server/prompt-enhancer-arm64")


def clone_info(info: tarfile.TarInfo, mode: int) -> tarfile.TarInfo:
    out = tarfile.TarInfo(info.name)
    out.size = info.size
    out.mode = mode
    out.mtime = 0  # 固定 mtime，保证 gzip 输出可复现
    out.type = info.type
    out.uid = 0
    out.gid = 0
    out.uname = ""
    out.gname = ""
    out.devmajor = 0
    out.devminor = 0
    return out


def desired_mode(name: str, is_dir: bool, exec_rule) -> int:
    if is_dir:
        return 0o755
    return 0o755 if exec_rule(name) else 0o644


def rewrite_tar(data: bytes, exec_rule, label: str) -> bytes:
    """解开 tar、修 mode、按 GNU_FORMAT 重写出 tar 字节。"""
    src = tarfile.open(fileobj=io.BytesIO(data), mode="r")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as dst:
        for info in src.getmembers():
            payload = src.extractfile(info).read() if info.isfile() else None
            mode = desired_mode(info.name, info.isdir(), exec_rule)
            dst.addfile(clone_info(info, mode), io.BytesIO(payload) if payload is not None else None)
    src.close()
    print(f"  {label}: {len(data)} -> {len(buf.getvalue())} bytes (mode 修正完成)")
    return buf.getvalue()


def update_checksum(manifest: bytes, appgz: bytes) -> bytes:
    """manifest 里的 checksum = md5(app.tgz 的 gzip 字节)。"""
    text = manifest.decode("utf-8")
    new_md5 = hashlib.md5(appgz).hexdigest()
    pattern = re.compile(r"(?m)^(checksum\s*=\s*)([0-9a-fA-F]{32})\s*$")
    if not pattern.search(text):
        raise RuntimeError("包内 manifest 未找到 checksum 行，拒绝猜测格式")
    replaced = pattern.sub(lambda m: m.group(1) + new_md5, text, count=1)
    print(f"  checksum 重算: {new_md5}")
    return replaced.encode("utf-8")


def build(output: Path, fix_permissions: bool) -> None:
    if not FNPACK.exists():
        raise RuntimeError(f"缺少 fnpack: {FNPACK}")
    if not (PKG_DIR / "manifest").exists():
        raise RuntimeError(f"缺少包目录: {PKG_DIR}")

    raw = ROOT / RAW_NAME
    if raw.exists():
        raw.unlink()
    print("1) fnpack build --nosign ...")
    proc = subprocess.run(
        [str(FNPACK), "build", "--nosign", "-d", "package"],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    if proc.returncode != 0 or not raw.exists():
        print(proc.stdout, proc.stderr, file=sys.stderr)
        raise RuntimeError(f"fnpack 失败，退出码 {proc.returncode}")
    fpk_bytes = raw.read_bytes()
    print(f"   fnpack 产出 {len(fpk_bytes)} bytes")

    outer = gzip.decompress(fpk_bytes)
    if not fix_permissions:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(fpk_bytes)
        raw.unlink()
        print(f"2) 跳过权限修正，直接输出 {output}")
        return

    print("2) 修正两层 tar header 权限 ...")
    tin = tarfile.open(fileobj=io.BytesIO(outer), mode="r")
    members = {}
    for info in tin.getmembers():
        members[info.name] = tin.extractfile(info).read() if info.isfile() else None
    tin.close()

    inner_tar = gzip.decompress(members["app.tgz"])
    new_inner_tar = rewrite_tar(inner_tar, EXEC_INNER, "app.tgz 内层")
    new_appgz = gzip.compress(new_inner_tar, mtime=0)
    members["app.tgz"] = new_appgz
    members["manifest"] = update_checksum(members["manifest"], new_appgz)

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as dst:
        for name, payload in members.items():
            # 目录项不在 members 里（extractfile 返回 None），按名字补目录 mode
            info = tarfile.TarInfo(name)
            info.size = len(payload) if payload is not None else 0
            info.type = tarfile.DIRTYPE if payload is None else tarfile.REGTYPE
            mode = desired_mode(name, payload is None, EXEC_OUTER)
            dst.addfile(clone_info(info, mode), io.BytesIO(payload) if payload is not None else None)
    new_fpk = gzip.compress(buf.getvalue(), mtime=0)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(new_fpk)
    raw.unlink()
    print(f"3) 输出 {output} ({len(new_fpk)} bytes)")


def verify(path: Path) -> bool:
    print("4) 回读校验 ...")
    t = tarfile.open(str(path), mode="r:gz")
    man = t.extractfile("manifest").read().decode("utf-8", "replace")
    appgz = t.extractfile("app.tgz").read()
    ok = True

    def check(label, cond, detail=""):
        nonlocal ok
        print(f"   {'PASS' if cond else 'FAIL'}  {label} {detail}")
        ok = ok and cond

    chk = re.search(r"checksum\s*=\s*([0-9a-f]{32})", man)
    check("checksum 与 app.tgz 一致", bool(chk) and chk.group(1) == hashlib.md5(appgz).hexdigest())
    desc = next((l for l in man.splitlines() if l.strip().startswith("desc")), "")
    check("desc 含完整 data URI", "data:image/webp;base64," in desc and len(desc) > 16000,
          f"(len={len(desc)})")

    outer_bad = [f"{m.name}={oct(m.mode)}" for m in t.getmembers()
                 if m.name.startswith("cmd/") and m.isfile() and m.mode != 0o755]
    check("cmd/* 均为 0755", not outer_bad, str(outer_bad[:3]))

    a = tarfile.open(fileobj=io.BytesIO(gzip.decompress(appgz)), mode="r")
    for bin_name in ("server/prompt-enhancer-amd64", "server/prompt-enhancer-arm64"):
        bin_info = next((m for m in a.getmembers() if m.name == bin_name), None)
        check(f"{bin_name} 为 0755", bool(bin_info) and bin_info.mode == 0o755,
              f"(mode={oct(bin_info.mode) if bin_info else 'MISSING'})")
    www = [m.name for m in a.getmembers() if m.name.startswith("www/") and m.isfile()]
    check("www 静态资源进包", any(n == "www/index.html" for n in www)
          and any(n == "www/reward-code.png" for n in www), f"({len(www)} files)")
    a.close()
    t.close()
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--no-permission-fix", action="store_true")
    args = ap.parse_args()
    build(args.output, not args.no_permission_fix)
    return 0 if verify(args.output) else 1


if __name__ == "__main__":
    sys.exit(main())
