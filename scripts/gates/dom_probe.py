#!/usr/bin/env python3
"""DOM 度量采集协议 —— DP01–DP04（纯标准库，不依赖浏览器）。

为什么不做成"自动开浏览器"：
    这个包承诺零依赖。装 Playwright（约 300MB 带浏览器）会打破这个承诺，
    而且很多环境根本装不上。所以这里换一条路：
    **给出精确的采集脚本 + 校验格式 + 生成复核表**，浏览器由环境自己提供。

它解决三件事：
    1. 把「9 条需浏览器实测」从"知道要测"变成"照着跑就有数"
    2. 采到的数必须是 `visual_metrics_check.py --dom` 能直接吃的格式（DP02 校验）
    3. 采不到的部分，生成一张**带空格的复核表**——把那 6 遍人眼判断固定成流程（DP04）

用法:
    python3 dom_probe.py --emit          # 打印采集脚本（Playwright / CDP 两版）
    python3 dom_probe.py --check         # 校验 .design/metrics.json 完整性
    python3 dom_probe.py --sheet         # 生成 .design/REVIEW.md 复核表
    python3 dom_probe.py                 # check + sheet
    python3 dom_probe.py --selftest

退出码: 0 齐全 / 1 缺项 / 3 没有度量文件（还没采）
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

REQUIRED = {
    "margins": "左右边距（px）：{left, right}",
    "blankGaps": "节间空白带高度列表（px）",
    "emptyScreens": "填充度 <20% 的屏数",
    "colourShare": "非中性色占首屏面积比例（0–1）",
    "headlineLines": "首屏标题实际行数",
    "motionElements": "有 animation/transition 的元素数",
    "lopsided": "空侧 ≥42% 宽的小节数",
    "untitledSections": "≥30 词且 ≥200px 高、却没有标题的小节数",
}

EMIT_PY = '''#!/usr/bin/env python3
"""采集脚本（Playwright 版）。跑完会在 .design/metrics.json 写入
visual_metrics_check.py --dom 需要的全部字段。

装：pip install playwright && playwright install chromium
跑：python3 collect_dom.py http://localhost:3000
"""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"

JS = r"""() => {
  const out = {};
  const body = document.body;

  // 边距：正文容器相对视口的左右留白
  const blocks = [...document.querySelectorAll('main,p,section,article')].slice(0, 60);
  const lefts = blocks.map(e => e.getBoundingClientRect().left).filter(v => v > 0);
  const rights = blocks.map(e => innerWidth - e.getBoundingClientRect().right).filter(v => v > 0);
  const med = a => a.length ? a.sort((x,y)=>x-y)[Math.floor(a.length/2)] : 0;
  out.margins = { left: Math.round(med(lefts)), right: Math.round(med(rights)) };

  // 空白带：相邻小节之间的纯地面高度
  const secs = [...document.querySelectorAll('section')];
  out.blankGaps = secs.slice(1).map((s, i) =>
    Math.round(s.getBoundingClientRect().top - secs[i].getBoundingClientRect().bottom)
  ).filter(v => v > 0);

  // 空屏：逐屏看填充度
  let empty = 0;
  const H = innerHeight;
  for (let y = 0; y < document.body.scrollHeight; y += H) {
    const r = { top: y, bottom: y + H };
    const filled = [...document.querySelectorAll('img,svg,p,h1,h2,h3,button,table')]
      .some(e => { const b = e.getBoundingClientRect();
        return b.bottom > r.top && b.top < r.bottom && (b.width * b.height) > 0.2 * innerWidth * H; });
    if (!filled) empty++;
  }
  out.emptyScreens = empty;

  // 彩色占比：首屏非中性像素近似（用 background-color 面积估算）
  let colourArea = 0, total = innerWidth * H;
  const isNeutral = c => { const m = c.match(/\\d+/g); if (!m) return true;
    const [r,g,b] = m.map(Number); return Math.max(r,g,b) - Math.min(r,g,b) < 24; };
  [...document.querySelectorAll('*')].forEach(e => {
    const b = e.getBoundingClientRect();
    if (b.top > H) return;
    const bg = getComputedStyle(e).backgroundColor;
    if (bg && bg !== 'rgba(0, 0, 0, 0)' && !isNeutral(bg))
      colourArea += Math.min(b.width * b.height, total);
  });
  out.colourShare = Math.min(colourArea / total, 1);

  // 首屏标题行数
  const h1 = document.querySelector('h1');
  out.headlineLines = h1 ? Math.round(h1.getBoundingClientRect().height /
    parseFloat(getComputedStyle(h1).lineHeight || '1')) : 0;

  // 动效元素数
  out.motionElements = [...document.querySelectorAll('*')].filter(e => {
    const s = getComputedStyle(e);
    return (s.animationName && s.animationName !== 'none') ||
           (s.transitionDuration && s.transitionDuration !== '0s');
  }).length;

  // 单侧挤压：一节的文本在左半，右半 42% 以上为纯地面
  out.lopsided = secs.filter(s => {
    const b = s.getBoundingClientRect();
    const kids = [...s.querySelectorAll('p,h2,h3,li')];
    if (!kids.length) return false;
    const maxRight = Math.max(...kids.map(k => k.getBoundingClientRect().right));
    return (b.right - maxRight) > b.width * 0.42;
  }).length;

  // 无标题小节
  out.untitledSections = secs.filter(s => {
    const b = s.getBoundingClientRect();
    const words = (s.innerText || '').trim().split(/\\s+/).filter(Boolean).length;
    const hasHeading = !!s.querySelector('h1,h2,h3,h4');
    return words >= 30 && b.height >= 200 && !hasHeading;
  }).length;

  return out;
}"""

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w, h in ((1440, 900), (390, 844)):
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_timeout(1200)
        data = pg.evaluate(JS)
        out = Path(".design"); out.mkdir(exist_ok=True)
        name = "metrics.json" if w == 1440 else f"metrics-{w}.json"
        (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        print(f"{w}x{h} → .design/{name}")
    b.close()
'''

EMIT_CDP = '''// 采集脚本（浏览器控制台版，无需装任何东西）
// 用法：打开页面 → F12 → Console → 粘这段 → 回车 → 复制结果存成 .design/metrics.json

(() => {
  const H = innerHeight, secs = [...document.querySelectorAll('section')];
  const med = a => a.length ? a.sort((x,y)=>x-y)[Math.floor(a.length/2)] : 0;
  const blocks = [...document.querySelectorAll('main,p,section,article')].slice(0, 60);
  const lefts = blocks.map(e => e.getBoundingClientRect().left).filter(v => v > 0);
  const rights = blocks.map(e => innerWidth - e.getBoundingClientRect().right).filter(v => v > 0);
  const isNeutral = c => { const m = c.match(/\\d+/g); if (!m) return true;
    const [r,g,b] = m.map(Number); return Math.max(r,g,b) - Math.min(r,g,b) < 24; };

  let colourArea = 0, total = innerWidth * H, empty = 0;
  [...document.querySelectorAll('*')].forEach(e => {
    const b = e.getBoundingClientRect();
    if (b.top > H) return;
    const bg = getComputedStyle(e).backgroundColor;
    if (bg && bg !== 'rgba(0, 0, 0, 0)' && !isNeutral(bg))
      colourArea += Math.min(b.width * b.height, total);
  });
  for (let y = 0; y < document.body.scrollHeight; y += H) {
    const r = { top: y, bottom: y + H };
    const filled = [...document.querySelectorAll('img,svg,p,h1,h2,h3,button,table')]
      .some(e => { const b = e.getBoundingClientRect();
        return b.bottom > r.top && b.top < r.bottom && (b.width*b.height) > 0.2*innerWidth*H; });
    if (!filled) empty++;
  }
  const h1 = document.querySelector('h1');
  return {
    margins: { left: Math.round(med(lefts)), right: Math.round(med(rights)) },
    blankGaps: secs.slice(1).map((s,i) =>
      Math.round(s.getBoundingClientRect().top - secs[i].getBoundingClientRect().bottom)).filter(v=>v>0),
    emptyScreens: empty,
    colourShare: Math.min(colourArea / total, 1),
    headlineLines: h1 ? Math.round(h1.getBoundingClientRect().height /
      parseFloat(getComputedStyle(h1).lineHeight || '1')) : 0,
    motionElements: [...document.querySelectorAll('*')].filter(e => {
      const s = getComputedStyle(e);
      return (s.animationName && s.animationName !== 'none') ||
             (s.transitionDuration && s.transitionDuration !== '0s'); }).length,
    lopsided: secs.filter(s => {
      const b = s.getBoundingClientRect();
      const kids = [...s.querySelectorAll('p,h2,h3,li')];
      if (!kids.length) return false;
      return (b.right - Math.max(...kids.map(k => k.getBoundingClientRect().right))) > b.width*0.42;
    }).length,
    untitledSections: secs.filter(s => {
      const b = s.getBoundingClientRect();
      const words = (s.innerText||'').trim().split(/\\s+/).filter(Boolean).length;
      return words >= 30 && b.height >= 200 && !s.querySelector('h1,h2,h3,h4'); }).length
  };
})()
'''

# 6 遍人眼判断：脚本不假装能判，但把流程固定成空格
SHEET = """# 视觉复核表 —— {name}

> 机器能判的已经填好，剩下的**必须你自己看**。空着不填 = 未验证，不能写进交付说明。

## 一、机器采到的数（{src}）

| 指标 | 实测 | 判定线 |
|---|--:|---|
| 左右边距 | {left} / {right} px | 相等，且 ≥16px（手机 ≥12px） |
| 节间空白带 | {gaps} | 任一带 >40% 屏高即为「洞」 |
| 空屏数 | {empty} | ≥2 直接 P0 |
| 彩色占比 | {colour} | ≤12%（实测约 3%） |
| 首屏标题行数 | {lines} | ≤2 行 |
| 动效元素 | {motion} | ≥8（少于就是「页面几乎不动」） |
| 单侧挤压小节 | {lop} | ≥2 为 P1 |
| 无标题小节 | {unt} | ≥2 为 P0 |

## 二、六遍人眼判断（脚本判不了，请逐条填）

### 1. 一秒 → 五秒
一眼看到的是（一个词/一张图/一个物件）：`____________`
写「一个网站」就说明没有焦点。
五秒后能否说出：这是什么 / 给谁 / 下一步做什么？`能 / 不能`

### 2. 眯眼
页面能否还原成 **两三个大小差异明显的大块**？`能 / 不能`
若是一堆差不多大的小块 → 全是中景，没有主次。

### 3. 捂住 logo
把标题里的名词换成竞品的，这句话还成立吗？`成立 / 不成立`
成立 → 这个页面没有想法，回方向表重取。

### 4. 版式同质
逐节写一个词（分栏/列表/满幅/网格/陈述/索引）：
`hero=____ 第2节=____ 第3节=____ 第4节=____ 第5节=____ 第6节=____`
同一个词连着出现两次、或全页三次 → 模板露出来了。

### 5. 丰盛度
逐屏看：每屏是**一张排好的海报**，还是**一栏小字两边死地**？`海报 / 死地`
能否被误认成未完成的线框图？`能（=做得太少）/ 不能`

### 6. 对手与活物
贴上最近竞品的名字，这个想法还成立吗？`成立 / 不成立`
说出这一页的「活的东西」（访客能做什么 / 每次来有什么不同）：`____________`

## 三、结论（由上面推出来，不许直接写）

```
有任一 P0                  → 有阻断问题
P1 ≥3                      → 需返工
P1 ≤2 且无 P0              → 可用
只有 P2/P3 且第二节六遍都通过 → 好
```

评级：`____________`
未验证项（第二节留空的那几条）：`____________`
"""


def find_root(explicit=None) -> Path:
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
    return Path.cwd()


def load(root: Path):
    p = root / ".design" / "metrics.json"
    if not p.exists():
        return None, p
    try:
        return json.loads(p.read_text(encoding="utf-8")), p
    except Exception:
        return None, p


def check(root: Path):
    """DP02：格式必须能被 visual_metrics_check.py --dom 直接吃。"""
    data, path = load(root)
    if data is None:
        return None, path, [("DP01", f"没有 {path}（还没采）",
                             "先跑 dom_probe.py --emit 拿到采集脚本，跑完存到 .design/metrics.json")]

    issues = []
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        issues.append(("DP02", "缺字段：" + "、".join(missing),
                       "用 --emit 给的脚本采，它输出的键就是全部需要的"))
    m = data.get("margins") or {}
    for side in ("left", "right"):
        if side in m and not isinstance(m[side], (int, float)):
            issues.append(("DP02", f"margins.{side} 不是数字", "填像素数值，不要带单位"))
    if "colourShare" in data:
        v = data["colourShare"]
        if isinstance(v, (int, float)) and v > 1:
            issues.append(("DP03", f"colourShare={v} 像是百分数",
                           "要 0–1 的小数（12% 写 0.12）"))
    for k in ("blankGaps",):
        if k in data and not isinstance(data[k], list):
            issues.append(("DP02", f"{k} 应该是列表", "填 [120, 240] 这种数组"))
    return data, path, issues


def make_sheet(root: Path, data, path: Path) -> Path:
    name = root.name
    gaps = data.get("blankGaps") or []
    txt = SHEET.format(
        name=name, src=path.name,
        left=data.get("margins", {}).get("left", "?"),
        right=data.get("margins", {}).get("right", "?"),
        gaps=("无" if not gaps else f"{len(gaps)} 条，最大 {max(gaps)}px"),
        empty=data.get("emptyScreens", "?"),
        colour=f"{(data.get('colourShare') or 0) * 100:.1f}%",
        lines=data.get("headlineLines", "?"),
        motion=data.get("motionElements", "?"),
        lop=data.get("lopsided", "?"),
        unt=data.get("untitledSections", "?"),
    )
    out = root / ".design"
    out.mkdir(exist_ok=True)
    p = out / "REVIEW.md"
    p.write_text(txt, encoding="utf-8")
    return p


def selftest() -> int:
    ok = fails = 0

    def case(name, payload, expect=None):
        nonlocal ok, fails
        td = Path(tempfile.mkdtemp())
        try:
            if payload is not None:
                d = td / ".design"
                d.mkdir(parents=True)
                (d / "metrics.json").write_text(json.dumps(payload), encoding="utf-8")
            data, path, issues = check(td)
            codes = {i[0] for i in issues}
            good = (expect in codes) if expect else not issues
            if good:
                ok += 1
                print(f"  [OK]   {name}")
            else:
                fails += 1
                print(f"  [MISS] {name}  codes={sorted(codes)}")
        finally:
            shutil.rmtree(td, ignore_errors=True)

    FULL = {"margins": {"left": 24, "right": 24}, "blankGaps": [140],
            "emptyScreens": 0, "colourShare": 0.04, "headlineLines": 2,
            "motionElements": 12, "lopsided": 0, "untitledSections": 0}

    print("\n── dom_probe（DP01–DP03 + 干净样本）──")
    case("DP01 没有度量文件", None, "DP01")
    case("DP02 缺字段", {"margins": {"left": 24, "right": 24}}, "DP02")
    case("DP03 百分比写成 12", {**FULL, "colourShare": 12}, "DP03")
    case("完整数据必须全过", FULL, None)

    print(f"\n合计 {ok} 项通过，{fails} 项失败")
    if fails:
        print("[FAIL] 有规则失效或误报。")
        return 1
    print("[PASS] 全部规则的应报/不应报都成立。")
    return 0




# ── --approx：静态估算（不启动浏览器）──────────────────────────────
def approx(root: Path) -> dict:
    """把 8 项渲染度量**静态估**出来，并明确标注 approx。

    为什么做这个：原来这 8 项只能靠 Playwright 采，没有浏览器就永远"未跑"，
    等于 8 条规则永远不生效。这里用 CSS/HTML 做保守估算，**标注 approx 且值偏低置信**，
    让它们至少能被判一次；有浏览器时仍应以实测为准。

    估算不等于实测——`visual_metrics_check --dom` 会打印「估算值」提醒。
    """
    html_files = sorted(root.rglob("*.html"))
    css_files = sorted(list(root.rglob("*.css")) + list(root.rglob("*.wxss")))
    html = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in html_files)
    css = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in css_files)
    inline = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I))
    css = css + "\n" + inline

    # 先解开 var(--x)：不解析令牌，所有基于 exact 值的估算都会失效
    # （这个坑在明度层级、容器宽度上都踩过，这里一次性处理）
    _tok = {}
    for _m in re.finditer(r"(--[\w-]+)\s*:\s*([^;}]+)", css):
        _tok.setdefault(_m.group(1), _m.group(2).strip())
    for _ in range(3):
        def _sub(m):
            v = _tok.get(m.group(1), "")
            return v if v else m.group(0)
        css = re.sub(r"var\(\s*(--[\w-]+)\s*\)", _sub, css)

    def _px_in(v: str):
        return [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)px", v)]

    def px(sel_re, prop):
        # 选择器必须整体分组，否则 `a|b` 的或运算会把整条表达式拆开（实测报错）
        pat = rf"(?:{sel_re})[^{{}}]*\{{[^}}]*{prop}:\s*(\d+(?:\.\d+)?)px"
        vals = [float(x) for x in re.findall(pat, css) if x]
        return vals

    # 1 左右边距：容器 padding / body padding 的左右值
    side = px(r"\.wrap|\.container|body", "padding")
    margins = {"left": int(side[0]) if side else 24, "right": int(side[0]) if side else 24}

    # 2 节间空白带：section 的 padding 上下 + margin
    sec_pad = re.findall(r"section[^{}]*\{[^}]*padding:\s*([^;}]+)", css)
    gaps = []
    for v in sec_pad:
        nums = _px_in(v)
        if nums:
            gaps.append(int(max(nums)))

    # 3 空屏（填充度 <20%）：按每个 section 的可见字符数估
    secs = re.findall(r"<section\b.*?</section>", html, re.S | re.I)
    empty = 0
    for s in secs:
        text = re.sub(r"<[^>]+>", " ", s)
        chars = len(re.sub(r"\s+", "", text))
        if chars < 40:
            empty += 1

    # 4 彩色占首屏比例：CSS 里彩度高（非灰阶）的声明数 / 总声明数，按面积经验折半
    decls = re.findall(r"(?:background|color|border-color)\s*:\s*#([0-9a-fA-F]{3,8})", css)
    chroma = 0
    for h in decls:
        h = h if len(h) != 3 else "".join(c * 2 for c in h)
        try:
            r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        except Exception:
            continue
        if max(r, g, b) - min(r, g, b) >= 40:
            chroma += 1
    colour_share = round(min(0.5, (chroma / max(1, len(decls))) * 0.5), 2)

    # 5 首屏标题行数：h1 字数 ÷ 每行可容纳字数
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
    h1_text = re.sub(r"<[^>]+>", "", h1.group(1)).strip() if h1 else ""
    cont = px(r"\.wrap|\.container", "max-width")
    cont_w = cont[0] if cont else 1040
    fs = [float(x) for x in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", css)]
    h1_fs = max(fs) if fs else 48
    per_line = max(6, int(cont_w / (h1_fs * 0.95)))
    lines = max(1, -(-len(h1_text) // per_line))

    # 6 动效元素数：CSS 里有 transition/animation 的选择器在 HTML 中出现的次数
    anim_sel = re.findall(r"([^{}]+)\{[^}]*(?:transition|animation)\s*:", css)
    motion = 0
    for sel in anim_sel:
        for cls in re.findall(r"\.([\w-]+)", sel):
            motion += len(re.findall(rf'class="[^"]*\b{re.escape(cls)}\b', html))
    if not anim_sel:
        motion = 0

    # 7 单侧挤压：grid 列宽比极端（≥3:1）的小节数
    lopsided = 0
    for m in re.finditer(r"grid-template-columns:\s*([^;}]+)", css):
        nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)fr", m.group(1))]
        if len(nums) >= 2 and max(nums) / max(0.1, min(nums)) >= 3:
            lopsided += 1

    # 8 无标题小节：有内容但没有任何 h2/h3
    untitled = 0
    for s in secs:
        text = re.sub(r"<[^>]+>", " ", s)
        if len(re.sub(r"\s+", "", text)) >= 120 and not re.search(r"<h[23]\b", s, re.I):
            untitled += 1

    return {
        "approx": True,
        "source": "static-estimate（未渲染，低置信）",
        "margins": margins,
        "blankGaps": gaps[:8],
        "emptyScreens": empty,
        "colourShare": colour_share,
        "headlineLines": lines,
        "motionElements": motion,
        "lopsided": lopsided,
        "untitledSections": untitled,
    }


def main(argv):
    args = argv[1:]
    if "--selftest" in args:
        return selftest()

    root = find_root(args[args.index("--root") + 1] if "--root" in args else None)

    if "--approx" in args:
        data = approx(root)
        out = root / ".design"
        out.mkdir(parents=True, exist_ok=True)
        fp = out / "metrics.json"
        fp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"DOM 度量（静态估算）root={root}")
        for k, v in data.items():
            if k in ("approx", "source"):
                continue
            print(f"  {k:<18} {v}")
        print(f"\n[NOTE] 这是**估算**，不是渲染实测。有浏览器时请用 --emit 采真值覆盖。")
        print(f"  已写入 {fp.relative_to(root).as_posix()}")
        print("  下一步：python3 scripts/gates/visual_metrics_check.py --dom .design/metrics.json")
        return 0

    if "--emit" in args:
        print("=== Playwright 版（能自动跑，需要装浏览器）===\n")
        print(EMIT_PY)
        print("\n=== 控制台版（不装任何东西，手动粘一次）===\n")
        print(EMIT_CDP)
        print("\n采完存成 .design/metrics.json，然后：")
        print("  python3 dom_probe.py --check")
        print("  python3 scripts/gates/visual_metrics_check.py --dom .design/metrics.json")
        return 0

    data, path, issues = check(root)
    if data is None:
        print(f"DOM 度量  root={root}")
        print(f"[SKIP] {issues[0][1]}")
        print(f"       {issues[0][2]}")
        return 3

    sheet = make_sheet(root, data, path) if "--check" not in args else None

    if "--json" in args:
        print(json.dumps({"root": str(root), "missing": [i for i in issues],
                          "sheet": str(sheet) if sheet else None},
                         ensure_ascii=False, indent=2))
        return 1 if issues else 0

    print(f"DOM 度量  root={root}  ← {path}")
    if issues:
        print(f"\n[FAIL] {len(issues)} 处")
        for c, s, fix in issues:
            print(f"  [{c}] {s}")
            print(f"        修：{fix}")
        return 1

    print("\n[PASS] 8 个字段齐全，格式可直接喂给 visual_metrics_check.py --dom")
    if sheet:
        print(f"复核表已生成：{sheet}")
        print("  ↑ 六遍人眼判断在那里留了空格，脚本不替你填")
    print("\n下一步：")
    print("  python3 scripts/gates/visual_metrics_check.py --dom .design/metrics.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
