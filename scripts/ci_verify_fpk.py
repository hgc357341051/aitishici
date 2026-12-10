#!/usr/bin/env python3
"""CI 产物校验：只对「用户拿到手能不能装机」负责，出错即非零退出。

Linux 原生 fnpack 在 ext4/overlayfs 上能读到真实执行位，无需 pack_fpk.py 的
tar header 权限修正；本校验覆盖 pack_fpk.py verify() 的同款判据，确保
Linux 原生包与 Windows 修正包在关键项上等价。

单包双二进制形态：一个 .fpk 的 app.tgz 内同时含 server/prompt-enhancer-amd64
与 server/prompt-enhancer-arm64 两个 ELF，manifest platform=all，运行期由
cmd/main 按 `uname -m` 选择。除权限/存在性外，还校验每个二进制的 ELF
e_machine 字段（amd64 文件必须 EM_X86_64=62，arm64 文件必须 EM_AARCH64=183），
防止 GOARCH 配错仍出包——装到目标机上才炸的成本高两个数量级。

用法：
    python3 scripts/ci_verify_fpk.py <fpk> --version <ver> [--platform all]
                                      [--require-signature]

检查项（任一 FAIL 即 return 1，阻断上传 Release）：
  1. 文件存在且大小 > 0
  2. 外层是 gzip+tar，含 manifest 与 app.tgz
  3. 包内 manifest checksum == md5(app.tgz 的 gzip 字节)（fnpack 写入）
  4. 包内 manifest platform == all（固定）/ version 与期望一致
  5. desc 完整 data URI（防分号截断导致赞赏码丢失）
  6. cmd/* 全部 0755（生命周期脚本可执行）
  7. app.tgz 内两个 server 二进制：存在、0755、\\x7fELF magic、ELFCLASS64、
     e_machine 与文件名架构一致（62=x86_64，183=aarch64）
  8. www 静态资源进包
  9. --require-signature（CI 发布包必查，本地未签名构建不加）：
     外层含 META-INF/signature.json、META-INF/checksums.json、
     META-INF/developer.crt 三件且均非空——fnpack 官方签名产物三件套，
     --nosign 包没有，官方开发者平台拒收未签名包（ADR-0009）
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path

# 两个二进制与期望的 ELF e_machine（little-endian 2 字节，ELF64 header 偏移 18）
BINARIES = [
    ("server/prompt-enhancer-amd64", 62),    # EM_X86_64
    ("server/prompt-enhancer-arm64", 183),   # EM_AARCH64
]
ELF_MAGIC = b"\x7fELF"
ELFCLASS64 = 2


def elf_machine(data: bytes) -> tuple[bool, int | None, str]:
    """解析 ELF header 的 e_machine。返回 (解析成功, machine, 失败原因)。"""
    if len(data) < 20:
        return False, None, f"文件太短({len(data)}B)，不可能是合法 ELF"
    if data[:4] != ELF_MAGIC:
        return False, None, "缺少 \\x7fELF magic（非 ELF 文件）"
    ei_class = data[4]
    if ei_class != ELFCLASS64:
        return False, None, f"非 64 位 ELF (EI_CLASS={ei_class})，GOARCH 可能配错"
    machine = int.from_bytes(data[18:20], "little")
    return True, machine, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fpk", type=Path)
    ap.add_argument("--version", required=True)
    ap.add_argument("--platform", default="all", choices=["all"],
                    help="单包双二进制形态固定为 all（默认）")
    ap.add_argument("--require-signature", action="store_true",
                    help="校验官方签名三件套（META-INF/signature.json / checksums.json / "
                         "developer.crt 均存在且非空）；本地未签名构建不加此开关")
    args = ap.parse_args()

    ok = True

    def check(label: str, cond: bool, detail: str = "") -> bool:
        nonlocal ok
        print(f"{'PASS' if cond else 'FAIL'}  {label} {detail}")
        ok = ok and bool(cond)
        return bool(cond)  # 必须返回：双二进制循环依赖它决定是否 continue 深检

    check("产物存在", args.fpk.is_file())
    if not args.fpk.is_file():
        return 1
    size = args.fpk.stat().st_size
    check("产物大小 > 0", size > 0, f"({size} bytes)")
    if size == 0:
        return 1

    try:
        outer = tarfile.open(str(args.fpk), mode="r:gz")
    except Exception as exc:  # noqa: BLE001 - 校验脚本需吞掉任何解析异常并判 FAIL
        print(f"FAIL 外层 gzip/tar 无法解析: {exc}", file=sys.stderr)
        return 1

    names = outer.getnames()
    check("外层含 manifest", "manifest" in names)
    check("外层含 app.tgz", "app.tgz" in names)
    if "manifest" not in names or "app.tgz" not in names:
        outer.close()
        return 1

    man = outer.extractfile("manifest").read().decode("utf-8", "replace")
    appgz = outer.extractfile("app.tgz").read()

    # 3) checksum = md5(app.tgz gzip 字节)，与 pack_fpk.py update_checksum 同口径
    chk = re.search(r"(?m)^checksum\s*=\s*([0-9a-fA-F]{32})\s*$", man)
    actual_md5 = hashlib.md5(appgz).hexdigest()
    check("checksum 与 app.tgz 一致",
          bool(chk) and chk.group(1).lower() == actual_md5,
          f"(包内={chk.group(1) if chk else 'MISSING'} 实测={actual_md5})")

    # 4) platform 固定 all / version 与 tag 一致
    pm = re.search(r"(?m)^platform\s*=\s*(\S+)\s*$", man)
    vm = re.search(r"(?m)^version\s*=\s*(\S+)\s*$", man)
    check(f"platform == {args.platform}",
          bool(pm) and pm.group(1) == args.platform,
          f"(包内={pm.group(1) if pm else 'MISSING'})")
    check(f"version == {args.version}",
          bool(vm) and vm.group(1) == args.version,
          f"(包内={vm.group(1) if vm else 'MISSING'})")

    # 5) desc 完整性：分号截断会让赞赏码消失
    # fnpack 会把 manifest 规范化为 `desc<空格填充>= value`，故用 \s* 匹配键后的填充空格，
    # 不能写死 startswith("desc=")（源 manifest 是 desc= 无填充，包内是有填充）。
    dm = re.search(r"(?m)^desc\s*=\s*(.+)$", man)
    desc = dm.group(1) if dm else ""
    check("desc 含完整 data URI（未被分号截断）",
          "data:image/webp;base64," in desc and len(desc) > 16000,
          f"(len={len(desc)})")

    # 6) 外层 cmd/* 生命周期脚本 0755
    bad = [f"{m.name}={oct(m.mode & 0o777)}" for m in outer.getmembers()
           if m.name.startswith("cmd/") and m.isfile() and (m.mode & 0o777) != 0o755]
    check("cmd/* 均为 0755", not bad, str(bad[:3]))

    # 9) 官方签名三件套：只在外层 tar 上查（fnpack 把 META-INF/ 写在 fpk 外层，
    #    与 manifest/app.tgz 同级）。仅 CI 发布包启用；未启用时跳过，行为不变。
    if args.require_signature:
        SIGNATURE_FILES = (
            "META-INF/signature.json",
            "META-INF/checksums.json",
            "META-INF/developer.crt",
        )
        for sig in SIGNATURE_FILES:
            if sig in names:
                sig_size = len(outer.extractfile(sig).read())
                check(f"签名件 {sig} 存在且非空", sig_size > 0, f"({sig_size} bytes)")
            else:
                check(f"签名件 {sig} 存在且非空", False,
                      "(缺失——fpk 未签名（--nosign）或签名未写入 META-INF/)")

    # 7) 内层 app.tgz：双二进制存在 + 0755 + ELF 架构校验 + www 资源进包
    try:
        inner = tarfile.open(fileobj=io.BytesIO(gzip.decompress(appgz)), mode="r")
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL 内层 app.tgz 无法解析: {exc}", file=sys.stderr)
        outer.close()
        return 1
    members = {m.name: m for m in inner.getmembers()}
    for bin_name, expect_machine in BINARIES:
        info = members.get(bin_name)
        if not check(f"{bin_name} 存在", info is not None):
            continue
        if not check(f"{bin_name} 为 0755", (info.mode & 0o777) == 0o755,
                     f"(mode={oct(info.mode & 0o777)})"):
            continue
        data = inner.extractfile(info).read()
        parsed, machine, why = elf_machine(data)
        if not check(f"{bin_name} 是合法 64 位 ELF", parsed, f"({why})" if not parsed else ""):
            continue
        check(f"{bin_name} e_machine == {expect_machine}"
              + ("(EM_X86_64)" if expect_machine == 62 else "(EM_AARCH64)"),
              machine == expect_machine,
              f"(实际={machine})")
    www = [n for n in members if n.startswith("www/") and members[n].isfile()]
    check("www 静态资源进包",
          any(n == "www/index.html" for n in www), f"({len(www)} files)")
    inner.close()
    outer.close()

    if not ok:
        print("产物校验失败：禁止上传 Release", file=sys.stderr)
        return 1
    print(f"产物校验通过: {args.fpk.name} ({size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
