#!/usr/bin/env python3
"""真实渲染采集：把「猜」换成「量」。

为什么要有这个：
    之前那 8 项 DOM 度量只能靠正则估算（`--approx`），估出来的值经常离谱——
    比如把 `max-width:1120px` 当字号、只数到 1 级明度。
    而那五个设计项目之所以好看，靠的是**看一眼真实页面再改**。

    这个脚本用 Playwright 打开页面，用真实几何与计算样式量八项，
    并额外给出「左沿位置数 / 水平溢出 / 真实对比度」这些正则永远猜不准的东西。

用法:
    python3 dom_probe.py --render                 # 量当前目录，写 .design/metrics.json
    python3 dom_probe.py --render --root <项目>
    python3 dom_probe.py --shot out.png           # 顺带存一张整页截图（给能看图的人/模型看）

依赖: playwright（可选）
OPTIONAL_DEP: playwright。没装就用 --approx 的静态估算，二者输出同一份 JSON 结构。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

JS = r"""
() => {
  const px = v => parseFloat(v) || 0;
  const de = document.documentElement;
  const body = document.body;
  const vw = window.innerWidth, vh = window.innerHeight;

  // 主内容容器：优先 .wrap/.container，否则取 body 第一个块
  const wrap = document.querySelector('.wrap, .container, .page, main') || body;

  // ── 1 左右边距 ──
  const wr = wrap.getBoundingClientRect();
  const margins = { left: Math.round(wr.left), right: Math.round(vw - wr.right) };

  // ── 2 节间空白带 ──
  const secs = [...document.querySelectorAll('section, [data-section]')];
  const gaps = [];
  for (let i = 1; i < secs.length; i++) {
    const a = secs[i - 1].getBoundingClientRect(), b = secs[i].getBoundingClientRect();
    const g = Math.round(b.top - a.bottom);
    if (g > 0) gaps.push(g);
  }

  // ── 3 空屏：按视口高度切带，算每带里的可见文字量 ──
  const textLen = (el) => (el.innerText || '').replace(/\s+/g, '').length;
  let emptyScreens = 0;
  const H = Math.max(1, Math.ceil(de.scrollHeight / vh));
  for (let i = 0; i < H; i++) {
    let chars = 0;
    for (const el of body.querySelectorAll('h1,h2,h3,p,li,td,button,a')) {
      const r = el.getBoundingClientRect();
      const top = r.top + window.scrollY;
      if (top + r.height < i * vh || top > (i + 1) * vh) continue;
      chars += textLen(el);
    }
    if (chars < 40) emptyScreens++;
  }

  // ── 4 彩色面积占比：非中性背景元素的面积 / 页面总面积 ──
  const isChroma = (c) => {
    const m = c.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
    if (!m) return false;
    const [r, g, b] = [+m[1], +m[2], +m[3]];
    return (Math.max(r, g, b) - Math.min(r, g, b)) >= 40;
  };
  let chromaArea = 0, total = Math.max(1, de.scrollWidth * de.scrollHeight);
  for (const el of body.querySelectorAll('*')) {
    const bg = getComputedStyle(el).backgroundColor;
    if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent' && isChroma(bg)) {
      const r = el.getBoundingClientRect();
      chromaArea += Math.max(0, r.width) * Math.max(0, r.height);
    }
  }
  const colourShare = Math.min(1, +(chromaArea / total).toFixed(2));

  // ── 5 首屏标题行数 ──
  const h1 = document.querySelector('h1');
  let headlineLines = 0;
  if (h1) {
    const cs = getComputedStyle(h1);
    const lh = px(cs.lineHeight) || px(cs.fontSize) * 1.2 || 1;
    headlineLines = Math.max(1, Math.round(h1.getBoundingClientRect().height / lh));
  }

  // ── 6 动效元素数 ──
  let motionElements = 0;
  for (const el of body.querySelectorAll('*')) {
    const cs = getComputedStyle(el);
    if ((cs.transitionDuration && cs.transitionDuration !== '0s') ||
        (cs.animationName && cs.animationName !== 'none')) motionElements++;
  }

  // ── 7 单侧挤压：内容只占一侧的小节 ──
  let lopsided = 0;
  for (const s of secs) {
    const kids = [...s.children].filter(e => e.getBoundingClientRect().height > 0);
    if (!kids.length) continue;
    let minL = 1e9, maxR = -1e9;
    for (const k of kids) {
      const r = k.getBoundingClientRect();
      minL = Math.min(minL, r.left); maxR = Math.max(maxR, r.right);
    }
    const occupied = (maxR - minL) / vw;
    if (occupied > 0 && occupied < 0.58) lopsided++;
  }

  // ── 8 无标题小节 ──
  let untitledSections = 0;
  for (const s of secs) {
    if (textLen(s) >= 120 && !s.querySelector('h1,h2,h3')) untitledSections++;
  }

  // ── 额外：左沿位置数（判「是不是一个个摆上去的」） ──
  const lefts = new Set();
  for (const el of body.querySelectorAll('h1,h2,h3,p,li,figure,table')) {
    const r = el.getBoundingClientRect();
    if (r.width > 40 && r.height > 0) lefts.add(Math.round(r.left / 4) * 4);
  }

  // ── 额外：水平溢出（窄屏最常翻车） ──
  const overflowX = de.scrollWidth - vw;


  // ── 额外：标题最后一行有几个字（孤字/拆词是最刺眼的问题） ──
  let headlineTailChars = 0, headlineWordSplit = false;
  if (h1) {
    const r = document.createRange();
    const node = h1.firstChild;
    if (node && node.nodeType === 3) {
      const txt = node.textContent;
      const ys = [];
      for (let i = 0; i < txt.length; i++) {
        r.setStart(node, i); r.setEnd(node, i + 1);
        const rect = r.getBoundingClientRect();
        if (rect.height > 0) ys.push({ i, y: Math.round(rect.top), ch: txt[i] });
      }
      if (ys.length) {
        const lastY = Math.max(...ys.map(o => o.y));
        const tail = ys.filter(o => o.y === lastY).map(o => o.ch).join('');
        headlineTailChars = tail.replace(/\s/g, '').length;
        // 末行以「，、的」这类不能落行的字开头 → 断行难看
        headlineWordSplit = /^[，。、；：？！）】》”’]/.test(tail.trim());
      }
    }
  }

  // ── 额外：首屏内容横向覆盖率（一侧大片空白是最常见的"没做完"） ──
  let firstScreenFill = 0;
  {
    let minL = 1e9, maxR = -1e9;
    for (const el of body.querySelectorAll('h1,h2,p,a,button,img,svg,figure,section')) {
      const r = el.getBoundingClientRect();
      if (r.height <= 0 || r.top > vh) continue;
      minL = Math.min(minL, r.left); maxR = Math.max(maxR, r.right);
    }
    if (maxR > minR_ok(minL)) firstScreenFill = +(((maxR - minL) / vw)).toFixed(2);
  }
  function minR_ok(v) { return v < 1e8 ? v : 0; }

  // ── 额外：强调色可见度（太小 = 等于没有强调色） ──
  let accentShare = 0;
  {
    const acc = getComputedStyle(de).getPropertyValue('--accent').trim();
    const toRgb = (h) => {
      h = h.replace('#','');
      if (h.length === 3) h = h.split('').map(c => c + c).join('');
      if (h.length < 6) return null;
      return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16)];
    };
    const a = toRgb(acc);
    if (a) {
      let area = 0;
      for (const el of body.querySelectorAll('*')) {
        const cs = getComputedStyle(el);
        const bg = cs.backgroundColor.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        const fg = cs.color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        const close = (m) => m && Math.abs(+m[1]-a[0]) + Math.abs(+m[2]-a[1]) + Math.abs(+m[3]-a[2]) < 60;
        if (close(bg) || close(fg)) {
          const r = el.getBoundingClientRect();
          if (r.top < vh * 2) area += Math.max(0, r.width) * Math.max(0, r.height);
        }
      }
      accentShare = +Math.min(1, area / (vw * vh)).toFixed(3);
    }
  }

  return {
    margins, blankGaps: gaps.slice(0, 8), emptyScreens, colourShare,
    headlineLines, motionElements, lopsided, untitledSections,
    leftEdges: [...lefts].sort((a, b) => a - b).slice(0, 8),
    headlineTailChars, headlineWordSplit, firstScreenFill, accentShare,
    overflowX,
    pageHeight: de.scrollHeight,
    approx: false,
    source: 'playwright-render',
  };
}
"""


def render(root: Path, shot: str | None = None) -> dict:
    from playwright.sync_api import sync_playwright  # 可选依赖，缺了由调用方回落

    html = None
    for name in ("index.html", "home.html"):
        if (root / name).exists():
            html = root / name
            break
    if html is None:
        cands = sorted(root.glob("*.html"))
        if not cands:
            raise FileNotFoundError("目录里没有 html")
        html = cands[0]

    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            # 桌面
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.goto(html.resolve().as_uri(), wait_until="load")
            pg.wait_for_timeout(120)
            out = pg.evaluate(JS)
            if shot:
                pg.screenshot(path=shot, full_page=True)
            # 手机：只测溢出
            pg2 = b.new_page(viewport={"width": 390, "height": 844})
            pg2.goto(html.resolve().as_uri(), wait_until="load")
            pg2.wait_for_timeout(120)
            out["overflowXMobile"] = pg2.evaluate(
                "() => document.documentElement.scrollWidth - window.innerWidth")
        finally:
            b.close()
    return out


def main(argv):
    args = argv[1:]
    root = Path(args[args.index("--root") + 1]) if "--root" in args else Path.cwd()
    shot = None
    if "--shot" in args:
        i = args.index("--shot")
        shot = args[i + 1] if i + 1 < len(args) else "shot.png"

    try:
        data = render(root.resolve(), shot)
    except Exception as e:
        print(f"[SKIP] 渲染不可用（{type(e).__name__}: {str(e)[:60]}）")
        print("       改用静态估算：python3 dom_probe.py --approx --root <项目>")
        return 3

    d = root / ".design"
    d.mkdir(parents=True, exist_ok=True)
    fp = d / "metrics.json"
    fp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"DOM 度量（真实渲染）root={root}")
    for k in ("margins", "blankGaps", "emptyScreens", "colourShare", "headlineLines",
              "motionElements", "lopsided", "untitledSections", "leftEdges",
              "overflowX", "overflowXMobile", "pageHeight",
              "headlineTailChars", "headlineWordSplit", "firstScreenFill", "accentShare"):
        if k in data:
            print(f"  {k:<18} {data[k]}")
    print(f"\n  已写入 {fp}")
    if shot:
        print(f"  截图 {shot}（整页，可直接看）")
    print("  下一步：python3 scripts/gates/visual_metrics_check.py --dom .design/metrics.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
