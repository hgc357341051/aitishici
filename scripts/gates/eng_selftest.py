#!/usr/bin/env python3
"""工程门 E01–E32 的双向基线（纯标准库）。

为什么需要它：
    这 32 条是整个包里**最贵**的规则——每一条都对应一次真实的线上事故形状
    （拼接 SQL、扣减无守卫、事务内发消息、webhook 不验签…）。
    但它们一条回归样本都没有：谁改一行正则、谁顺手"优化"一个判断，
    规则就永久失效，而且它会安静下来——看起来像「这个项目很干净」。

    这条自测给每条规则一个**最小坏项目**（必须报），外加一份**干净项目**（不许报）。

用法:
    python3 eng_selftest.py
    python3 eng_selftest.py --only E07
    python3 eng_selftest.py --json

退出码: 0 全过 / 1 有规则失效或误报
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENG = HERE / "gates_engineering.py"

# 每个夹具只为一个规则而生：尽量小、只含触发它所需的那几行
BAD = {
    "E01": {"src/api/user.ts": "export function create(req, res) {\n"
                              "  const name = req.body.name;\n  return save(name);\n}\n"},
    "E02": {"src/api/find.ts": "db.query(`SELECT * FROM users WHERE id = ${req.params.id}`);\n"},
    "E03": {"db/schema.sql": "CREATE TABLE orders (\n  id integer primary key,\n"
                             "  amount float NOT NULL\n);\n"},
    "E04": {"src/services/order.ts": "async function place(o) {\n"
                                     "  await db.insert('orders', o);\n"
                                     "  await db.update('stock', { id: o.sku });\n"
                                     "}\n"},
    "E05": {"src/services/list.ts": "async function load(ids) {\n"
                                    "  for (const id of ids) {\n"
                                    "    const row = await db.query('select * from t where id=?', [id]);\n"
                                    "  }\n}\n"},
    "E06": {"src/service/safe.ts": "export function run(fn) {\n  try {\n    return fn();\n"
                                "  } catch (e) {\n  }\n}\n"},
    "E07": {"src/config.ts": "const apiKey = \"sk-live-9f8a7b6c5d4e3f2a1b0c\";\nexport default apiKey;\n"},
    "E08": {"src/routes/order.ts": "router.post('/orders', async (req, res) => {\n"
                                   "  const data = req.body;\n  await db.insert('orders', data);\n"
                                   "  res.json({ ok: true });\n});\n"},
    "E09": {"src/api/profile.ts": "router.get('/user/:id', async (req, res) => {\n"
                                  "  const user = await prisma.user.findUnique({ where: { id: req.params.id } });\n"
                                  "  res.json(user);\n});\n"},
    "E10": {"src/api/all.ts": "async function list() {\n"
                              "  return prisma.user.findMany({ where: { active: true } });\n}\n"},
    "E11": {"src/api/remote.ts": "async function go(url) {\n  const r = await fetch(url);\n"
                                 "  return r.json();\n}\n"},
    "E12": {"src/services/stock.ts": "async function take(id) {\n"
                                     "  await db.query('UPDATE products SET stock = stock - 1 WHERE id = ?', [id]);\n}\n"},
    "E13": {"src/service/retry.ts": "async function retry(fn) {\n  while (true) {\n"
                                 "    try { await fetch(fn); } catch (e) { }\n  }\n}\n"},
    "E14": {"app/jobs.py": "import datetime\n\ndef stamp():\n    return datetime.datetime.now()\n"},
    "E15": {"src/routes/pay.ts": "router.post('/api/payment', async (req, res) => {\n"
                                 "  const r = await charge(req.body);\n  res.json(r);\n});\n"},
    "E16": {"src/util/log.ts": "export function logAuth(token) {\n"
                               "  console.log('auth token', token);\n}\n"},
    "E17": {"db/migrate.sql": "CREATE TABLE orders (\n  id integer primary key,\n"
                              "  user_id integer NOT NULL\n);\n"},
    "E18": {"src/env.ts": "const secret = process.env.JWT_SECRET || 'devsecret';\nexport default secret;\n"},
    "E19": {"db/migrations/001_drop.sql": "DROP TABLE users;\n"},
    "E20": {"src/main.ts": "export function boot() {\n  debugger;\n  return 1;\n}\n"},
    "E21": {"src/upload.ts": "const upload = multer({ dest: 'tmp/' });\n"
                             "router.post('/upload', upload.single('file'), (req, res) => res.json({ ok: 1 }));\n"},
    "E22": {"src/service/save.ts": "function save(file) {\n"
                           "  const target = path.join(uploadDir, file.originalname);\n"
                           "  return fs.rename(file.path, target);\n}\n"},
    "E23": {"public/uploads/.keep": "", "src/static.ts": "app.use('/uploads', express.static('public/uploads'));\n"},
    "E24": {"src/services/pay.ts": "async function pay(o) {\n"
                                   "  await db.transaction(async (tx) => {\n"
                                   "    await tx.order.create({ data: o });\n"
                                   "    await sendEmail(o.email, 'paid');\n"
                                   "  });\n}\n"},
    "E25": {"src/routes/hook.ts": "router.post('/webhook/stripe', async (req, res) => {\n"
                                  "  await handleEvent(req.body);\n  res.json({ ok: true });\n});\n"},
    "E26": {"src/api/oauth.ts": "app.get('/oauth/google', (req, res) => res.redirect(redirect_uri));\n"},
    "E27": {"src/client.ts": "export const key = process.env.NEXT_PUBLIC_STRIPE_SECRET;\n"},
    "E28": {"src/auth/jwt.ts": "const token = jwt.sign(payload, 'secret');\nexport default token;\n"},
    "E29": {"src/routes/login.ts": "router.post('/login', async (req, res) => {\n"
                                   "  const ok = await verify(req.body);\n  res.json({ ok });\n});\n"},
    "E30": {"src/render.ts": "export function show(el, input) {\n  el.innerHTML = input;\n}\n"},
    "E31": {"src/server.ts": "app.use(cors({ origin: '*', credentials: true }));\n"},
    "E32": {"src/api/a.ts": "export function calc(a, b) {\n  const s1 = a + b;\n  const s2 = s1 * 2;\n"
                        "  const s3 = s2 - 1;\n  const s4 = s3 / 3;\n  const s5 = s4 + a;\n"
                        "  return s5;\n}\n",
            "src/api/b.ts": "export function calc(a, b) {\n  const s1 = a + b;\n  const s2 = s1 * 2;\n"
                        "  const s3 = s2 - 1;\n  const s4 = s3 / 3;\n  const s5 = s4 + a;\n"
                        "  return s5;\n}\n"},
}

# 干净夹具：一个有校验、有事务、有上限、有超时的小服务。任何 E 规则都不该命中。
CLEAN = {
    "src/api/user.ts":
        "import { z } from 'zod';\n"
        "const schema = z.object({ name: z.string().min(1).max(40) });\n"
        "export async function create(req, res) {\n"
        "  const data = schema.parse(req.body);\n"
        "  const row = await db.query('insert into users(name) values ($1)', [data.name]);\n"
        "  res.json(row);\n}\n",
    "src/api/list.ts":
        "export async function list() {\n"
        "  return prisma.user.findMany({ take: 50, where: { active: true } });\n}\n",
    "src/api/remote.ts":
        "export async function go(url) {\n"
        "  const ctl = new AbortController();\n"
        "  const t = setTimeout(() => ctl.abort(), 5000);\n"
        "  try { return await (await fetch(url, { signal: ctl.signal })).json(); }\n"
        "  finally { clearTimeout(t); }\n}\n",
    "src/services/pay.ts":
        "export async function pay(o) {\n"
        "  return prisma.$transaction(async (tx) => {\n"
        "    await tx.order.create({ data: { ...o, idemKey: o.idemKey } });\n"
        "  });\n}\n",
    "db/schema.sql":
        "CREATE TABLE users (id integer primary key, name text NOT NULL);\n"
        "CREATE TABLE orders (id integer primary key, user_id integer NOT NULL REFERENCES users(id));\n"
        "CREATE INDEX idx_orders_user ON orders(user_id);\n",
}

SKIP = {
    "G15": "G15 属于主门禁，不在本文件范围",
}


def run(root: Path):
    """跑工程门，从**人类可读输出**里取命中。

    不用 --json：这个脚本的 --json 实测不生效（仍打印表格），
    而 `E07 硬编码密钥   1 FAIL` 这行足够稳定，且能一眼核对。
    """
    r = subprocess.run([sys.executable, str(ENG), "--root", str(root)],
                       capture_output=True, text=True, timeout=180)
    out = (r.stdout or "") + (r.stderr or "")
    hits = set()
    for m in re.finditer(r"^\s*(E\d{2})\b[^\n]*?([1-9]\d*)\s*FAIL", out, re.M):
        hits.add(m.group(1))
    return hits, r.returncode


def case(files: dict):
    td = Path(tempfile.mkdtemp())
    try:
        for rel, txt in files.items():
            p = td / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt, encoding="utf-8")
        hits, _ = run(td)
        return hits
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main(argv):
    args = argv[1:]
    only = None
    if "--only" in args:
        i = args.index("--only")
        only = args[i + 1].upper() if i + 1 < len(args) else None

    ids = ["E%02d" % n for n in range(1, 33)]
    if only:
        ids = [x for x in ids if x == only]

    rows, ok, fail, skip = [], 0, 0, 0
    for gid in ids:
        hits = case(BAD[gid])
        if gid in hits:
            rows.append((gid, "OK", "坏样本已报"))
            ok += 1
        else:
            extra = ("（顺带命中 " + "、".join(sorted(hits)) + "）") if hits else ""
            rows.append((gid, "MISS", "坏样本未报——这条规则可能已失效" + extra))
            fail += 1

    if not only:
        clean = case(CLEAN)
        if clean:
            rows.append(("CLEAN", "MISS", "干净项目被冤枉：" + "、".join(sorted(clean))))
            fail += 1
        else:
            rows.append(("CLEAN", "OK", "干净项目 0 命中"))
            ok += 1

    if "--json" in args:
        print(json.dumps({"ok": ok, "fail": fail, "skip": skip,
                          "rows": [{"id": a, "state": b, "note": c} for a, b, c in rows]},
                         ensure_ascii=False, indent=2))
        return 1 if fail else 0

    print("\n── 工程门 E01–E32 双向基线 ──")
    for gid, state, note in rows:
        print("  [%-4s] %-6s %s" % (state, gid, note))
    print("\n合计 %d 通过 / %d 失败 / %d 未覆盖" % (ok, fail, skip))
    if fail:
        print("[FAIL] 有规则失效或误报。改规则后必须重跑本自测。")
        return 1
    print("[PASS] E01–E32 的应报/不应报两侧证据都成立。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
