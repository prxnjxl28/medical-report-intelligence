"""Family Health Memory Phase 1: auth, profiles, documents, timeline, trends.
PostgreSQL via DATABASE_URL in production; SQLite (DATABASE_PATH) locally.
Passwords PBKDF2-HMAC-SHA256, session tokens stored hashed. Every record is
owner-scoped: a user can only access family members they created.
Only user-confirmed extracted values are stored; original files are never stored.
"""
import hashlib, hmac, os, re, secrets, time
from datetime import date
from db import connect
from health_platform import handle_platform, handle_public, init_platform

SESSION_TTL = 30 * 24 * 3600
_INITIALISED = set()

def _db(path=None):
    return connect(path)

def init_db(path=None):
    key = path or os.environ.get("DATABASE_URL") or "default"
    if key in _INITIALISED: return
    with _db(path) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,
          pw_hash TEXT NOT NULL,salt TEXT NOT NULL,created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER NOT NULL
          REFERENCES users(id) ON DELETE CASCADE,expires_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS family_members(id INTEGER PRIMARY KEY,owner_id INTEGER NOT NULL
          REFERENCES users(id) ON DELETE CASCADE,name TEXT NOT NULL,relation TEXT DEFAULT '',
          birth_year INTEGER,sex TEXT DEFAULT '',created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY,member_id INTEGER NOT NULL
          REFERENCES family_members(id) ON DELETE CASCADE,title TEXT NOT NULL,doc_date TEXT NOT NULL,
          kind TEXT DEFAULT 'lab_report',created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY,document_id INTEGER NOT NULL
          REFERENCES documents(id) ON DELETE CASCADE,param_id TEXT NOT NULL,value REAL NOT NULL,
          unit TEXT DEFAULT '',ref_low REAL,ref_high REAL);
        CREATE INDEX IF NOT EXISTS ix_obs ON observations(param_id);
        CREATE INDEX IF NOT EXISTS ix_members_owner ON family_members(owner_id);
        CREATE INDEX IF NOT EXISTS ix_docs_member ON documents(member_id,doc_date);
        CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
        CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,applied_at INTEGER NOT NULL);
        """)
        init_platform(c)
        c.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES(1,?)",
                  (int(time.time()),)) if c.dialect == "sqlite" else             c.execute("INSERT INTO schema_migrations(version,applied_at) VALUES(1,?) ON CONFLICT DO NOTHING",
                      (int(time.time()),))
    _INITIALISED.add(key)

def _hash(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
def _err(code, msg, status): return status, {"ok": False, "code": code, "error": msg}

def _session(c, uid):
    tok = secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions VALUES(?,?,?)",
              (hashlib.sha256(tok.encode()).hexdigest(), uid, int(time.time()) + SESSION_TTL))
    return tok

def _user(c, token):
    if not token: return None
    r = c.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>?",
                  (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
    return r["user_id"] if r else None

def _member(c, uid, mid):
    return c.execute("SELECT * FROM family_members WHERE id=? AND owner_id=?", (mid, uid)).fetchone()

def handle(method, path, body=None, token=None, db_path=None):
    """Shared dispatch for FastAPI + zero-dep server. Returns (status, dict)."""
    body = body or {}; init_db(db_path)
    with _db(db_path) as c:
        if path in ("/api/auth/register", "/api/auth/login") and method == "POST":
            email = str(body.get("email", "")).strip().lower(); pw = str(body.get("password", ""))
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(pw) < 8:
                return _err("invalid_credentials", "Enter a valid email and a password of at least 8 characters.", 400)
            if path.endswith("register"):
                if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                    return _err("email_exists", "An account with this email already exists. Please sign in.", 409)
                salt = secrets.token_hex(16)
                uid = c.execute("INSERT INTO users(email,pw_hash,salt,created_at) VALUES(?,?,?,?)",
                                (email, _hash(pw, salt), salt, int(time.time()))).lastrowid
            else:
                u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                digest = _hash(pw, u["salt"] if u else "00" * 16)
                if not u or not hmac.compare_digest(digest, u["pw_hash"]):
                    return _err("invalid_login", "Email or password is incorrect.", 401)
                uid = u["id"]
            return 200, {"ok": True, "token": _session(c, uid), "email": email}
        public = handle_public(c, method, path, body)
        if public is not None: return public
        uid = _user(c, token)
        if not uid: return _err("unauthorized", "Please sign in.", 401)
        if path == "/api/auth/logout" and method == "POST":
            c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
            return 200, {"ok": True}
        if path == "/api/family/members" and method == "GET":
            rows = c.execute("SELECT id,name,relation,birth_year,sex FROM family_members WHERE owner_id=? ORDER BY id", (uid,)).fetchall()
            return 200, {"ok": True, "members": [dict(r) for r in rows]}
        if path == "/api/family/members" and method == "POST":
            name = str(body.get("name", "")).strip()[:80]
            if not name: return _err("name_required", "Please enter a name.", 400)
            by = body.get("birth_year")
            mid = c.execute("INSERT INTO family_members(owner_id,name,relation,birth_year,sex,created_at) VALUES(?,?,?,?,?,?)",
                (uid, name, str(body.get("relation", ""))[:40], int(by) if str(by or "").isdigit() else None,
                 str(body.get("sex", ""))[:20], int(time.time()))).lastrowid
            return 201, {"ok": True, "member": dict(_member(c, uid, mid))}
        m = re.fullmatch(r"/api/family/members/(\d+)/(documents|timeline|trends)", path)
        if m:
            mid, what = int(m.group(1)), m.group(2)
            if not _member(c, uid, mid): return _err("not_found", "Family member not found.", 404)
            if what == "documents" and method == "POST":
                if body.get("consent") is not True:
                    return _err("consent_required", "Please confirm consent to save these values.", 403)
                values = body.get("values") or {}
                clean = {}
                for k, v in values.items():
                    val = v.get("value") if isinstance(v, dict) else v
                    try: clean[str(k)[:80]] = (float(val), v if isinstance(v, dict) else {})
                    except (TypeError, ValueError): pass
                if not clean: return _err("no_values", "No confirmed values to save.", 400)
                doc_date = str(body.get("doc_date") or date.today().isoformat())[:10]
                did = c.execute("INSERT INTO documents(member_id,title,doc_date,kind,created_at) VALUES(?,?,?,?,?)",
                    (mid, str(body.get("title") or "Lab report")[:120], doc_date,
                     str(body.get("kind") or "lab_report")[:40], int(time.time()))).lastrowid
                for k, (val, meta) in clean.items():
                    c.execute("INSERT INTO observations(document_id,param_id,value,unit,ref_low,ref_high) VALUES(?,?,?,?,?,?)",
                        (did, k, val, str(meta.get("unit", ""))[:30], meta.get("ref_low"), meta.get("ref_high")))
                return 201, {"ok": True, "document_id": did, "saved_values": len(clean)}
            if what in ("documents", "timeline") and method == "GET":
                docs = []
                for d in c.execute("SELECT * FROM documents WHERE member_id=? ORDER BY doc_date DESC,id DESC", (mid,)):
                    obs = c.execute("SELECT param_id,value,unit,ref_low,ref_high FROM observations WHERE document_id=?", (d["id"],)).fetchall()
                    docs.append({**dict(d), "values": {o["param_id"]: o["value"] for o in obs},
                                 "observations": [dict(o) for o in obs]})
                return 200, {"ok": True, "documents": docs, "timeline": docs}
            if what == "trends" and method == "GET":
                series = {}
                for r in c.execute("""SELECT o.param_id,o.value,o.unit,d.doc_date FROM observations o
                    JOIN documents d ON d.id=o.document_id WHERE d.member_id=? ORDER BY d.doc_date,d.id""", (mid,)):
                    series.setdefault(r["param_id"], []).append(
                        {"date": r["doc_date"], "value": r["value"], "unit": r["unit"]})
                return 200, {"ok": True, "trends": series}
        result = handle_platform(c, uid, method, path, body, _member)
        if result is not None: return result
        return _err("not_found", "Not found.", 404)
