#!/usr/bin/env python3
"""WorkBuddy 专家包官方规范检查 —— O01–O18（纯标准库）。

官方校验器只查 36 项硬错误；但「上架后成员名不显示」「主理人缺 SOP」
这类问题它不一定拦得住。这个脚本把四份规范文档（plugin-json / agent-md /
team / avatar）里**可机器判定的条款**全部落成检查。

用法:
    python3 spec_official_check.py
    python3 spec_official_check.py --root <专家包目录>
    python3 spec_official_check.py --json

退出码: 0 全过 / 1 有不合规 / 2 参数错误
"""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

GENERIC_TITLES = {"主理人", "团长", "team lead", "teamlead", "manager", "专家", "助手"}
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# 平台资产 ID 形态：git:<repo>:<agent>（平台分配，不允许改）
ASSET_ID = re.compile(r"^[a-z0-9_.-]+:[^:]+:[^:]+$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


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


def frontmatter(p: Path) -> dict:
    """只解析顶层标量 + 一层嵌套（displayName/profession）。"""
    txt = p.read_text("utf-8", errors="ignore")
    m = re.match(r"^---\n(.*?)\n---", txt, re.S)
    if not m:
        return {}
    out, cur = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.match(r"^\s{2,}\S", line) and cur:
            k, _, v = line.strip().partition(":")
            out.setdefault(cur, {})[k.strip()] = v.strip().strip('"\'')
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip().strip('"\'')
        if v:
            out[k] = v
            cur = None
        else:
            out[k] = {}
            cur = k
    return out


def png_size(p: Path):
    d = p.read_bytes()
    if d[:8] != b"\x89PNG\r\n\x1a\n" or len(d) < 24:
        return None
    return struct.unpack(">II", d[16:24])


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    print(f"官方规范检查  root={root}\n")

    fails, warns = [], []

    def F(code, msg):
        fails.append(f"{code}  {msg}")

    def W(code, msg):
        warns.append(f"{code}  {msg}")

    pj_path = root / ".codebuddy-plugin" / "plugin.json"
    if not pj_path.exists():
        print("[FAIL] O01  找不到 .codebuddy-plugin/plugin.json")
        return 1
    pj = json.loads(pj_path.read_text("utf-8"))

    # O01 必填
    for k in ("name", "version", "description", "expertType", "agentName"):
        if not pj.get(k):
            F("O01", f"plugin.json 缺必填字段 {k}")
    if pj.get("expertType") not in ("agent", "team"):
        F("O01", f"expertType 非法：{pj.get('expertType')}")

    # O02 name / plugin 一致 + kebab-case
    name = pj.get("name", "")
    if not (KEBAB.match(name) or ASSET_ID.match(name)):
        F("O02", f"name「{name}」既不是 kebab-case，也不是平台资产 ID（git:<repo>:<agent>）")
    # plugin 是技能命名空间，必须是 slug；允许与 name 不同
    if not KEBAB.match(pj.get("plugin", "")):
        F("O02", f"plugin「{pj.get('plugin')}」必须是 kebab-case slug")

    # O03 语义化版本
    if not SEMVER.match(pj.get("version", "")):
        F("O03", f"version「{pj.get('version')}」不是 MAJOR.MINOR.PATCH")

    # O04 agents 列表
    declared = [Path(a).name for a in pj.get("agents", [])]
    missing = [a for a in pj.get("agents", []) if not (root / a).exists()]
    if missing:
        F("O04", f"agents 声明的文件不存在：{'、'.join(missing)}")
    actual = sorted(p.name for p in (root / "agents").glob("*.md")) if (root / "agents").is_dir() else []
    extra = sorted(set(actual) - set(declared))
    if extra:
        W("O04", f"agents/ 下有未声明的文件：{'、'.join(extra)}")

    # O05–O08 逐个 agent
    lead_id = pj.get("agentName", "")
    for name in declared:
        p = root / "agents" / name
        if not p.exists():
            continue
        fm = frontmatter(p)
        for k in ("name", "description", "displayName", "profession", "maxTurns"):
            if k not in fm:
                F("O05", f"{name} frontmatter 缺 {k}")
        for k in ("displayName", "profession"):
            v = fm.get(k)
            if isinstance(v, dict) and not (v.get("en") and v.get("zh")):
                F("O05", f"{name} {k} 需要 en/zh 双值")
        if "tools" in fm:
            F("O06", f"{name} frontmatter 不得声明 tools（权限由系统分配）")
        if fm.get("name") != p.stem:
            F("O07", f"{name} frontmatter.name「{fm.get('name')}」与文件名不一致")
        mt = fm.get("maxTurns")
        if mt:
            try:
                v = int(mt)
                if p.stem == lead_id and v < 150:
                    W("O05", f"主理人 maxTurns={v}，规范建议 150–200")
                if p.stem != lead_id and v > 100:
                    W("O05", f"{name} maxTurns={v} 偏高（成员默认 50）")
            except ValueError:
                F("O05", f"{name} maxTurns 不是数字：{mt}")

    # O08 主理人命名
    if pj.get("expertType") == "team":
        if not lead_id.endswith("-team-lead"):
            F("O08", f"agentName「{lead_id}」应以 -team-lead 结尾")
        if not lead_id.startswith(pj.get("name", "") + "-"):
            W("O08", f"agentName 建议带专家团前缀：{pj.get('name')}-team-lead")

    # O09–O12 主理人正文结构
    lead_p = root / "agents" / f"{lead_id}.md"
    if pj.get("expertType") == "team":
        if not lead_p.exists():
            F("O08", f"找不到主理人文件 agents/{lead_id}.md")
        else:
            body = lead_p.read_text("utf-8", errors="ignore")
            for sec in ("## 团队成员", "标准工作流程", "团队协作机制", "## 协作规则"):
                if sec not in body:
                    F("O09", f"主理人正文缺「{sec}」")
            for kw in ("TeamCreate", "SendMessage"):
                if kw not in body:
                    F("O10", f"主理人正文未提到 {kw}")
            if "严禁" not in body and "禁止" not in body:
                F("O10", "主理人正文缺少「严禁行为/禁止」清单")
            prof = frontmatter(lead_p).get("profession")
            if isinstance(prof, dict):
                zh = str(prof.get("zh", "")).strip()
                if zh.lower() in GENERIC_TITLES or len(zh) <= 3:
                    F("O12", f"主理人 profession「{zh}」过于通用，应体现调度风格（如「交付总监」）")

    # O11 成员回传
    for name in declared:
        if name == f"{lead_id}.md":
            continue
        p = root / "agents" / name
        if p.exists() and "SendMessage" not in p.read_text("utf-8", errors="ignore"):
            F("O11", f"{name} 未写 SendMessage 回传要求")

    # O13 members[] 形态
    members = pj.get("members", [])
    if pj.get("expertType") == "team":
        if not members:
            F("O13", "team 类型必须有 members 数组")
        leads = [m for m in members if m.get("role") == "lead"]
        if len(leads) != 1:
            F("O13", f"members 中 role=lead 应有且仅有 1 个（当前 {len(leads)}）")
        for m in members:
            # 官方文档只定义 members[].name（必填）；displayName 未定义，若存在则须完整
            for k in ("name", "displayName"):
                v = m.get(k)
                if k == "displayName" and v is None:
                    continue
                if not isinstance(v, dict):
                    F("O13", f"members[{m.get('id')}] 缺 {k} 或不是 {{en, zh}} 对象")
                    continue
                for lang in ("en", "zh"):
                    if not str(v.get(lang, "")).strip():
                        F("O13", f"members[{m.get('id')}] {k}.{lang} 为空")
            if m.get("role") not in ("lead", "member"):
                F("O13", f"members[{m.get('id')}] role 非法：{m.get('role')}")
            nm = (m.get("displayName") or {}).get("zh", "")
            if nm and not (2 <= len(nm) <= 4):
                W("O13", f"members[{m.get('id')}] 名字「{nm}」{len(nm)} 字，规范建议 2–3 字（有品牌含义可保留）")

    # O14 teamInfo 一致性
    ti = pj.get("teamInfo", {})
    if pj.get("expertType") == "team":
        if ti.get("leadAgent") != lead_id:
            F("O14", f"teamInfo.leadAgent「{ti.get('leadAgent')}」≠ agentName「{lead_id}」")
        if lead_id in ti.get("memberAgents", []):
            F("O14", "teamInfo.memberAgents 不得包含主理人")
        ids = {Path(a).stem for a in pj.get("agents", [])}
        for m in ti.get("memberAgents", []):
            if m not in ids:
                F("O14", f"teamInfo.memberAgents 里的「{m}」不在 agents 列表中")

    # O15 tags / quickPrompts 数量
    if len(pj.get("tags", [])) != 3:
        F("O15", f"tags 必须固定 3 个（当前 {len(pj.get('tags', []))}）")
    qp = pj.get("quickPrompts", [])
    if len(qp) != 3:
        F("O15", f"quickPrompts 必须固定 3 个（当前 {len(qp)}）")
    dip = pj.get("defaultInitPrompt", {})
    if qp and dip and dip.get("zh") != qp[0].get("zh"):
        F("O15", "defaultInitPrompt 必须与 quickPrompts[0] 一致")

    # O16 展示字段
    dn, prof = pj.get("displayName", {}), pj.get("profession", {})
    if pj.get("expertType") == "team" and dn.get("zh") != prof.get("zh"):
        F("O16", f"team 的 profession「{prof.get('zh')}」必须等于 displayName「{dn.get('zh')}」")
    dd = pj.get("displayDescription", {}).get("zh", "")
    if not (40 <= len(dd) <= 50):
        W("O16", f"displayDescription.zh 为 {len(dd)} 字，规范建议 40–50")

    # O17 头像
    av = root / pj.get("avatar", "")
    if not pj.get("avatar") or not av.exists():
        F("O17", f"团队头像不存在：{pj.get('avatar')}")
    for m in members:
        ap = root / m.get("avatar", "")
        if not ap.exists():
            F("O17", f"members[{m.get('id')}] 头像不存在：{m.get('avatar')}")
            continue
        size = png_size(ap)
        if size is None:
            W("O17", f"{ap.name} 不是 PNG（规范推荐 PNG）")
        elif size != (512, 512):
            F("O17", f"{ap.name} 尺寸 {size[0]}×{size[1]}，要求 512×512")
        if ap.stat().st_size > 500 * 1024:
            F("O17", f"{ap.name} {ap.stat().st_size // 1024}KB，超过 500KB")

    # O18 settings.json
    st = root / "settings.json"
    if pj.get("expertType") == "team":
        if not st.exists():
            F("O18", "team 类型必须有 settings.json")
        else:
            try:
                if json.loads(st.read_text("utf-8")).get("agent") != lead_id:
                    F("O18", "settings.json 的 agent 与 plugin.json agentName 不一致")
            except Exception:
                F("O18", "settings.json 不是合法 JSON")

    for f in fails:
        print("  [FAIL] " + f)
    for w in warns:
        print("  [WARN] " + w)

    if "--json" in argv:
        print(json.dumps({"root": str(root), "fail": fails, "warn": warns},
                         ensure_ascii=False, indent=2))

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项不符合官方规范。上架前必须清零。")
        return 1
    print("[PASS] 符合官方四份规范（plugin-json / agent-md / team / avatar）。")
    if warns:
        print(f"       {len(warns)} 条建议。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
