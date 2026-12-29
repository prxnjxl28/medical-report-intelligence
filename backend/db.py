"""Database layer: SQLite for local dev, PostgreSQL in production.

Set DATABASE_URL=postgresql://... (use your provider's pooled/PgBouncer
connection string on serverless) to use Postgres; otherwise SQLite at
DATABASE_PATH. Existing code speaks a small SQLite dialect (?, lastrowid,
INSERT OR IGNORE/REPLACE, executescript); this adapter translates it so the
same handlers run unchanged on both. Transactions commit on clean exit of
``with connect() as c:`` and roll back on error.
"""
import os, re, sqlite3

_NO_ID = {"sessions", "org_members", "schema_migrations", "user_preferences"}
_REPLACE = {
 "push_subscriptions": " ON CONFLICT(endpoint) DO UPDATE SET user_id=EXCLUDED.user_id,keys=EXCLUDED.keys,created_at=EXCLUDED.created_at",
 "org_members": " ON CONFLICT(org_id,user_id) DO UPDATE SET role=EXCLUDED.role",
 "dose_logs": " ON CONFLICT(medication_id,scheduled_at) DO UPDATE SET status=EXCLUDED.status,created_at=EXCLUDED.created_at",
 "user_preferences": " ON CONFLICT(user_id) DO UPDATE SET push_enabled=EXCLUDED.push_enabled,kinds=EXCLUDED.kinds",
}

def database_url():
    return os.environ.get("DATABASE_URL", "").strip()

def is_postgres(path=None):
    return path is None and database_url().startswith(("postgres://", "postgresql://"))

def translate(sql):
    """SQLite dialect -> PostgreSQL. Pure function, unit-tested."""
    s = sql.strip()
    m = re.match(r"INSERT OR IGNORE INTO (\w+)", s, re.I)
    if m:
        s = re.sub(r"INSERT OR IGNORE", "INSERT", s, flags=re.I)
        s += " ON CONFLICT (dedupe_key) DO NOTHING" if m.group(1) == "notifications" else " ON CONFLICT DO NOTHING"
    m = re.match(r"INSERT OR REPLACE INTO (\w+)", s, re.I)
    if m:
        s = re.sub(r"INSERT OR REPLACE", "INSERT", s, flags=re.I) + _REPLACE.get(m.group(1), " ON CONFLICT DO NOTHING")
    s = s.replace("MAX(quantity-1,0)", "GREATEST(quantity-1,0)")
    s = s.replace("?", "%s")
    return s

def translate_ddl(script):
    s = script.replace("INTEGER PRIMARY KEY", "BIGSERIAL PRIMARY KEY")
    s = re.sub(r"\bREAL\b", "DOUBLE PRECISION", s)
    return s

class Row(dict):
    def __getitem__(self, k):
        if isinstance(k, int):
            return list(self.values())[k]
        return super().__getitem__(k)

class _PgCursor:
    def __init__(self, conn):
        self._conn = conn; self._cur = conn._raw.cursor(); self.lastrowid = None
    @property
    def rowcount(self): return self._cur.rowcount
    def execute(self, sql, params=()):
        pragma = re.match(r"PRAGMA table_info\((\w+)\)", sql.strip(), re.I)
        if pragma:
            self._cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name=%s ORDER BY ordinal_position", (pragma.group(1),))
            self._rows = [Row(cid=i, name=r["column_name"]) for i, r in enumerate(self._cur.fetchall())]
            return self
        self._rows = None
        q = translate(sql)
        ins = re.match(r"INSERT INTO (\w+)", q, re.I)
        want_id = bool(ins and ins.group(1) not in _NO_ID and "RETURNING" not in q.upper()
                       and "ON CONFLICT" not in q.upper())
        if want_id: q += " RETURNING id"
        self._cur.execute(q, tuple(params))
        if want_id:
            r = self._cur.fetchone(); self.lastrowid = r["id"] if r else None
        return self
    def executescript(self, script):
        for stmt in translate_ddl(script).split(";"):
            if stmt.strip(): self._cur.execute(stmt)
        return self
    def fetchone(self):
        if self._rows is not None:
            return self._rows.pop(0) if self._rows else None
        r = self._cur.fetchone(); return Row(r) if r is not None else None
    def fetchall(self):
        if self._rows is not None:
            rows, self._rows = self._rows, []; return rows
        return [Row(r) for r in self._cur.fetchall()]
    def __iter__(self): return iter(self.fetchall())

class _PgConnection:
    dialect = "postgres"
    def __init__(self, url):
        import psycopg
        from psycopg.rows import dict_row
        # Serverless: one short-lived connection per request; point DATABASE_URL
        # at a pooler (PgBouncer/Supabase/Neon pooled) in production.
        self._raw = psycopg.connect(url, row_factory=dict_row, connect_timeout=10,
                                    options="-c statement_timeout=15000")
    def execute(self, sql, params=()): return _PgCursor(self).execute(sql, params)
    def executescript(self, script): return _PgCursor(self).executescript(script)
    def commit(self): self._raw.commit()
    def rollback(self): self._raw.rollback()
    def close(self): self._raw.close()
    def __enter__(self): return self
    def __exit__(self, exc, *_):
        try:
            self.rollback() if exc else self.commit()
        finally: self.close()
        return False

class _SqliteConnection:
    dialect = "sqlite"
    def __init__(self, path):
        self._raw = sqlite3.connect(path); self._raw.row_factory = sqlite3.Row
        self._raw.execute("PRAGMA foreign_keys=ON")
    def execute(self, sql, params=()): return self._raw.execute(sql, params)
    def executescript(self, script): return self._raw.executescript(script)
    def commit(self): self._raw.commit()
    def rollback(self): self._raw.rollback()
    def close(self): self._raw.close()
    def __enter__(self): return self
    def __exit__(self, exc, *_):
        try:
            self.rollback() if exc else self.commit()
        finally: self.close()
        return False

def connect(path=None):
    """Explicit path (tests/local) -> SQLite. No path + DATABASE_URL -> Postgres."""
    if is_postgres(path):
        return _PgConnection(database_url())
    if path is None:
        path = os.environ.get("DATABASE_PATH") or os.path.join(os.path.dirname(__file__), "family_health.db")
    return _SqliteConnection(path)
