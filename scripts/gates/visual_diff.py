#!/usr/bin/env python3
"""截图基线比对 —— V01–V05（纯标准库，含 PNG 解码）。

把「改完是不是变丑了」从主观判断变成 0–1 的分数。
只做比对，不做截图——截图交给浏览器（Playwright / 手动 / 系统截图），
这样不引入任何运行时依赖。

目录约定：
    .visual/baseline/<view>-<page>.png     已验收的基线（人确认过的）
    .visual/current/<view>-<page>.png      本次截图

用法:
    python3 visual_diff.py                      比对 baseline vs current
    python3 visual_diff.py --promote            把 current 提升为新基线（人确认后才跑）
    python3 visual_diff.py --min 0.985          自定义相似度下限
    python3 visual_diff.py --json

退出码: 0 全部达标 / 1 有退化 / 2 参数错误 / 3 没有基线（首次使用）

为什么用分块而不是逐像素：
    逐像素会被 1px 的字体渲染差异淹没（同一页面两次截图也能差 3%）。
    16×16 分块先求均值再比较，能忽略抗锯齿噪声，同时保留「某一块变空了」这种结构变化。
"""
from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path

BLOCK = 16
DEFAULT_MIN = 0.98
HOT = 0.06          # 单块平均差异超过 6% 记为「热区」


# ── PNG 解码（仅 8bit、非隔行，截图就是这个格式） ──────────────────────


def read_png(path: Path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("不是 PNG")
    pos, w, h, depth, ctype, interlace, idat = 8, 0, 0, 8, 6, 0, []
    while pos < len(data):
        (ln,) = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", body)
        elif typ == b"IDAT":
            idat.append(body)
        elif typ == b"IEND":
            break
        pos += 12 + ln

    if depth != 8 or interlace != 0:
        raise ValueError(f"只支持 8bit 非隔行 PNG（depth={depth} interlace={interlace}）")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if not channels:
        raise ValueError(f"不支持的 PNG 颜色类型 {ctype}")

    raw = zlib.decompress(b"".join(idat))
    stride = w * channels
    out = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if f == 0:
            pass
        elif f == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif f == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif f == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        else:
            raise ValueError(f"未知过滤类型 {f}")
        out[y * stride:(y + 1) * stride] = line
        prev = line

    return w, h, channels, out


def luma_grid(path: Path):
    w, h, ch, raw = read_png(path)
    gw, gh = max(1, w // BLOCK), max(1, h // BLOCK)
    acc = [[0.0] * gw for _ in range(gh)]
    for y in range(h):
        row = y * w * ch
        gy = min(gh - 1, y // BLOCK)
        for x in range(w):
            i = row + x * ch
            if ch >= 3:
                v = 0.2126 * raw[i] + 0.7152 * raw[i + 1] + 0.0722 * raw[i + 2]
            else:
                v = float(raw[i])
            acc[gy][min(gw - 1, x // BLOCK)] += v
    bx, by = BLOCK * BLOCK, 1.0
    for gy in range(gh):
        for gx in range(gw):
            acc[gy][gx] /= bx * by
    return gw, gh, acc


def compare(a: Path, b: Path):
    gw1, gh1, A = luma_grid(a)
    gw2, gh2, B = luma_grid(b)
    gw, gh = min(gw1, gw2), min(gh1, gh2)
    if gw == 0 or gh == 0:
        return 0.0, []

    total, hot = 0.0, []
    for y in range(gh):
        for x in range(gw):
            d = abs(A[y][x] - B[y][x]) / 255.0
            total += d
            if d > HOT:
                hot.append({"x": x * BLOCK, "y": y * BLOCK, "delta": round(d, 3)})
    mean = total / (gw * gh)
    score = max(0.0, 1.0 - mean)
    hot.sort(key=lambda r: -r["delta"])
    return round(score, 4), hot[:8]


def main(argv):
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv else Path.cwd()
    vdir = root / ".visual"
    base, cur = vdir / "baseline", vdir / "current"

    if not base.is_dir() or not any(base.glob("*.png")):
        print(f"[N/A] 没有基线（{base}）。首次使用：")
        print("      1) 把验收通过的截图放进 .visual/baseline/")
        print("      2) 命名约定：<视口>-<页面>.png，例如 390-home.png / 1440-home.png")
        print("      3) 之后再改页面，把新截图放 .visual/current/ 跑本脚本")
        return 3

    mn = DEFAULT_MIN
    if "--min" in argv:
        try:
            mn = float(argv[argv.index("--min") + 1])
        except (IndexError, ValueError):
            print("--min 需要 0–1 的小数")
            return 2

    bases = sorted(base.glob("*.png"))
    if "--promote" in argv:
        cur.mkdir(parents=True, exist_ok=True)
        moved = 0
        for p in sorted(cur.glob("*.png")):
            (base / p.name).write_bytes(p.read_bytes())
            moved += 1
        print(f"[OK] 已把 {moved} 张截图提升为新基线。")
        print("     提升前请确认：这些截图确实是你验收通过的版本。")
        return 0

    if not cur.is_dir() or not any(cur.glob("*.png")):
        print(f"[N/A] 没有本次截图（{cur}）。")
        print("      用浏览器按同样的视口与页面截一遍，文件名与基线一致。")
        return 3

    results, fails, missing = [], [], []
    for b in bases:
        c = cur / b.name
        if not c.exists():
            missing.append(b.name)
            continue
        try:
            score, hot = compare(b, c)
        except Exception as e:
            results.append({"page": b.name, "error": str(e)})
            fails.append(b.name)
            continue
        ok = score >= mn
        results.append({"page": b.name, "score": score, "hot": hot, "ok": ok})
        if not ok:
            fails.append(b.name)

    print(f"截图基线比对  baseline={len(bases)} 张  下限 {mn:.3f}\n")
    for r in results:
        if "error" in r:
            print(f"  [FAIL] {r['page']}  无法比对：{r['error']}")
            continue
        tag = "PASS" if r["ok"] else "FAIL"
        print(f"  [{tag}] {r['page']}  相似度 {r['score']:.4f}")
        if not r["ok"] and r["hot"]:
            spots = "、".join(f"({h['x']},{h['y']}) Δ{h['delta']:.2f}" for h in r["hot"][:4])
            print(f"         热区：{spots}")
    if missing:
        print(f"  未截：{'、'.join(missing)}（不算通过）")

    if "--json" in argv:
        print(json.dumps({"min": mn, "results": results, "missing": missing},
                         ensure_ascii=False, indent=2))

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 页退化或无法比对。")
        print("      确认是有意改动 → 改完后再跑 --promote；不是有意的 → 回退。")
        return 1
    if missing:
        print(f"[WARN] {len(missing)} 页没截，无法判定。")
    print("[PASS] 视觉无退化。" + ("（仍有页面未截）" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
