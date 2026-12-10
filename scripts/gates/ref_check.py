#!/usr/bin/env python3
"""引用完整性检查 —— RF01–RF05（纯标准库）。

审核最常见的失败不是内容差，而是「文档里写了某个文件，包里没有」。
这个脚本双向检查：
  - 引用了不存在的文件（会挂）
  - 存在但没人引用的文件（死重，也会被审核问「这是什么」）

用法:
    python3 ref_check.py [--root DIR] [--json]
退出码: 0 通过 / 1 有缺失引用 / 2 参数错误
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SKIP_DIRS = {"__pycache__", "node_modules", ".git", "playbook-cases", "_archive"}
# 文档里常见但不指向真实文件的写法
IGNORE = re.compile(
    r"(^path/to/|^\.\.\.|^your-|^xxx|^<|^\{|^\*|^\d|^https?:|^mailto:|^#|^\.env$|"
    r"^package\.json$|^requirements\.txt$|^README\.md$|^index\.html$|^src/|^app/|^tests?/|"
    r"^dist/|^build/|^node_modules/)"
)
PATH_RE = re.compile(r"`([^`\n]+?\.(?:md|py|json|png|jpg|svg|zip|sh|ya?ml|toml|css|ts|tsx|js))`")
# 只有这些前缀是「包内文件」，必须真实存在；
# 其余（DECISIONS.md / tokens.json / API.md / adr/…）是团队要产出的项目文件，不该判失败。
PKG_PREFIX = ("references/", "scripts/", "templates/", "agents/", "avatars/",
              ".codebuddy-plugin/", "./references/", "./scripts/", "./templates/")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#\s]+?)\)")
# 脚本里常见的引用形式
RESOLVE_RE = re.compile(r"""_resolve\(\s*["']([^"']+\.py)["']\s*\)""")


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
    here = Path(__file__).resolve()
    for base in [here.parent, *here.parents[1:]]:
        if (base / ".codebuddy-plugin" / "plugin.json").exists():
            return base
    return Path.cwd()


def iter_files(root: Path):
    for p in root.rglob("*"):
        if p.is_file() and not (SKIP_DIRS & set(p.parts)):
            yield p


def resolve(token: str, root: Path):
    """把文档里的路径猜成真实文件，返回存在的那个或 None。"""
    t = token.strip().lstrip("./")
    cands = [root / t, root / "scripts" / t, root / "templates" / t,
             root / "scripts" / "gates" / Path(t).name,
             root / "templates" / "gates" / Path(t).name,
             root / "templates" / "handoff" / Path(t).name,
             root / "templates" / "design" / t,
             root / "references" / t]
    for c in cands:
        if c.exists():
            return c
    # 只给了文件名：全局找同名（限制在包内，避免误判）
    name = Path(t).name
    for p in root.rglob(name):
        if p.is_file() and not (SKIP_DIRS & set(p.parts)):
            return p
    return None


def main(argv):
    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    print(f"引用完整性检查  root={root}\n")

    missing: dict[str, set[str]] = {}
    mentioned: set[str] = set()
    ALL_TEXT = ""
    checked = 0

    # RF01 文档里的路径引用
    for p in iter_files(root):
        if p.suffix != ".md":
            continue
        text = p.read_text("utf-8", errors="ignore")
        ALL_TEXT += text
        rel_src = p.relative_to(root).as_posix()
        tokens = set()
        for m in PATH_RE.finditer(text):
            tokens.add(m.group(1))
        for m in LINK_RE.finditer(text):
            if not m.group(1).startswith(("http", "#")):
                tokens.add(m.group(1))
        for t in tokens:
            if IGNORE.search(t.strip()) or " " in t.strip():
                continue
            if any(ch in t for ch in "{}<>"):     # {对应行业} / <page> 是占位符
                continue
            if not t.strip().startswith(PKG_PREFIX):
                continue          # 项目产物，不是包内引用
            checked += 1
            hit = resolve(t, root)
            if hit:
                mentioned.add(hit.relative_to(root).as_posix())
            else:
                missing.setdefault(rel_src, set()).add(t)

    # RF02 脚本里的 _resolve("x.py")
    for p in iter_files(root):
        if p.suffix != ".py":
            continue
        text = p.read_text("utf-8", errors="ignore")
        for m in RESOLVE_RE.finditer(text):
            name = m.group(1)
            if name in ("x.py", "y.py") or p.name == "ref_check.py":
                continue
            if not (p.parent / name).exists() and not (p.parent.parent / name).exists():
                missing.setdefault(p.relative_to(root).as_posix(), set()).add(name)
            else:
                for cand in (p.parent / name, p.parent.parent / name):
                    if cand.exists():
                        mentioned.add(cand.relative_to(root).as_posix())

    # RF03 plugin.json 声明的路径
    pj = root / ".codebuddy-plugin" / "plugin.json"
    if pj.exists():
        d = json.loads(pj.read_text("utf-8"))
        for key in ("agents", "skills"):
            for item in d.get(key, []) or []:
                if (root / item).exists():
                    mentioned.add(Path(item).as_posix().lstrip("./"))
                if not (root / item).exists():
                    missing.setdefault(".codebuddy-plugin/plugin.json", set()).add(item)
        for m in d.get("members", []):
            av = m.get("avatar")
            if av and (root / av).exists():
                mentioned.add(av)
            if av and not (root / av).exists():
                missing.setdefault(".codebuddy-plugin/plugin.json", set()).add(av)

    # RF04 孤儿文件（存在但全包没人提）
    orphans = []
    for p in iter_files(root):
        if p.suffix != ".md" or not p.relative_to(root).as_posix().startswith("references/"):
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith((".codebuddy-plugin/", "avatars/", "VERSION")) \
                or rel in ("README.md", "README_EN.md", "CHANGELOG.md", "LICENSE",
                           "settings.json", "VERSION"):
            continue
        if Path(rel).name in ("README.md", "SKILL.md"):
            continue
        # 只要全包里任何一处出现过这个文件名，就算被引用（文档常用短路径写法）
        if rel not in mentioned and p.name not in ALL_TEXT:
            orphans.append(rel)

    # 输出
    total_missing = sum(len(v) for v in missing.values())
    for src, toks in sorted(missing.items()):
        print(f"[FAIL] RF01  {src}")
        for t in sorted(toks):
            print(f"         → 引用不存在：{t}")

    if orphans:
        print(f"\n[WARN] RF04  {len(orphans)} 个文件没有被任何文档引用（可能被审核问「这是什么」）")
        for o in sorted(orphans)[:15]:
            print(f"         · {o}")
        if len(orphans) > 15:
            print(f"         … 另有 {len(orphans) - 15} 个")

    print(f"       （共校验 {checked} 处包内引用）")
    print()
    if checked == 0:
        # 这是**包级**检查：用户项目里通常没有「包内引用」，此时说 PASS 会让人以为查过了
        print("[SKIP] 没有可校验的包内引用（本项用于发布包自检，不是项目质量）")
        return 3
    if total_missing:
        print(f"[FAIL] {total_missing} 处引用指向不存在的文件。上架前必须清零。")
        return 1
    print("[PASS] 所有引用都能解析到真实文件。")
    if orphans:
        print(f"       {len(orphans)} 个孤儿文件仅作提示，不阻断。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
