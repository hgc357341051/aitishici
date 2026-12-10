#!/usr/bin/env python3
"""备份与恢复检查 —— 10 项（纯标准库，零依赖）。

它能查的是**声明与记录**，不是「备份真的能恢复」——后者只能靠演练。
门禁能防止你忘记写，不能代替你真的做。

用法:
    python3 backup_check.py                检查
    python3 backup_check.py --init         生成 BACKUP.md 模板
    python3 backup_check.py -f 备份方案.md  指定文件
    python3 backup_check.py --json

退出码: 0 通过 / 1 有必填项缺失 / 2 参数错误 / 3 不适用（项目没有数据存储）

设计取舍:
  · 项目里没有数据存储（无 .sql、无 ORM schema、无 DATABASE_URL）→ 判 N/A，退出 0。
    硬要求一个静态站写备份方案，只会让人把这条检查整体关掉。
  · 必填项（B01/B02/B07/B08）缺失即 exit 1；建议项只提示。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

CANDS = [
    "BACKUP.md", "docs/backup-plan.md", "docs/BACKUP.md",
    "backup-plan.md", "备份方案.md", "docs/备份方案.md",
]
DRILL_CANDS = [
    "evidence/restore-drill.md", "docs/restore-drill.md",
    "evidence/恢复演练.md", "恢复演练记录.md",
]

# 有其一即认为项目存了业务数据
DATA_HINTS = [
    ".sql", "prisma/schema.prisma", "schema.prisma", "migrations/",
    "alembic.ini", "knexfile", "drizzle.config", "ormconfig",
    "DATABASE_URL", "MONGODB_URI", "REDIS_URL",
]
DATA_PATTERNS = [
    r"prisma\.", r"drizzle", r"sequelize", r"typeorm", r"mongoose",
    r"sqlalchemy", r"django\.db", r"gorm\.io",
]

ASSETS = {
    "数据库": r"(数据库|database|\bdb\b|postgres|mysql|mongodb|sqlite)",
    "对象存储": r"(对象存储|oss|\bcobs?\b|\bs3\b|附件|上传文件|媒体文件|bucket)",
    "配置": r"(配置|config|环境变量|\.env)",
    "密钥": r"(密钥|证书|secret|key|凭据|credential)",
    "定时任务": r"(定时任务|cron|调度|schedule|云函数|队列|queue)",
    "第三方": r"(第三方|支付流水|短信|对账|webhook|外部服务)",
}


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


SKIP_PARTS = {"node_modules", ".git", "dist", "build", ".next", ".nuxt",
              "out", "vendor", ".gates", "coverage", "scripts", "docs", "evidence"}


def _walk(root: Path, pattern: str):
    """遍历时跳过工具目录。

    教训：不排除 `scripts/` 时，本脚本会因为自身含有 ORM 名字的规则字面量，
    判定「项目里有数据库」——检查器把自己检出来了。
    """
    for p in root.rglob(pattern):
        if SKIP_PARTS & set(p.parts):
            continue
        yield p


def has_data(root: Path) -> bool:
    if list(_walk(root, "*.sql")):
        return True
    # ORM / 迁移工具的标志文件
    for name in ("schema.prisma", "alembic.ini", "knexfile.js", "knexfile.ts",
                 "drizzle.config.ts", "ormconfig.json", "ormconfig.ts"):
        if list(_walk(root, name)):
            return True
    for d in _walk(root, "migrations"):
        if d.is_dir():
            return True
    # 环境变量或编排文件里出现连接串也算
    for f in list(_walk(root, ".env*"))[:20] + list(_walk(root, "docker-compose*.y*ml"))[:5]:
        try:
            if re.search(r"(DATABASE_URL|MONGODB_URI|REDIS_URL|postgres://|mysql://)",
                         f.read_text("utf-8", errors="ignore"), re.I):
                return True
        except Exception:
            pass
    for pat in DATA_PATTERNS:
        for f in list(_walk(root, "*.ts"))[:80] + list(_walk(root, "*.py"))[:80]:
            try:
                if re.search(pat, f.read_text("utf-8", errors="ignore"), re.I):
                    return True
            except Exception:
                pass
    return False


def read_first(paths):
    for p in paths:
        if p.exists():
            return p, p.read_text("utf-8", errors="ignore")
    return None, ""


def parse_hours(text: str, key: str):
    """从「RPO ≤ 5 分钟」「RTO: 1 小时」这类写法里取小时数。

    key 必须包在非捕获组里，否则 `A|B|C[^\n]...` 的前两个分支会丢掉数字。
    """
    m = re.search(r"(?:" + key + r")[^\n]{0,40}?(\d+)\s*"
                  r"(分钟|min|minutes?|小时|hour|h|天|day)", text, re.I)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2).lower()
    if unit.startswith(("分钟", "min")):
        return n / 60
    if unit.startswith(("天", "day")):
        return n * 24
    return float(n)


def parse_date(text: str):
    for m in re.finditer(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})", text):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
    return None


def full_retention_days(plan: str):
    """取「全量」的保留天数。

    不能只按关键词抓：`| WAL 保留 | 7 天（两次全量间隔 1 天） |` 同时含「全量」「保留」，
    会抓到 1 天。判定条件是**「全量」出现在「保留」之前**——那一行才是全量保留行。
    """
    for line in plan.splitlines():
        i1, i2 = line.find("全量"), line.find("保留")
        if 0 <= i1 < i2:
            m = re.search(r"(\d+)\s*天", line)
            if m:
                return int(m.group(1))
        low = line.lower()
        if "full" in low and ("retention" in low or "retain" in low):
            m = re.search(r"(\d+)\s*(day|天)", low)
            if m:
                return int(m.group(1))
    return None


TEMPLATE = """# 备份与恢复方案

> 两个数字先定，再谈技术。用业务语言问用户，不要让技术单方面决定。

## 1. 目标

| 指标 | 值 | 谁来定 |
|------|-----|--------|
| RPO（最多能丢多少数据） | ≤ __ 分钟 | 业务方确认：____ |
| RTO（最多能停多久） | ≤ __ 小时 | 业务方确认：____ |

## 2. 备份范围

- [ ] 数据库：____（方式：全量 / 全量+归档）
- [ ] 对象存储：____（版本控制 / 跨区复制）
- [ ] 配置与环境变量：____
- [ ] 密钥与证书：____（与备份分开保管）
- [ ] 定时任务 / 队列定义：____
- [ ] 第三方数据（支付流水 / 短信）：____

## 3. 策略

| 项 | 值 |
|----|-----|
| 全量频率 | 每日 __:__ UTC |
| 增量 / WAL 保留 | __ 天（必须 ≥ 两次全量的间隔） |
| 全量保留 | __ 天 |
| 月度归档 | 保留 __ 天（建议 ≥ 30 天） |
| 异地副本 | ____（位置：____） |
| 加密 | ____（算法：____，密钥存放：____） |

## 4. 恢复步骤

1. 取得备份文件并校验 sha256：____
2. 建临时库并 `pg_restore --jobs=4`：____
3. 校验行数与抽样校验和：____
4. 切换应用连接串并验证关键业务路径：____

## 5. 演练记录

最近一次演练：____-__-__（≤90 天）
记录文件：evidence/restore-drill.md
"""


def main(argv):
    if "--init" in argv:
        p = Path("BACKUP.md")
        if p.exists():
            print(f"{p} 已存在，未覆盖。要重写请先手动删除。")
            return 0
        p.write_text(TEMPLATE, encoding="utf-8")
        print(f"已生成 {p}。填空后跑：python3 scripts/gates/backup_check.py")
        return 0

    root = find_root(argv[argv.index("--root") + 1] if "--root" in argv else None)
    explicit = argv[argv.index("-f") + 1] if "-f" in argv else None

    if explicit:
        plan_path, plan = Path(explicit), Path(explicit).read_text("utf-8", errors="ignore")
    else:
        plan_path, plan = read_first([root / c for c in CANDS])
    drill_path, drill = read_first([root / c for c in DRILL_CANDS])

    print(f"备份检查  root={root}")
    if not has_data(root):
        print("\n[N/A] 未发现数据存储（无 .sql / ORM schema / DATABASE_URL）。")
        print("      本项目不需要备份方案，检查跳过——这是「不适用」，不是「通过」。")
        return 3          # 独立退出码：让编排器显示 SKIP，而不是 PASS

    fails, warns = [], []
    full = plan + "\n" + drill

    # B01 方案文件
    if not plan_path:
        fails.append(("B01", "找不到备份方案文件。跑 `backup_check.py --init` 生成模板后填空"))
    else:
        print(f"方案文件：{plan_path}")

    # B02 RPO
    rpo = parse_hours(plan, r"RPO|能丢多少|最多丢失")
    if rpo is None:
        fails.append(("B02", "RPO 没有具体数字（要写成「≤5 分钟」这种可判定的形式）"))
    elif rpo > 24:
        warns.append(("B02", f"RPO = {rpo:.0f} 小时，超过 24 小时。确认业务方能接受"))

    # B03 RTO
    rto = parse_hours(plan, r"RTO|能停多久|恢复时间")
    if rto is None:
        warns.append(("B03", "RTO 没有具体数字"))
    elif rto > 8:
        warns.append(("B03", f"RTO = {rto:.0f} 小时，偏长。确认业务方能接受"))

    # B04 六类资产
    missing = [k for k, pat in ASSETS.items() if not re.search(pat, plan, re.I)]
    if missing:
        (warns if len(missing) <= 3 else fails).append(
            ("B04", "备份范围未覆盖：" + "、".join(missing)))

    # B05 保留策略 —— 只认「全量保留」那一行
    days = full_retention_days(plan)
    if days is None:
        warns.append(("B05", "未见「全量保留 N 天」的明确声明"))
    else:
        if days < 14:
            warns.append(("B05", f"全量保留 {days} 天偏短，建议 ≥14 天"))
        if not re.search(r"(30|月度|归档|monthly)", plan, re.I):
            warns.append(("B05", "缺少 30 天以上的长周期归档（防「第 16 天才发现数据被改」）"))

    # B06 异地
    if not re.search(r"(异地|跨区|offsite|off-site|另一个可用区|不同区域|对象存储.*副本)", plan, re.I):
        fails.append(("B06", "没有异地/跨区副本声明（同盘备份等于没有备份）"))

    # B07 恢复步骤
    steps = re.findall(r"^\s*\d+[.、)]\s+\S", plan, re.M)
    if len(steps) < 3:
        fails.append(("B07", f"恢复步骤只有 {len(steps)} 步，至少 3 步（取包/校验/恢复/验证）"))

    # B08 演练记录
    if not drill_path:
        fails.append(("B08", "找不到演练记录 evidence/restore-drill.md（没演练过的备份不算备份）"))
    else:
        d = parse_date(drill)
        if not d:
            fails.append(("B08", f"{drill_path} 里找不到演练日期"))
        else:
            age = (date.today() - d).days
            if age > 90:
                fails.append(("B08", f"最近一次演练是 {age} 天前（>{90} 天）。备份可能早已不可用"))
            elif age < 0:
                warns.append(("B08", "演练日期在未来，检查是否写错"))

    # B09 演练校验
    if drill and not re.search(r"(校验和|checksum|md5|sha256|行数|count|抽样)", drill, re.I):
        warns.append(("B09", "演练记录没有「行数/校验和」类校验，只写了「导入成功」"))

    # B10 备份脚本质量
    scripts = [p for p in root.rglob("*.sh")
               if not any(x in p.parts for x in ("node_modules", ".git", "dist"))
               and re.search(r"(backup|dump|pg_|mysql)", p.read_text("utf-8", errors="ignore"), re.I)]
    for s in scripts[:5]:
        txt = s.read_text("utf-8", errors="ignore")
        rel = s.relative_to(root)
        if "pipefail" not in txt:
            warns.append(("B10", f"{rel}：没有 `set -o pipefail`，管道失败会被当成成功"))
        if re.search(r"(pg_dump|mysqldump)", txt) and not re.search(r"(-Fc|-Fc\b|--format=custom|--single-transaction|--flush-logs)", txt):
            warns.append(("B10", f"{rel}：dump 未用 `-Fc`/`--single-transaction`，备份可能不一致"))
        if not re.search(r"(sha256|md5|checksum|gzip -t)", txt):
            warns.append(("B10", f"{rel}：没有校验和，无法判断备份是否完整"))
        if not re.search(r"(-mtime|RETENTION|保留|find .* -delete|rclone)", txt):
            warns.append(("B10", f"{rel}：没有保留策略，磁盘打满后备份会静默失败"))

    # ── 输出 ────────────────────────────────────────────────
    for code, msg in fails:
        print(f"  [FAIL] {code}  {msg}")
    for code, msg in warns:
        print(f"  [WARN] {code}  {msg}")

    if "--json" in argv:
        print(json.dumps({"root": str(root), "plan": str(plan_path) if plan_path else None,
                          "drill": str(drill_path) if drill_path else None,
                          "fail": [{"code": c, "msg": m} for c, m in fails],
                          "warn": [{"code": c, "msg": m} for c, m in warns]},
                         ensure_ascii=False, indent=2))

    print()
    if fails:
        print(f"[FAIL] {len(fails)} 项必填缺失。备份方案不完整 = 出事时没得恢复。")
        return 1
    if warns:
        print(f"[PASS] 必填项齐全，{len(warns)} 项建议待确认。")
        print("提醒：这份检查只证明「写了」。能不能恢复，只有演练知道。")
        return 0
    print("[PASS] 10 项齐全。别忘了按计划真的演练。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
