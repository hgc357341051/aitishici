#!/usr/bin/env python3
"""CI 发布前置：精确改写 package/manifest 的 version / platform 两行。

关键约束（不可违反）：
- desc 行是反引号包裹的 ~16KB data URI，内含 `;base64` 分号与图片字节。
  fnpack 的 INI 解析器会把未包裹的分号当注释；绝不能重写/去引号/改写成双引号。
  本脚本只按行匹配 ^version= / ^platform=，其余行（尤其 desc）原样保留。
- 必须在前端 build 之前调用：web/vite.config.ts 的 manifestVersion() 在 build
  阶段读 package/manifest 注入 __APP_VERSION__，顺序反了会烧进错误版本号。

带回读自检：改错即非零退出（fail loud，不静默发布错版本）。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "package" / "manifest"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True, help="从 tag 推导的版本号，如 0.2.1")
    ap.add_argument("--platform", required=True, choices=["x86", "arm"],
                    help="架构标识：amd64->x86, arm64->arm")
    args = ap.parse_args()

    if not MANIFEST.exists():
        print(f"FAIL 缺少 manifest: {MANIFEST}", file=sys.stderr)
        return 1

    text = MANIFEST.read_text(encoding="utf-8")
    ver_re = re.compile(r"(?m)^version=.*$")
    plat_re = re.compile(r"(?m)^platform=.*$")
    if not ver_re.search(text):
        print("FAIL manifest 未找到 version= 行，拒绝猜测格式", file=sys.stderr)
        return 1
    if not plat_re.search(text):
        print("FAIL manifest 未找到 platform= 行，拒绝猜测格式", file=sys.stderr)
        return 1

    desc_before = next((ln for ln in text.splitlines() if ln.startswith("desc=")), "")
    new_text = ver_re.sub(lambda _: f"version={args.version}", text, count=1)
    new_text = plat_re.sub(lambda _: f"platform={args.platform}", new_text, count=1)
    desc_after = next((ln for ln in new_text.splitlines() if ln.startswith("desc=")), "")
    if desc_before != desc_after:
        print("FAIL desc 行被意外改动，终止", file=sys.stderr)
        return 1

    MANIFEST.write_text(new_text, encoding="utf-8")

    # 回读自检：只接受精确匹配，避免写入被吞或格式漂移
    check = MANIFEST.read_text(encoding="utf-8")
    ok = True

    def ck(label: str, cond: bool) -> None:
        nonlocal ok
        print(f"{'PASS' if cond else 'FAIL'}  {label}")
        ok = ok and bool(cond)

    ck(f"version={args.version}",
       re.search(r"(?m)^version=" + re.escape(args.version) + r"\s*$", check) is not None)
    ck(f"platform={args.platform}",
       re.search(r"(?m)^platform=" + re.escape(args.platform) + r"\s*$", check) is not None)
    ck("desc data URI 未损坏（含 base64 且长度 > 16000）",
       "data:image/webp;base64," in check and len(desc_after) > 16000)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
