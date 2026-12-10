#!/usr/bin/env python3
"""工程门禁 —— 32 条后端 / 数据 / 安全 / 接口 / 集成门禁（纯标准库，零依赖）。

前端已有 G01–G20；这一套管的是「跑起来之后会出事」的那一半：
注入、越权、金额精度、事务、幂等、超时、并发、吞异常、泄敏、迁移、上传、消息、集成。

用法:
    python3 gates_engineering.py                 跑全部
    python3 gates_engineering.py E02 E07 E09     跑指定门禁
    python3 gates_engineering.py --list          列出全部门禁
    python3 gates_engineering.py --root ../app   指定项目根
    python3 gates_engineering.py --json          机器可读
    python3 gates_engineering.py --min-sev P0    只看 P0

退出码: 0 全过 / 1 有命中 / 2 参数错误

为什么不能靠「读一遍代码」：这些缺陷的共同点是**语法完全合法、跑起来也不报错**。
注入只在特定输入下炸；越权只在两个账号之间暴露；金额误差只在第 1000 单累积。
所以只能靠模式匹配把它们逼到明面上，再由人判断是不是误报。
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

DEFAULTS = {
    "ext": [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".py",
            ".go", ".java", ".rb", ".php", ".sql"],
    "exclude": ["node_modules", ".git", "dist", "build", "coverage", ".next",
                ".nuxt", "out", "vendor", ".gates", "scripts", "docs",
                "evidence", "_dryrun-paike", "_site-mvp-team"],
    "testHint": ["test", "spec", "__tests__", "e2e", "fixture", "mock", "stub"],
}

TEST_DIRS = {"test", "tests", "__tests__", "e2e", "fixtures", "fixture",
             "__mocks__", "mocks", "mockserver", "stubs", "spec", "specs",
             "testdata", "test-data", "test_data", "__fixtures__"}

# ── 通用工具 ───────────────────────────────────────────────────────────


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


class Ctx:
    def __init__(self, root: Path, cfg: dict):
        self.root = root
        self.cfg = cfg
        self.files = self._collect()
        self._cache: dict[Path, str] = {}

    def _collect(self):
        exts = tuple(self.cfg["ext"])
        skip = set(self.cfg["exclude"])
        out = []
        for p in self.root.rglob("*"):
            if not p.is_file() or p.suffix not in exts:
                continue
            if any(part in skip for part in p.parts):
                continue
            out.append(p)
        return sorted(set(out))

    def text(self, p: Path) -> str:
        if p not in self._cache:
            try:
                self._cache[p] = p.read_text("utf-8", errors="ignore")
            except Exception:
                self._cache[p] = ""
        return self._cache[p]

    def rel(self, p: Path) -> str:
        try:
            return str(p.relative_to(self.root))
        except ValueError:
            return str(p)

    def lines(self, p: Path):
        return enumerate(self.text(p).splitlines(), 1)

    def is_test(self, p: Path) -> bool:
        """按路径段与文件名判断，不能用子串——`latest/`、`contest/` 会误判成测试目录。"""
        segs = [x.lower() for x in p.parts[:-1]]
        if any(s in TEST_DIRS for s in segs):
            return True
        name = p.name.lower()
        if re.search(r"\.(test|spec)\.\w+$", name):
            return True
        return bool(re.search(r"^(test_.*|.*_test\.\w+|conftest\.py)$", name))

    BACKEND_CODE = re.compile(
        r"(?i)(\bapp\.(get|post|put|patch|delete|use)\s*\(|router\.(get|post|put|patch|delete)\s*\(|"
        r"@app\.(get|post)|@router\.(get|post)|APIRouter\(|express\(|fastify\(|"
        r"createServer\(|jsonwebtoken|bcrypt|prisma|sequelize|typeorm|sqlalchemy|"
        r"cors\(|helmet\(|db\.transaction)")

    def is_backend(self, p: Path) -> bool:
        if self.is_test(p):
            return False
        if p.suffix in (".py", ".go", ".java", ".rb", ".php", ".sql"):
            return True
        low = str(p).lower()
        toks = ("api", "server", "service", "route", "controller", "handler",
                "models", "db", "repository", "usecase", "worker", "job")
        if any(t in low for t in toks):
            return True
        # 路径看不出来时按代码特征判：Next.js/Express 常放在 app/ 或 lib/ 下
        return bool(self.BACKEND_CODE.search(self.text(p)))


def hit(p: str, i: int, msg: str, sev: str = "P1"):
    return {"file": p, "line": i, "msg": msg, "sev": sev}


def squash(t: str) -> str:
    """把代码压成一行，便于跨行匹配；同时保留行号映射靠原始行做。"""
    return re.sub(r"\s+", " ", t)


def indent_of(s: str) -> int:
    return len(s) - len(s.lstrip())


def block_after(ls: list[str], idx: int, maxlen: int = 12) -> list[str]:
    """取 idx 行所属代码块的后续行。

    按缩进判断块结束——比固定行窗口可靠。教训：窗口跨界会把
    下一个函数里的 `await db...` 算进上一个 for 循环，造成 N+1 误报。
    """
    base = indent_of(ls[idx])
    out = []
    for j in range(idx + 1, min(len(ls), idx + 1 + maxlen)):
        s = ls[j]
        if not s.strip():
            continue
        if indent_of(s) <= base:
            break
        out.append(s)
    return out


# ── E01 入口参数未校验 ─────────────────────────────────────────────────

VALIDATOR = re.compile(
    r"\b(zod|yup|joi|valibot|class-validator|class-transformer|superstruct|ajv|"
    r"pydantic|BaseModel|marshmallow|cerberus|voluptuous|attr\.s|attrs|"
    r"go-playground/validator|binding:\"required|@Valid|ActiveModel::Validations)\b")
RAW_INPUT = re.compile(
    r"\breq\.(body|query|params)\b|\brequest\.(json|body|form|args|GET|POST)\b|"
    r"\br\.(FormValue|URL\.Query)\b|\$_(POST|GET|REQUEST)\b")


def e01_input(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        if VALIDATOR.search(txt):
            continue
        # 手写守卫也是合法校验：类型判断 + 4xx 早返回（不引入依赖完全合理）
        GUARD_TYPE = re.compile(r"(Number\.isInteger|Number\.isFinite|typeof\s+\w+\s*[!=]==?|"
                                r"Array\.isArray|parseInt\(|Number\(|instanceof\s+\w+)")
        REJECT = re.compile(r"(res\.status\(\s*4\d\d|return\s+badRequest|throw\s+new\s+\w*Error|"
                            r"raise\s+\w*Error|return\s+\w*[Ee]rror)")
        has_guard = bool(GUARD_TYPE.search(txt) and REJECT.search(txt))
        lines = list(ctx.lines(p))
        for idx, (i, line) in enumerate(lines):
            if line.lstrip().startswith(("//", "#", "*", "/*")):
                continue
            if not RAW_INPUT.search(line):
                continue
            # 看后 8 行有没有「类型判断 + 4xx」，有就算已校验
            window = "\n".join(l for _, l in lines[idx:idx + 8])
            if has_guard and GUARD_TYPE.search(window) and REJECT.search(window):
                continue
            out.append(hit(ctx.rel(p), i,
                           "入口参数直接使用，未见校验库也未见守卫", "P0"))
            break
    return out


# ── E02 SQL / 命令拼接 ─────────────────────────────────────────────────

SQL_WORD = re.compile(r"(?i)\b(select|insert\s+into|update\s+\w+\s+set|delete\s+from)\b")
CONCAT_JS = re.compile(r"`[^`]*(?:\$\{[^}]+\})[^`]*`")
CONCAT_PY = re.compile(r"(?i)f[\"'][^\"']*(?:\{[^}]+\})[^\"']*[\"']")
QUERY_CALL = re.compile(
    r"(?i)\b(query|execute|executemany|raw|sql|prepare|createQuery|createNativeQuery)\s*\(")
SHELL_SINK = re.compile(r"(?i)\b(os\.system|subprocess\.\w+|execSync|exec|spawn|popen)\s*\(")
# 「先拼后传」比「行内拼接」更常见：sql = `...${x}`; query(sql)
SQL_VAR_ASSIGN = re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*`[^`]*\$\{[^}]+\}[^`]*`")
SQL_VAR_ASSIGN_PY = re.compile(r"(\w+)\s*=\s*f[\"'][^\"']*\{[^}]+\}[^\"']*[\"']")
SQL_VAR_USE = re.compile(r"(?i)\b(query|execute|executemany|raw|prepare)\s*\(\s*(\w+)")


def e02_injection(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        ls = ctx.text(p).splitlines()
        # 第一遍：找出「内容含 SQL 且带插值的变量名」
        tainted = {}
        for i, line in enumerate(ls, 1):
            if line.lstrip().startswith(("//", "#", "*", "/*")):
                continue
            m = SQL_VAR_ASSIGN.search(line) or SQL_VAR_ASSIGN_PY.search(line)
            if m and SQL_WORD.search(line):
                tainted[m.group(1)] = i
        for i, line in enumerate(ls, 1):
            s = line.lstrip()
            if s.startswith(("//", "#", "*", "/*")):
                continue
            # 查询调用 + 拼接串 + SQL 关键词 → 三者同现才算
            if QUERY_CALL.search(line) and SQL_WORD.search(line):
                if CONCAT_JS.search(line) or CONCAT_PY.search(line):
                    out.append(hit(ctx.rel(p), i, "SQL 拼接（可用参数占位）", "P0"))
                    continue
            # 跨行：上一行是 query(，下一行是拼接 SQL
            if QUERY_CALL.search(line) and line.rstrip().endswith("("):
                nxt = ls[i:i + 2]
                joined = " ".join(nxt)
                if SQL_WORD.search(joined) and (CONCAT_JS.search(joined) or CONCAT_PY.search(joined)):
                    out.append(hit(ctx.rel(p), i, "SQL 拼接（跨行，可用参数占位）", "P0"))
                    continue
            # 先拼后传
            mu = SQL_VAR_USE.search(line)
            if mu and mu.group(2) in tainted:
                out.append(hit(ctx.rel(p), tainted[mu.group(2)],
                               f"SQL 先拼进变量 {mu.group(2)} 再执行（可用参数占位）", "P0"))
                continue
            # 命令注入
            if SHELL_SINK.search(line):
                if CONCAT_JS.search(line) or CONCAT_PY.search(line) or "+" in line:
                    if re.search(r"shell\s*=\s*True|os\.system|execSync|os\.popen", line):
                        out.append(hit(ctx.rel(p), i, "shell 调用含变量拼接", "P0"))
    return out


# ── E03 金额用浮点 / 非精确类型 ────────────────────────────────────────

MONEY_COL = re.compile(
    r"(?i)\b(price|amount|total|subtotal|balance|fee|cost|paid|refund|discount|"
    r"revenue|unit_price|tax|deposit)\w*\s+(float|double|real|float4|float8|money)\b")


def e03_money(ctx):
    out = []
    for p in ctx.files:
        for i, line in ctx.lines(p):
            m = MONEY_COL.search(line)
            if m:
                out.append(hit(ctx.rel(p), i,
                               f"金额列用 {m.group(2)}（应为 numeric/decimal 或整数分）", "P0"))
        if p.suffix in (".ts", ".tsx", ".js", ".jsx"):
            txt = ctx.text(p)
            if re.search(r"parseFloat\(\s*[\w.]*(price|amount|total|balance|fee)", txt, re.I) \
                    or re.search(r"(price|amount|total|balance|fee)\s*\.\s*toFixed\(\s*2\s*\)\s*\)\s*[*+/-]", txt):
                for i, line in ctx.lines(p):
                    if re.search(r"parseFloat\(\s*[\w.]*(price|amount|total|balance|fee)", line, re.I):
                        out.append(hit(ctx.rel(p), i, "浮点参与金额运算", "P1"))
                        break
    return out


# ── E04 多写无事务 ─────────────────────────────────────────────────────

WRITE_OP = re.compile(
    r"(?i)\b(insert\s+into|update\s+\w+\s+set|delete\s+from)\b|"
    r"\.(create|createMany|insert|insertMany|update|updateMany|delete|deleteMany|upsert)\s*\(|"
    r"\.(save|commit|bulkCreate)\s*\(")
TX_TOKEN = re.compile(
    r"(?i)\b(transaction|withTransaction|beginTransaction|@Transactional|@atomic|atomic|"
    r"serializable|BEGIN\s+TRANSACTION|rollback|commit\(\)|savepoint|"
    r"session_scope|unit_?of_?work|\.begin\(\)|in_transaction)\b")


def e04_transaction(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p) or p.suffix == ".sql":
            continue
        low = str(p).lower()
        if not any(t in low for t in ("service", "usecase", "handler", "route",
                                      "controller", "api", "worker", "job")):
            continue
        txt = ctx.text(p)
        if TX_TOKEN.search(txt):
            continue
        writes = [(i, l) for i, l in ctx.lines(p)
                  if WRITE_OP.search(l) and not l.lstrip().startswith(("//", "#", "*"))]
        if len(writes) >= 2:
            out.append(hit(ctx.rel(p), writes[0][0],
                           f"本文件 {len(writes)} 处写操作，未见事务边界", "P1"))
    return out


# ── E05 循环内 IO（N+1） ───────────────────────────────────────────────

LOOP = re.compile(r"\bfor\s*\(|\bfor\s+\w+\s+in\s+|\.forEach\s*\(|\.map\s*\(\s*(async\s*)?\(")
IO_IN_LOOP = re.compile(
    r"await\s+[\w.]*\.?(db|prisma|knex|repo|repository|session|client|collection)\b|"
    r"await\s+(fetch|axios|requests|httpx)\b|"
    r"\.(query|findMany|findUnique|findFirst|findAll|insert|update|delete)\s*\(")


def e05_n_plus_one(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        ls = ctx.text(p).splitlines()
        for idx, line in enumerate(ls):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if not LOOP.search(line):
                continue
            for off, w in enumerate(block_after(ls, idx), 1):
                if IO_IN_LOOP.search(w) and not w.lstrip().startswith(("//", "#", "*")):
                    out.append(hit(ctx.rel(p), idx + 1 + off,
                                   "循环内发起数据库/网络调用（N+1）", "P1"))
                    break
            break
    return out


# ── E06 静默吞异常 ─────────────────────────────────────────────────────

SWALLOW = [
    (re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}"), "catch 空块"),
    (re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*return\s+(null|undefined|\[\]|\{\}|false|0)\s*;?\s*\}"), "catch 后返回假值"),
    (re.compile(r"\.catch\s*\(\s*\(\s*\)\s*=>\s*(\{\s*\}|null|undefined|void 0)"), ".catch 吞掉"),
    (re.compile(r"catch\s*(?:\([^)]*\))?\s*\{[^}]{0,60}(忽略|ignore|todo|不处理)"), "catch 里写忽略"),
    (re.compile(r"except[^\n:]*:\s*pass\b"), "except: pass"),
    (re.compile(r"except[^\n:]*:\s*(return\s+None|continue)\b"), "except 后返回 None"),
]


def e06_swallow(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        for rx, why in SWALLOW:
            for m in rx.finditer(txt):
                line = txt.count("\n", 0, m.start()) + 1
                out.append(hit(ctx.rel(p), line, f"静默吞异常：{why}", "P1"))
    return out


# ── E07 硬编码密钥 ─────────────────────────────────────────────────────

SECRET_KV = re.compile(
    r"(?i)\b(api[_-]?key|apikey|secret|client[_-]?secret|access[_-]?token|"
    r"auth[_-]?token|password|passwd|pwd|private[_-]?key|app[_-]?secret)\b\s*[:=]\s*"
    r"['\"]([^'\"]{8,})['\"]")
SECRET_PREFIX = re.compile(
    r"(sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")
SAFE_VAL = re.compile(r"(?i)(process\.env|os\.environ|getenv|\$\{|your|xxx|change|example|"
                      r"placeholder|sample|dummy|test|fake|\*\*\*|<[^>]+>|\{\{|\}\}|redacted|"
                      r"fixture|mock)")


def e07_secrets(ctx):
    out = []
    for p in ctx.files:
        if ctx.is_test(p):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*", "/*")):
                continue
            m = SECRET_KV.search(line)
            if m and not SAFE_VAL.search(m.group(2)):
                out.append(hit(ctx.rel(p), i, f"疑似硬编码密钥（{m.group(1)}）", "P0"))
                continue
            if SECRET_PREFIX.search(line) and not SAFE_VAL.search(line):
                out.append(hit(ctx.rel(p), i, "疑似真实密钥前缀", "P0"))
    return out


# ── E08 路由无鉴权 ─────────────────────────────────────────────────────

ROUTE_DEF = re.compile(
    r"\b(app|router|server|api|r)\.(get|post|put|patch|delete|all)\s*\(\s*['\"`]|"
    r"@(?:app|router|bp|blueprint)\.(get|post|put|patch|delete)\s*\(|"
    r"@(Get|Post|Put|Patch|Delete)Mapping")
AUTH_TOKEN = re.compile(
    r"(?i)\b(authenticate|authorize|requireAuth|requireUser|requireLogin|"
    r"getServerSession|currentUser|current_user|verifyToken|verifyJwt|jwt|"
    r"permission|canAccess|checkRole|role|guard|isAdmin|authMiddleware|"
    r"@PreAuthorize|@Secured|login_required|permission_required)\b")
PUBLIC_OK = re.compile(r"(?i)(public|health|ping|login|signin|register|signup|webhook|"
                       r"oauth|callback|metrics|favicon|robots|sitemap)")


def e08_route_auth(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        m = ROUTE_DEF.search(txt)
        if not m:
            continue
        if AUTH_TOKEN.search(txt):
            continue
        rel = ctx.rel(p)
        if PUBLIC_OK.search(rel):
            continue
        line = txt.count("\n", 0, m.start()) + 1
        out.append(hit(rel, line, "路由文件未见任何鉴权/权限判断", "P0"))
    return out


# ── E09 越权（查询未带归属） ───────────────────────────────────────────

ID_FROM_REQ = re.compile(r"(?i)(req\.params\.\w*id|req\.query\.\w*id|request\.args\[|params\[:?id\]|params\.id)")
FETCH_BY_ID = re.compile(
    r"(?i)\.(findUnique|findById|findByPk|findOne|findFirst|findByIdOrThrow|fetchOne|get)\s*\(")
OWNER = re.compile(
    r"(?i)(tenant|owner|user_?id|account_?id|org_?id|workspace_?id|company_?id|"
    r"customer_?id|member_?id|belongs_?to|created_?by|shop_?id|store_?id)")
SQL_ID_WHERE = re.compile(r"(?i)where\s+\w*\.?id\s*=\s*(\?|\$\d|%s|:id)\b")


def e09_idor(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        # 纯 SQL 文件没有请求上下文，越权判断交给 ORM/服务层做
        has_req = bool(ID_FROM_REQ.search(txt))
        ls = txt.splitlines()
        for idx, line in enumerate(ls):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if FETCH_BY_ID.search(line) and ID_FROM_REQ.search(line):
                near = " ".join([line] + block_after(ls, idx, 4))
                if not OWNER.search(near):
                    out.append(hit(ctx.rel(p), idx + 1,
                                   "按请求 id 直取，未校验归属（越权/IDOR）", "P0"))
                    continue
            elif has_req and SQL_ID_WHERE.search(line):
                near = " ".join(ls[max(0, idx - 2): idx + 3])
                if not OWNER.search(near):
                    out.append(hit(ctx.rel(p), idx + 1,
                                   "WHERE id=? 未附带归属条件", "P0"))
    return out


# ── E10 列表查询无上限 ─────────────────────────────────────────────────

LIST_CALL = re.compile(r"(?i)\.(findMany|findAll|find|fetchAll|all|scan|query)\s*\(|select\s+[\w*,\s.]+\s+from\b")
PAGING = re.compile(r"(?i)\b(take|limit|pageSize|page_size|per_?page|first\(|slice\(|top\s+\d+|rows\s*=\s*\d+)")


def e10_unbounded(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        if not LIST_CALL.search(txt):
            continue
        if PAGING.search(txt):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if not LIST_CALL.search(line):
                continue
            # `.query(` 也会匹配到写入语句——INSERT/UPDATE/DELETE 不是列表查询，
            # 拿"没有 limit"去要求它们是错的（实测：干净项目被冤枉）。
            if re.search(r"(?i)\b(insert\s+into|update\s+\w+\s+set|delete\s+from)\b", line):
                continue
            out.append(hit(ctx.rel(p), i, "列表查询无上限（未见 take/limit）", "P1"))
            break
    return out


# ── E11 外部调用无超时 ─────────────────────────────────────────────────

HTTP_CALL = re.compile(
    r"\b(fetch|axios\.(get|post|put|patch|delete)|axios\s*\(|requests\.(get|post|put|delete)|"
    r"httpx\.(get|post|AsyncClient|Client)|http\.Get|urllib\.request|RestTemplate|WebClient|"
    r"got\(|superagent)\b")
TIMEOUT = re.compile(r"(?i)(timeout|AbortSignal|signal\s*:|Signal\.timeout|context\.WithTimeout|"
                     r"time\.After|Deadline)")


def e11_timeout(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        ls = ctx.text(p).splitlines()
        for idx, line in enumerate(ls):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if not HTTP_CALL.search(line):
                continue
            if "await" not in line and "return" not in line and "=" not in line:
                continue          # 只关心真正发出去的调用
            near = " ".join([line] + block_after(ls, idx, 6))
            if TIMEOUT.search(near):
                continue
            out.append(hit(ctx.rel(p), idx + 1, "外部调用未设超时", "P1"))
    return out


# ── E12 并发扣减无守卫 ─────────────────────────────────────────────────

DECREMENT_SQL = re.compile(
    r"(?i)set\s+\w*(stock|balance|count|quota|inventory|credit|seat|remain)\w*\s*=\s*"
    r"\w*(stock|balance|count|quota|inventory|credit|seat|remain)\w*\s*[-+]")
DECREMENT_CODE = re.compile(
    r"(?i)\b(stock|balance|quota|credit|seat|inventory)\s*(?:-=|=\s*\1\s*-)")
GUARD = re.compile(r"(?i)(>=\s*[:\w$?@]|>\s*[:\w$?@]|where\s+[\w.]*(stock|balance|count|quota)\s*>=|"
                   r"version|optimistic|for update|pessimistic|lock|decrement|checkAndSet)")


def e12_concurrency(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        ls = ctx.text(p).splitlines()
        for idx, line in enumerate(ls):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if DECREMENT_SQL.search(line) or DECREMENT_CODE.search(line):
                near = " ".join(ls[max(0, idx - 3): idx + 4])
                if not GUARD.search(near):
                    out.append(hit(ctx.rel(p), idx + 1,
                                   "扣减未加条件守卫（并发超卖）", "P0"))
    return out


# ── E13 无界重试 ───────────────────────────────────────────────────────

WHILE_TRUE = re.compile(r"\bwhile\s*\(\s*(true|1)\s*\)|\bwhile\s+True\b")
BREAK = re.compile(r"\b(break|return|raise|throw)\b")
ATTEMPT = re.compile(r"(?i)(attempt|retry|retries|maxTry|max_try|\bfor\b.*range\()")


def e13_retry(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        ls = ctx.text(p).splitlines()
        for idx, line in enumerate(ls):
            if not WHILE_TRUE.search(line):
                continue
            block = " ".join(ls[idx: idx + 15])
            if not re.search(r"(?i)(await|sleep|fetch|request|http)", block):
                continue
            if BREAK.search(block) and ATTEMPT.search(block):
                continue
            out.append(hit(ctx.rel(p), idx + 1, "while(true) 重试无次数/退避上限", "P1"))
    return out


# ── E14 时间未带时区 ───────────────────────────────────────────────────

NAIVE_TIME = re.compile(r"\bdatetime\.now\(\s*\)|datetime\.utcnow\(\s*\)|"
                        r"\bDateTime\.Now\b|\btime\.time\(\s*\)")
TZ_AWARE = re.compile(r"(?i)(timezone|tzinfo|utc|ZoneId|Instant)")


def e14_time(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if NAIVE_TIME.search(line) and not TZ_AWARE.search(line):
                out.append(hit(ctx.rel(p), i, "取当前时间未带时区（跨时区/夏令时会错）", "P1"))
    return out


# ── E15 写接口无幂等键 ─────────────────────────────────────────────────

BIZ_MONEY = re.compile(r"(?i)(payment|pay_|charge|transfer|withdraw|refund|recharge|topup|top_up|"
                       r"settle|payout|checkout|subscribe|billing|invoice)")
BIZ_ORDER = re.compile(r"(?i)(order|booking|reserve|appointment|ticket)")
IDEMPOTENT = re.compile(r"(?i)(idempot|Idempotency-Key|requestId|request_id|dedup|"
                        r"unique\s+(index|constraint)|upsert|external_id|out_trade_no)")
# 只认「自己对外提供的路由」，不认 httpx.post / requests.post / axios.post 这类出站调用
POST_ROUTE = re.compile(
    r"(?i)(\.(post|put)\s*\(\s*['\"`]/|@\w*(app|router|bp|blueprint)\.post|"
    r"@PostMapping|@PutMapping|urlpatterns|Route::post|\"POST\"\s*:)")


def e15_idempotency(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        if not POST_ROUTE.search(txt):
            continue
        if IDEMPOTENT.search(txt):
            continue
        # 动钱 = P0；建单/预约 = P1（可能靠唯一约束兜住，需人确认）
        if BIZ_MONEY.search(txt):
            sev, why = "P0", "资金类写接口未见幂等键（重复提交即重复扣款）"
        elif BIZ_ORDER.search(txt):
            sev, why = "P1", "建单/预约类写接口未见幂等键（可能重复下单）"
        else:
            continue
        m = POST_ROUTE.search(txt)
        line = txt.count("\n", 0, m.start()) + 1
        out.append(hit(ctx.rel(p), line, why, sev))
    return out


# ── E16 日志泄敏 ───────────────────────────────────────────────────────

LOG_CALL = re.compile(r"\b(console\.(log|info|warn|error|debug)|logger\.\w+|log\.\w+|"
                      r"print|fmt\.Print\w*|System\.out\.print\w*)\s*\(")
PII_WORD = re.compile(r"(?i)(password|passwd|pwd|token|secret|authorization|cookie|"
                      r"card_?no|cardNumber|id_?card|idCard|身份证|手机号|phone|mobile|email|"
                      r"session[_-]?id|api_?key)")
MASK = re.compile(r"(?i)(mask|redact|\*\*\*|hash|slice\(0,\s*3\)|substring\(0,\s*3\)|脱敏)")


def e16_log_pii(ctx):
    out = []
    for p in ctx.files:
        if ctx.is_test(p):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if not LOG_CALL.search(line):
                continue
            if PII_WORD.search(line) and not MASK.search(line):
                out.append(hit(ctx.rel(p), i, "日志里打印敏感字段", "P0"))
    return out


# ── E17 关联字段缺外键/索引 ────────────────────────────────────────────

CREATE_TABLE = re.compile(r"(?i)create\s+table\s+(?:if\s+not\s+exists\s+)?[\"'`]?(\w+)")
FK_ID_COL = re.compile(r"(?im)^\s*[\"'`]?(\w+_id)[\"'`]?\s+(bigint|int|uuid|text|varchar|serial|integer)")


def e17_index(ctx):
    out = []
    for p in ctx.files:
        if p.suffix != ".sql":
            continue
        txt = ctx.text(p)
        blocks = []
        for m in CREATE_TABLE.finditer(txt):
            start = m.end()
            end = txt.find(";", start)
            blocks.append((m.group(1), start, end if end > 0 else len(txt)))
        indexed = set(re.findall(r"(?i)create\s+(?:unique\s+)?index[^(]*\(\s*[\"'`]?(\w+)", txt))
        for table, start, end in blocks:
            body = txt[start:end]
            has_ref = bool(re.search(r"(?i)\breferences\b", body))
            for lm in FK_ID_COL.finditer(body):
                col = lm.group(1)
                if col in indexed:
                    continue
                if has_ref:
                    continue
                line = txt.count("\n", 0, start + lm.start()) + 1
                out.append(hit(ctx.rel(p), line,
                               f"表 {table} 的关联列 {col} 无外键、无索引", "P1"))
    return out


# ── E18 环境变量静默兜底 ───────────────────────────────────────────────

ENV_DEFAULT = re.compile(
    r"process\.env\.([A-Z][A-Z0-9_]*(?:SECRET|KEY|TOKEN|PASSWORD|PASSWD|URL|DSN|CREDENTIALS)[A-Z0-9_]*)"
    r"\s*(?:\|\||\?\?)\s*['\"]([^'\"]+)['\"]")
ENV_DEFAULT_PY = re.compile(
    r"os\.getenv\(\s*['\"]([A-Z][A-Z0-9_]*(?:SECRET|KEY|TOKEN|PASSWORD|PASSWD|URL|DSN)[A-Z0-9_]*)['\"]\s*,")


def e18_env_default(ctx):
    out = []
    for p in ctx.files:
        if ctx.is_test(p):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            m = ENV_DEFAULT.search(line)
            if m:
                out.append(hit(ctx.rel(p), i,
                               f"{m.group(1)} 缺省兜底为字面值（配置错也不报错）", "P1"))
                continue
            if ENV_DEFAULT_PY.search(line):
                out.append(hit(ctx.rel(p), i, "敏感环境变量带默认值（配置错也不报错）", "P1"))
    return out


# ── E19 破坏性迁移 ─────────────────────────────────────────────────────

DESTRUCTIVE = re.compile(r"(?i)\b(drop\s+(table|column|schema)|truncate\s+table|"
                         r"alter\s+column\s+\w+\s+type|rename\s+column|drop\s+index)\b")
ROLLBACK_HINT = re.compile(r"(?i)(--\s*(down|rollback)|def\s+down|downgrade\(|"
                           r"backup|备份|snapshot|copy\s+to|create\s+table\s+\w+_bak)")


def e19_migration(ctx):
    out = []
    for p in ctx.files:
        if p.suffix != ".sql" and "migration" not in str(p).lower():
            continue
        low = str(p).lower()
        if not (p.suffix == ".sql" and ("migra" in low or "schema" in low or "ddl" in low)) \
                and "migration" not in low:
            continue
        txt = ctx.text(p)
        for i, line in ctx.lines(p):
            if line.lstrip().startswith("--"):
                continue
            if DESTRUCTIVE.search(line) and not ROLLBACK_HINT.search(txt):
                out.append(hit(ctx.rel(p), i,
                               "破坏性 DDL 无回滚/备份说明", "P0"))
    return out


# ── E20 生产代码残留调试 ───────────────────────────────────────────────

DEBUG_LEFTOVER = re.compile(
    r"\bdebugger\s*;|pdb\.set_trace\(\)|breakpoint\(\)|"
    r"\b(localhost|127\.0\.0\.1):\d{2,5}")


def e20_debug_leftover(ctx):
    out = []
    for p in ctx.files:
        if ctx.is_test(p):
            continue
        for i, line in ctx.lines(p):
            s = line.lstrip()
            if s.startswith(("//", "#", "*")) and "debugger" not in s:
                continue
            if DEBUG_LEFTOVER.search(line):
                out.append(hit(ctx.rel(p), i, "调试残留 / 硬编码本地地址", "P1"))
    return out



# ── E21 上传未限大小/类型 ──────────────────────────────────────────────

UPLOAD_HANDLER = re.compile(
    r"(?i)\b(multer|formidable|busboy|multipart|UploadFile|File\(|formData\.get\(|"
    r"\.single\(|\.array\(|request\.files|req\.files|c:file|MultipartFile)")
SIZE_LIMIT = re.compile(r"(?i)(fileSize|limits\s*:|maxFileSize|max_size|MAX_SIZE|content-length|"
                        r"size\s*>\s*\d|1024\s*\*\s*1024)")
TYPE_CHECK = re.compile(r"(?i)(magic|sniff|file-type|fileTypeFromBuffer|\bmimetype\b.*===|"
                        r"ALLOWED_(MIME|EXT|TYPES)|allowedTypes|accept=)")


def e21_upload(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        if not UPLOAD_HANDLER.search(txt):
            continue
        if SIZE_LIMIT.search(txt) and TYPE_CHECK.search(txt):
            continue
        m = UPLOAD_HANDLER.search(txt)
        line = txt.count("\n", 0, m.start()) + 1
        lack = []
        if not SIZE_LIMIT.search(txt):
            lack.append("大小上限")
        if not TYPE_CHECK.search(txt):
            lack.append("真实类型校验（魔数嗅探）")
        out.append(hit(ctx.rel(p), line, "上传缺少：" + "、".join(lack), "P0"))
    return out


# ── E22 文件名参与路径 ────────────────────────────────────────────────

NAME_IN_PATH = re.compile(
    r"(?i)(path\.(join|resolve)\s*\([^)]*(originalname|original_name|file\.name|filename|"
    r"req\.file)|filename\s*:\s*(file\.)?originalname|\+\s*file\.name|"
    r"f['\"]\{[^}]*\.filename[^}]*\})")


def e22_filename_path(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if NAME_IN_PATH.search(line):
                out.append(hit(ctx.rel(p), i,
                               "原始文件名参与路径（路径穿越/双扩展名）", "P0"))
    return out


# ── E23 上传目录在 Web 根 ─────────────────────────────────────────────

PUBLIC_UPLOAD = re.compile(
    r"(?i)(public[/\\]uploads|uploads?[/\\].*public|express\.static\(\s*['\"][^'\"]*upload|"
    r"static\s*\('\/uploads|dest\s*:\s*['\"]\.?/?public)")


def e23_public_upload(ctx):
    out = []
    for p in ctx.files:
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if PUBLIC_UPLOAD.search(line):
                out.append(hit(ctx.rel(p), i,
                               "上传目录位于 Web 根（可被直接访问/执行）", "P0"))
    return out


# ── E24 事务内发消息 ──────────────────────────────────────────────────

TX_OPEN = re.compile(r"(?i)\.transaction\s*\(|BEGIN\s+TRANSACTION|with\s+transaction\(")
SEND_CALL = re.compile(r"(?i)(sendMail|sendEmail|sendSms|send_sms|sendPush|send_push|"
                       r"resend|twilio|nodemailer|\.send\(\s*['\"]|publish\(\s*['\"]|"
                       r"smtp|mailer)")


def e24_send_in_tx(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        ls = ctx.text(p).splitlines()
        for idx, line in enumerate(ls):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if not TX_OPEN.search(line):
                continue
            # 事务块内最多看 25 行
            block = block_after(ls, idx, 25)
            for off, w in enumerate(block, 1):
                if SEND_CALL.search(w) and not w.lstrip().startswith(("//", "#", "*")):
                    out.append(hit(ctx.rel(p), idx + 1 + off,
                                   "在数据库事务内发送消息（事务会被外部 API 拖住）", "P0"))
                    break
    return out


# ── E25 Webhook 未验签 ────────────────────────────────────────────────

WEBHOOK_HINT = re.compile(r"(?i)webhook|callback|notify_url|/hook")
# 只认「自己对外暴露的回调入口」。出站调用一个 /hook 地址不算——
# 初版写成「出现 hook 关键词就判」，把 `fetch(.../hook)` 误判成入站回调。
ROUTE_WITH_HOOK = re.compile(
    r"(?i)(\.(post|get|put|route)\s*\(\s*['\"`][^'\"`]*(hook|callback|notify)[^'\"`]*['\"`]"
    r"|@\w*(app|router|bp|blueprint)\.(post|get)\s*\(\s*['\"][^'\"]*(hook|callback)"
    r"|@(Post|Get)Mapping\s*\(\s*['\"][^'\"]*(hook|callback)"
    r"|(def|function|func)\s+\w*(webhook|callback)\w*\s*\()")
SIGN_VERIFY = re.compile(
    r"(?i)(createHmac|hmac\.new|hmac\.compare_digest|timingSafeEqual|verifySignature|"
    r"constructEvent|check_sign|signature|\bx-signature|wechatpay-signature|"
    r"X-Hub-Signature|sha256.*hmac)")


def e25_webhook_signature(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        m = ROUTE_WITH_HOOK.search(txt)
        if not m:
            continue
        if SIGN_VERIFY.search(txt):
            continue
        line = txt.count("\n", 0, m.start()) + 1
        out.append(hit(ctx.rel(p), line, "回调路由未见验签（可伪造事件）", "P0"))
    return out


# ── E26 OAuth 缺 state ────────────────────────────────────────────────

OAUTH_HINT = re.compile(r"(?i)(oauth|authorize\?|/authorize|openid|redirect_uri|code_challenge)")
STATE_TOKEN = re.compile(r"(?i)(\bstate\b|code_verifier|code_challenge|pkce)")


def e26_oauth_state(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        if not OAUTH_HINT.search(txt):
            continue
        if STATE_TOKEN.search(txt):
            continue
        m = OAUTH_HINT.search(txt)
        line = txt.count("\n", 0, m.start()) + 1
        out.append(hit(ctx.rel(p), line, "OAuth 流程未见 state/PKCE（可被 CSRF 绑定劫持）", "P0"))
    return out



# ── E27 客户端密钥泄露 ────────────────────────────────────────────────

PUBLIC_ENV = re.compile(r"(?i)(NEXT_PUBLIC_|VITE_|PUBLIC_|REACT_APP_|EXPO_PUBLIC_)\w+")
SECRET_WORD = re.compile(r"(?i)(SECRET|PRIVATE|SERVICE_ROLE|SERVICE_KEY|API_KEY|ACCESS_TOKEN|PASSWORD)")
CLIENT_EXT = (".tsx", ".jsx", ".vue", ".svelte", ".html", ".js", ".ts")


def e27_client_secret(ctx):
    out = []
    for p in ctx.files:
        if p.suffix not in CLIENT_EXT:
            continue
        low = str(p).lower()
        if any(k in low for k in ("/server/", "/api/", "route.ts", ".server.")):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            m = PUBLIC_ENV.search(line)
            if m and SECRET_WORD.search(line):
                out.append(hit(ctx.rel(p), i,
                               f"疑似把敏感项暴露到前端：{m.group(0)}", "P0"))
                continue
            if re.search(r"(?i)(service_role|serviceRoleKey|SUPABASE_SERVICE)", line) \
                    and not line.lstrip().startswith(("//", "*")):
                out.append(hit(ctx.rel(p), i, "service_role 密钥出现在客户端代码", "P0"))
    return out


# ── E28 弱默认密钥 ────────────────────────────────────────────────────

WEAK_SECRET = re.compile(
    r"(?i)(jwt[._]?secret|session[._]?secret|secret[._]?key)\s*[:=]\s*['\"]"
    r"(secret|changeme|change_me|your[-_]?secret|dev[-_]?secret|test|123456|password|"
    r"super[-_]?secret|my[-_]?secret)['\"]")
JWT_SIGN_LITERAL = re.compile(r"(?i)(sign|verify)\s*\([^)]{0,80}['\"](secret|changeme|test|123456)['\"]")


def e28_weak_secret(ctx):
    out = []
    for p in ctx.files:
        if ctx.is_test(p):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if WEAK_SECRET.search(line) or JWT_SIGN_LITERAL.search(line):
                out.append(hit(ctx.rel(p), i, "弱默认密钥（会被跨应用复用）", "P0"))
    return out


# ── E29 敏感端点无速率限制 ────────────────────────────────────────────

SENSITIVE_ROUTE = re.compile(
    r"(?i)(['\"][^'\"]*(login|signin|register|signup|reset|verify|otp|sms|code|"
    r"payment|charge|refund|withdraw)[^'\"]*['\"])")
RATE_LIMIT = re.compile(r"(?i)(rateLimit|rate_limit|ratelimit|slowDown|throttle|limiter|"
                        r"RateLimiter|@RateLimit|bucket|token_bucket|leaky)")


def e29_rate_limit(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        if not SENSITIVE_ROUTE.search(txt):
            continue
        if RATE_LIMIT.search(txt):
            continue
        m = SENSITIVE_ROUTE.search(txt)
        line = txt.count("\n", 0, m.start()) + 1
        out.append(hit(ctx.rel(p), line, "登录/短信/支付类端点未见速率限制", "P0"))
    return out


# ── E30 危险 HTML 注入（XSS） ─────────────────────────────────────────

XSS_SINK = re.compile(
    r"(?i)(dangerouslySetInnerHTML|v-html\s*=|\[innerHTML\]|innerHTML\s*=|"
    r"outerHTML\s*=|document\.write\(|insertAdjacentHTML\()")
SANITIZER = re.compile(r"(?i)(DOMPurify|sanitize|escapeHtml|xss\(|clean\()")


def e30_xss(ctx):
    out = []
    for p in ctx.files:
        if p.suffix not in CLIENT_EXT:
            continue
        txt = ctx.text(p)
        if not XSS_SINK.search(txt):
            continue
        for i, line in ctx.lines(p):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            if XSS_SINK.search(line) and not SANITIZER.search(line):
                out.append(hit(ctx.rel(p), i, "直接注入 HTML，未见消毒（XSS）", "P0"))
    return out


# ── E31 CORS 通配 ─────────────────────────────────────────────────────

CORS_WILD = re.compile(
    r"(?i)(origin\s*:\s*['\"]\*['\"]|Access-Control-Allow-Origin['\"]?\s*[,:]\s*['\"]\*['\"]|"
    r"allow_origins\s*=\s*\[\s*['\"]\*['\"])")


def e31_cors(ctx):
    out = []
    for p in ctx.files:
        if not ctx.is_backend(p):
            continue
        txt = ctx.text(p)
        m = CORS_WILD.search(txt)
        if not m:
            continue
        line = txt.count("\n", 0, m.start()) + 1
        cred = re.search(r"(?i)credentials\s*:\s*true|allow_credentials\s*=\s*True", txt)
        sev = "P0" if cred else "P1"
        out.append(hit(ctx.rel(p), line,
                       "CORS 允许任意来源" + ("，且带凭证（等同于关闭同源保护）" if cred else ""), sev))
    return out


# ── E32 重复代码块 ────────────────────────────────────────────────────

def e32_duplication(ctx):
    """连续 6 行以上完全相同（去空白），且出现在 ≥2 个文件 —— GitClear 的核心指标。"""
    out = []
    seen: dict[str, list[str]] = {}
    for p in ctx.files:
        if p.suffix not in (".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".java"):
            continue
        lines = [re.sub(r"\s+", "", l) for l in ctx.text(p).splitlines()]
        n = len(lines)
        for i in range(0, n - 5):
            block = lines[i:i + 6]
            if sum(1 for b in block if len(b) >= 3) < 6:
                continue
            key = "|".join(block)
            if len(key) < 90:
                continue
            seen.setdefault(key, []).append(f"{ctx.rel(p)}:{i + 1}")
    for key, where in seen.items():
        files = {w.rsplit(":", 1)[0] for w in where}
        if len(files) >= 2:
            out.append(hit(where[1] if len(where) > 1 else where[0].rsplit(":", 1)[0],
                           int(where[1].rsplit(":", 1)[1]) if len(where) > 1 else 0,
                           f"跨 {len(files)} 个文件存在 6 行以上重复（应抽公共实现）", "P1"))
    return out[:10]


# ── 注册表 ─────────────────────────────────────────────────────────────

# ── E33–E38 大厂规范可执行项 ──────────────────────────────────────────
# 依据：Stripe（幂等键冲突、错误信封、游标分页）与 Azure（202 长任务、204 删除、429 重试）

def e33_idem_conflict(ctx):
    """读了幂等键，却没处理"同 key 不同参数"的冲突。"""
    out = []
    for f in ctx.files:
        if not ctx.is_backend(f):
            continue
        if f.suffix not in (".js", ".ts", ".tsx", ".jsx", ".py", ".go", ".java"):
            continue  # 迁移/SQL/配置不是请求处理器
        txt = ctx.text(f)
        if not re.search(r"(?i)(idempotency[-_ ]?key|repeatability[-_ ]?request)", txt):
            continue
        if not re.search(r"(?i)(409|idempotency_error|on conflict|conflict)", txt):
            out.append(hit(ctx.rel(f), 1, "幂等键无冲突处理：同 key 不同参数必须 409/idempotency_error", "P0"))
    return out


def e34_pagination(ctx):
    """列表接口返回数组但没有游标/has_more。"""
    out = []
    for f in ctx.files:
        if not ctx.is_backend(f):
            continue
        txt = ctx.text(f)
        if not re.search(r"(?i)(select .*limit|\.limit\(|page_size|pageSize)", txt):
            continue
        if not re.search(r"(?i)(has_more|hasMore|next_page_token|nextPageToken|nextCursor|starting_after|page_token|cursor)", txt):
            out.append(hit(ctx.rel(f), 1, "列表接口无游标/has_more：offset 分页会重复/漏数据", "P1"))
    return out


def e35_lro(ctx):
    """长任务在请求里同步挂起，没有 202 + 轮询。"""
    out = []
    for f in ctx.files:
        if not ctx.is_backend(f):
            continue
        txt = ctx.text(f)
        if re.search(r"(?i)(sleep\(|while true|setTimeout\([^)]*,\s*[0-9]{4,})", txt) and not re.search(r"\b202\b", txt):
            out.append(hit(ctx.rel(f), 1, "长任务同步挂起：应返回 202 + 轮询地址", "P1"))
    return out


def e36_error_shape(ctx):
    """4xx 错误对象缺 code/param/type，前端无法定位。"""
    out = []
    for f in ctx.files:
        if not ctx.is_backend(f):
            continue
        for i, line in ctx.lines(f):
            if re.search(r"status\(\s*4\d\d\s*\)\s*\.json\(", line) or re.search(r"res\.(json|send)\(.*(error|message)", line):
                txt = ctx.text(f)
                if not re.search(r"\b(code|param|type)\b\s*:", txt):
                    out.append(hit(ctx.rel(f), i, "错误对象缺 code/param/type（机器不可读）", "P1"))
                    break
    return out


def e37_delete_204(ctx):
    """DELETE 未返回 204。"""
    out = []
    for f in ctx.files:
        if not ctx.is_backend(f):
            continue
        txt = ctx.text(f)
        if re.search(r"(?i)(router|app)\.(delete|remove)\(", txt) and not re.search(r"\b204\b", txt):
            out.append(hit(ctx.rel(f), 1, "DELETE 应返回 204（且资源不存在也 204，勿 404）", "P1"))
    return out


def e38_rate_retry_after(ctx):
    """返回 429 但没有 Retry-After。"""
    out = []
    for f in ctx.files:
        if not ctx.is_backend(f):
            continue
        txt = ctx.text(f)
        if re.search(r"\b429\b", txt) and not re.search(r"(?i)retry-after", txt):
            out.append(hit(ctx.rel(f), 1, "429 未带 Retry-After，客户端无法退避", "P1"))
    return out

GATES = [
    ("E01", "入口参数未校验", e01_input, "读 req.body/request.json 却全项目无校验库"),
    ("E02", "SQL 与命令拼接", e02_injection, "拼接串进入 query/execute/shell"),
    ("E03", "金额用浮点类型", e03_money, "money/float 列，金额运算走 toFixed"),
    ("E04", "多写无事务", e04_transaction, "同文件 2 处以上写操作，无事务边界"),
    ("E05", "循环内 IO（N+1）", e05_n_plus_one, "for/forEach 内 await 数据库或网络"),
    ("E06", "静默吞异常", e06_swallow, "catch{} / except: pass / 返回假值"),
    ("E07", "硬编码密钥", e07_secrets, "key/secret/token 赋字面值或真实前缀"),
    ("E08", "路由无鉴权", e08_route_auth, "路由文件零鉴权判断"),
    ("E09", "越权（IDOR）", e09_idor, "按请求 id 直取，无归属过滤"),
    ("E10", "列表查询无上限", e10_unbounded, "findMany/SELECT 无 take/limit"),
    ("E11", "外部调用无超时", e11_timeout, "fetch/axios/requests 无 timeout/signal"),
    ("E12", "扣减无守卫", e12_concurrency, "SET stock=stock-1 无 where >= 守卫"),
    ("E13", "无界重试", e13_retry, "while(true) 重试无次数与退避"),
    ("E14", "时间未带时区", e14_time, "datetime.now()/time.time() 无 tz"),
    ("E15", "资金写无幂等", e15_idempotency, "payment/order 类 POST 无幂等键"),
    ("E16", "日志泄敏", e16_log_pii, "日志打印 token/密码/身份证/手机号"),
    ("E17", "关联列无外键索引", e17_index, "建表 xxx_id 无 REFERENCES 无索引"),
    ("E18", "环境变量静默兜底", e18_env_default, "SECRET/URL 带字面默认值"),
    ("E19", "破坏性迁移无回滚", e19_migration, "DROP/TRUNCATE 无 down/备份"),
    ("E20", "调试残留", e20_debug_leftover, "debugger / pdb / 硬编码 localhost"),
    ("E21", "上传未限大小/类型", e21_upload, "有上传处理器但缺大小上限或魔数嗅探"),
    ("E22", "文件名参与路径", e22_filename_path, "originalname 拼进 path/存储键"),
    ("E23", "上传目录在 Web 根", e23_public_upload, "public/uploads 或 static 暴露上传目录"),
    ("E24", "事务内发消息", e24_send_in_tx, "transaction 块内调用邮件/短信/推送"),
    ("E25", "Webhook 未验签", e25_webhook_signature, "回调路由无 HMAC/签名校验"),
    ("E26", "OAuth 缺 state", e26_oauth_state, "授权流程无 state/PKCE"),
    ("E27", "客户端密钥泄露", e27_client_secret, "NEXT_PUBLIC_/VITE_ 前缀暴露敏感项、service_role 进前端"),
    ("E28", "弱默认密钥", e28_weak_secret, "jwt secret = 'secret' / sign(..., 'test')"),
    ("E29", "敏感端点无限流", e29_rate_limit, "登录/短信/支付路由无 rateLimit"),
    ("E30", "危险 HTML 注入", e30_xss, "innerHTML/dangerouslySetInnerHTML 未消毒"),
    ("E31", "CORS 通配", e31_cors, "origin:* 且带 credentials"),
    ("E32", "跨文件重复代码", e32_duplication, "6 行以上完全相同出现在 ≥2 文件"),
    ("E33", "幂等键无冲突处理", e33_idem_conflict, "同 key 不同参数未 409"),
    ("E34", "分页缺游标", e34_pagination, "列表无 has_more/cursor"),
    ("E35", "长任务同步挂起", e35_lro, "长任务未返回 202"),
    ("E36", "错误缺机器可读字段", e36_error_shape, "错误对象无 code/param/type"),
    ("E37", "DELETE 未返回 204", e37_delete_204, "delete 未 204"),
    ("E38", "429 缺 Retry-After", e38_rate_retry_after, "429 无重试头"),
]


def parse_args(argv):
    """拆参数：认识的是选项，不认识的一律报错。

    早先版本用兜底条件，写错的门禁 ID 会静默跑全部——别的门禁失败会让人
    以为是刚改的那条出错。宁可报错，也不猜。
    """
    opts = {"json": False, "all": False, "list": False, "root": None, "min_sev": "P1"}
    positional = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--list":
            opts["list"] = True
        elif a == "--json":
            opts["json"] = True
        elif a == "--all":
            opts["all"] = True
        elif a == "--root":
            if i + 1 >= len(argv):
                return None, None, "--root 缺少路径"
            opts["root"] = argv[i + 1]
            i += 1
        elif a == "--min-sev":
            if i + 1 >= len(argv):
                return None, None, "--min-sev 缺少级别"
            lv = argv[i + 1].upper()
            if lv not in ("P0", "P1"):
                return None, None, "--min-sev 只接受 P0 / P1"
            opts["min_sev"] = lv
            i += 1
        elif a.startswith("-"):
            return None, None, f"不认识的选项：{a}"
        else:
            positional.append(a.upper())
        i += 1
    known = {g[0] for g in GATES}
    bad = [p for p in positional if p not in known]
    if bad:
        return None, None, f"不认识的门禁：{' '.join(bad)}（用 E01–E20）"
    return opts, positional, None


def main(argv):
    args = argv[1:]
    opts, positional, err = parse_args(args)
    if err:
        print(f"[参数错误] {err}")
        return 2

    if opts["list"]:
        print(f"{'ID':<5}{'门禁':<20}检测点")
        print("-" * 78)
        for gid, name, fn, why in GATES:
            print(f"{gid:<5}{name:<20}{why}")
        print("\n全部命中即 exit 1。P0 先修，P1 至少要知情。")
        return 0

    cfg = dict(DEFAULTS)
    root = find_root(opts["root"])
    cfg_path = root / "gates.config.json"
    if cfg_path.exists():
        try:
            cfg.update(json.loads(cfg_path.read_text("utf-8")).get("engineering", {}))
        except Exception as e:
            print(f"[配置错误] gates.config.json 读不了：{e}")
            return 2

    min_sev = opts["min_sev"]
    picked = [g for g in GATES
              if opts["all"] or not positional or g[0] in positional]

    ctx = Ctx(root, cfg)
    print(f"工程门禁 · 根 {root} · 扫描 {len(ctx.files)} 个文件\n")

    all_hits = []
    summary = []
    for gid, name, fn, why in picked:
        try:
            hits = fn(ctx) or []
        except Exception as e:
            hits = [hit("<checker>", 0, f"检查器自身出错：{type(e).__name__}: {e}", "P0")]
        if min_sev == "P0":
            hits = [h for h in hits if h["sev"] == "P0"]
        summary.append((gid, name, len(hits)))
        if hits:
            print(f"── {gid} {name} · {len(hits)} 处")
            for h in hits[:20]:
                print(f"   {h['file']}:{h['line']}  [{h['sev']}] {h['msg']}")
            if len(hits) > 20:
                print(f"   … 另有 {len(hits) - 20} 处")
            print()
            all_hits.extend([{**h, "gate": gid, "gateName": name} for h in hits])

    print("=" * 60)
    for gid, name, n in summary:
        state = "PASS" if n == 0 else f"{n} FAIL"
        print(f"{gid} {name:<18}{state}")

    p0 = sum(1 for h in all_hits if h["sev"] == "P0")
    p1 = len(all_hits) - p0
    print("=" * 60)
    print(f"合计：P0 {p0} · P1 {p1} · 命中门禁 {sum(1 for _, _, n in summary if n)}/{len(summary)}")

    if opts["json"]:
        print(json.dumps({"root": str(root), "hits": all_hits,
                          "summary": [{"id": g, "name": n, "count": c} for g, n, c in summary]},
                         ensure_ascii=False, indent=2))

    if all_hits:
        print("\n[FAIL] 有命中。这些缺陷语法合法、能跑通、只在上线后出事。")
        print("先修 P0；P1 若判断是误报，在代码里写一句为什么安全（而不是删检查）。")
        return 1
    print(f"\n[OK] {len(summary)} 条工程门禁全过。")
    print("提醒：门禁只覆盖已知模式。业务规则、权限矩阵仍需人确认。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
