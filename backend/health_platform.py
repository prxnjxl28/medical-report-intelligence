"""Phase 2-5: medicines/reminders, Hindi assistant, B2B, sharing, export.

Shared by FastAPI + zero-dep server through family.handle(). All records are
owner-scoped (or organisation-role-scoped). Educational only: never diagnose,
never change a dose, never recommend a substitute, and never create a
confirmed schedule from unconfirmed OCR.
"""
import hashlib, hmac, json, os, re, secrets, time
import push as webpush
from datetime import date, datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

def _err(code, msg, status): return status, {"ok": False, "code": code, "error": msg}
def _now(): return int(time.time())
def _s(v, n=160): return str(v or "").strip()[:n]
def _audit(c, uid, action, detail=""):
    c.execute("INSERT INTO audit_logs(user_id,action,detail,created_at) VALUES(?,?,?,?)",
              (uid, action, _s(detail, 200), _now()))
def _notify(c, uid, kind, title, body, dedupe):
    c.execute("INSERT OR IGNORE INTO notifications(user_id,kind,title,body,dedupe_key,created_at)"
              " VALUES(?,?,?,?,?,?)", (uid, kind, title, body, dedupe, _now()))

def init_platform(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS medications(id INTEGER PRIMARY KEY,member_id INTEGER NOT NULL
      REFERENCES family_members(id) ON DELETE CASCADE,name TEXT NOT NULL,generic TEXT DEFAULT '',
      dosage TEXT DEFAULT '',frequency TEXT DEFAULT '',times TEXT DEFAULT '[]',timezone TEXT DEFAULT 'Asia/Kolkata',
      start_date TEXT NOT NULL,end_date TEXT,food TEXT DEFAULT '',status TEXT DEFAULT 'active',
      quantity REAL,refill_threshold REAL,source TEXT DEFAULT 'manual',created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS dose_logs(id INTEGER PRIMARY KEY,medication_id INTEGER NOT NULL
      REFERENCES medications(id) ON DELETE CASCADE,scheduled_at TEXT NOT NULL,status TEXT NOT NULL,
      created_at INTEGER NOT NULL,UNIQUE(medication_id,scheduled_at));
    CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY,member_id INTEGER NOT NULL
      REFERENCES family_members(id) ON DELETE CASCADE,title TEXT NOT NULL,at TEXT NOT NULL,
      note TEXT DEFAULT '',created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,
      kind TEXT,title TEXT,body TEXT,dedupe_key TEXT UNIQUE,read_at INTEGER,created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY,user_id INTEGER,action TEXT,
      detail TEXT,created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS shares(id INTEGER PRIMARY KEY,member_id INTEGER NOT NULL
      REFERENCES family_members(id) ON DELETE CASCADE,token_hash TEXT UNIQUE NOT NULL,
      expires_at INTEGER NOT NULL,revoked INTEGER DEFAULT 0,created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS organizations(id INTEGER PRIMARY KEY,name TEXT NOT NULL,
      kind TEXT DEFAULT 'lab',created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS org_members(org_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL,role TEXT NOT NULL,PRIMARY KEY(org_id,user_id));
    CREATE TABLE IF NOT EXISTS lab_intakes(id INTEGER PRIMARY KEY,org_id INTEGER NOT NULL,
      member_id INTEGER NOT NULL REFERENCES family_members(id) ON DELETE CASCADE,
      token_hash TEXT UNIQUE NOT NULL,status TEXT DEFAULT 'pending',expires_at INTEGER NOT NULL,
      document_id INTEGER,created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS pending_prescriptions(id INTEGER PRIMARY KEY,member_id INTEGER NOT NULL
      REFERENCES family_members(id) ON DELETE CASCADE,text TEXT NOT NULL,status TEXT DEFAULT 'pending',
      created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS push_subscriptions(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,
      endpoint TEXT UNIQUE NOT NULL,keys TEXT DEFAULT '{}',created_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS user_preferences(user_id INTEGER PRIMARY KEY,
      push_enabled INTEGER DEFAULT 1,kinds TEXT DEFAULT '[]');
    CREATE INDEX IF NOT EXISTS ix_meds_member ON medications(member_id,status);
    CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id,read_at);
    CREATE INDEX IF NOT EXISTS ix_audit_user ON audit_logs(user_id,created_at);
    CREATE INDEX IF NOT EXISTS ix_shares_member ON shares(member_id);
    CREATE INDEX IF NOT EXISTS ix_intakes_org ON lab_intakes(org_id,status);
    """)
    ncols = [r[1] for r in c.execute("PRAGMA table_info(notifications)")]
    if "pushed_at" not in ncols:
        c.execute("ALTER TABLE notifications ADD COLUMN pushed_at INTEGER")
    cols = [r[1] for r in c.execute("PRAGMA table_info(family_members)")]
    if "allergies" not in cols:
        c.execute("ALTER TABLE family_members ADD COLUMN allergies TEXT DEFAULT ''")

# Curated possible-interaction pairs (generic substrings). Alert = verify with
# doctor/pharmacist; this is not a complete interaction database.
INTERACTIONS = [
    (("warfarin",), ("aspirin", "ibuprofen", "diclofenac", "naproxen"),
     "Blood thinner with aspirin/NSAID can raise bleeding risk."),
    (("tramadol",), ("sertraline", "fluoxetine", "escitalopram", "paroxetine"),
     "Tramadol with an SSRI can raise serotonin-syndrome/seizure risk."),
    (("lisinopril", "enalapril", "ramipril", "telmisartan", "losartan"),
     ("spironolactone", "potassium"),
     "ACE/ARB with potassium-raising medicine can raise potassium."),
    (("metformin",), ("contrast",), "Ask the lab/doctor about metformin around contrast scans."),
    (("clopidogrel",), ("omeprazole", "esomeprazole"),
     "Some acid medicines can reduce clopidogrel effect; verify with doctor."),
    (("simvastatin", "atorvastatin"), ("clarithromycin", "erythromycin", "itraconazole"),
     "Certain antibiotics/antifungals can raise statin levels."),
]

def _warnings(c, member, med):
    out, gen = [], (med.get("generic") or med.get("name") or "").lower()
    allergies = (member["allergies"] or "").lower() if "allergies" in member.keys() else ""
    for a in [x.strip() for x in re.split(r"[,;]", allergies) if x.strip()]:
        if a in gen or a in (med.get("name") or "").lower():
            out.append({"type": "allergy", "message": f"Allergy warning: '{a}' is recorded for this member. Verify before use."})
    others = c.execute("SELECT * FROM medications WHERE member_id=? AND status='active'",
                       (member["id"],)).fetchall()
    for o in others:
        og = (o["generic"] or o["name"]).lower()
        if gen and gen == og:
            out.append({"type": "duplicate_ingredient",
                        "message": f"Duplicate active ingredient: {o['name']} is already active. Do not take both without doctor/pharmacist confirmation."})
        for left, right, msg in INTERACTIONS:
            if (any(x in gen for x in left) and any(x in og for x in right)) or \
               (any(x in og for x in left) and any(x in gen for x in right)):
                out.append({"type": "possible_interaction",
                            "message": f"Possible interaction with {o['name']}: {msg} Verify with doctor/pharmacist.",
                            "source": "Curated safety pair list in this app; not a complete interaction database."})
    return out

def _tz(name):
    if ZoneInfo:
        try: return ZoneInfo(name or "Asia/Kolkata")
        except Exception: pass
    return timezone(timedelta(hours=5, minutes=30))

def _upcoming(c, member_id, days=7):
    out, today = [], date.today()
    for m in c.execute("SELECT * FROM medications WHERE member_id=? AND status='active'", (member_id,)):
        try: times = json.loads(m["times"] or "[]")
        except Exception: times = []
        start = date.fromisoformat(m["start_date"]) if m["start_date"] else today
        end = date.fromisoformat(m["end_date"]) if m["end_date"] else today + timedelta(days=days)
        for i in range(days + 1):
            d = today + timedelta(days=i)
            if d < start or d > end: continue
            for t in times:
                if not re.fullmatch(r"\d{2}:\d{2}", str(t)): continue
                hh, mm = map(int, t.split(":"))
                dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=_tz(m["timezone"]))
                key = dt.isoformat()
                log = c.execute("SELECT status FROM dose_logs WHERE medication_id=? AND scheduled_at=?",
                                (m["id"], key)).fetchone()
                out.append({"medication_id": m["id"], "medicine": m["name"], "dosage": m["dosage"],
                            "food": m["food"], "scheduled_at": key, "timezone": m["timezone"],
                            "status": log["status"] if log else "upcoming"})
    return sorted(out, key=lambda x: x["scheduled_at"])

def _refresh_notifications(c, uid):
    rows = c.execute("""SELECT m.*,f.name member_name FROM medications m
        JOIN family_members f ON f.id=m.member_id WHERE f.owner_id=? AND m.status='active'""", (uid,)).fetchall()
    for m in rows:
        if m["quantity"] is not None and m["refill_threshold"] is not None and m["quantity"] <= m["refill_threshold"]:
            _notify(c, uid, "refill", "Refill reminder",
                    f"{m['name']} for {m['member_name']} is at/below the refill threshold.",
                    f"refill-{m['id']}-{m['quantity']}")
        if m["end_date"]:
            try:
                left = (date.fromisoformat(m["end_date"]) - date.today()).days
            except Exception: left = 99
            if 0 <= left <= 3:
                _notify(c, uid, "treatment_end", "Treatment ending soon",
                        f"{m['name']} for {m['member_name']} ends on {m['end_date']}. Confirm next steps with the doctor.",
                        f"end-{m['id']}-{m['end_date']}")
    for a in c.execute("""SELECT a.*,f.name member_name FROM appointments a
        JOIN family_members f ON f.id=a.member_id WHERE f.owner_id=?""", (uid,)):
        _notify(c, uid, "appointment", "Follow-up appointment",
                f"{a['title']} for {a['member_name']} at {a['at']}.", f"appt-{a['id']}")

PARAM_ALIASES = {
    "hba1c": ["hba1c", "hb a1c", "glycated", "sugar"], "fasting_glucose": ["sugar", "glucose", "fbs"],
    "tsh": ["tsh", "thyroid"], "hemoglobin": ["hemoglobin", "haemoglobin", "hb"],
    "total_cholesterol": ["cholesterol"], "creatinine": ["creatinine", "kidney"],
    "systolic_bp": ["bp", "blood pressure"], "vitamin_d": ["vitamin d"],
    "vitamin_b12": ["b12"], "platelets": ["platelet"], "wbc": ["wbc"],
}
def _assistant(c, member, body):
    q = _s(body.get("question"), 500); lang = _s(body.get("lang"), 10) or "en"
    if lang not in ("en", "hi", "hinglish"): lang = "en"
    low = q.lower()
    def say(en, hi, hing):
        return {"en": en, "hi": hi, "hinglish": hing}[lang]
    if re.search(r"\b(dose|dosage|kitni goli|how much.*take|band kar|stop.*medicine|diagnos|bimari hai|disease do i)\b", low):
        text = say("I cannot diagnose or change a dose. Please ask your doctor/pharmacist; I can explain confirmed values and schedules.",
                   "मैं निदान या खुराक में बदलाव नहीं कर सकता। कृपया डॉक्टर/फार्मासिस्ट से पूछें; मैं पुष्ट मान और समय-सारणी समझा सकता हूँ।",
                   "Main diagnosis ya dose change nahi kar sakta. Doctor/pharmacist se poochho; main confirmed values aur schedule samjha sakta hoon.")
        return 200, {"ok": True, "answer": text, "citations": [], "lang": lang}
    if any(w in low for w in ("medicine", "dawai", "schedule", "kab leni", "reminder")):
        meds = c.execute("SELECT * FROM medications WHERE member_id=? AND status='active' ORDER BY id",
                         (member["id"],)).fetchall()
        if not meds:
            text = say("No active confirmed medicine schedule is saved for this member.",
                       "इस सदस्य के लिए कोई सक्रिय पुष्ट दवा समय-सारणी सहेजी नहीं है।",
                       "Is member ke liye koi active confirmed medicine schedule saved nahi hai.")
        else:
            lines = [f"{m['name']} {m['dosage']} — {m['frequency']} {', '.join(json.loads(m['times'] or '[]'))} {m['food']}".strip()
                     for m in meds]
            text = say("Confirmed schedule: ", "पुष्ट समय-सारणी: ", "Confirmed schedule: ") + "; ".join(lines) + \
                   say(". Keep it exactly as prescribed.", "। इसे ठीक डॉक्टर के अनुसार रखें।", ". Ise exactly prescription ke hisaab se rakho.")
        return 200, {"ok": True, "answer": text, "citations": ["Saved confirmed medication schedule"], "lang": lang}
    # Find a parameter mentioned, else summarise latest report.
    candidates = [pid for pid, aliases in PARAM_ALIASES.items()
                  if any(a in low for a in aliases)]
    wanted = candidates[0] if candidates else None
    rows = c.execute("""SELECT o.*,d.doc_date,d.title FROM observations o JOIN documents d ON d.id=o.document_id
        WHERE d.member_id=? ORDER BY d.doc_date,d.id""", (member["id"],)).fetchall()
    if not rows:
        text = say("No confirmed report values are saved yet, so I will not guess. Save a confirmed report first.",
                   "अभी कोई पुष्ट रिपोर्ट मान सहेजा नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा। पहले पुष्ट रिपोर्ट सहेजें।",
                   "Abhi koi confirmed report value saved nahi hai, isliye guess nahi karunga. Pehle confirmed report save karo.")
        return 200, {"ok": True, "answer": text, "citations": [], "lang": lang, "needs_clarification": True}
    if wanted:
        pts = []
        for cand in candidates:
            pts = [r for r in rows if cand in r["param_id"].lower() or r["param_id"].lower() in cand]
            if pts: wanted = cand; break
        if not pts:
            text = say(f"No confirmed {wanted} value is saved for {member['name']}; I will not fabricate one.",
                       f"{member['name']} के लिए {wanted} का पुष्ट मान सहेजा नहीं है; मैं मान नहीं बनाऊँगा।",
                       f"{member['name']} ke liye {wanted} ki confirmed value saved nahi hai; main value nahi banaunga.")
            return 200, {"ok": True, "answer": text, "citations": [], "lang": lang, "needs_clarification": True}
        last, prev = pts[-1], pts[-2] if len(pts) > 1 else None
        rng = f" (printed range {last['ref_low']}–{last['ref_high']})" if last["ref_low"] is not None else ""
        if prev:
            diff = round(last["value"] - prev["value"], 3)
            text = say(f"{member['name']}: {last['param_id']} was {prev['value']} {prev['unit']} on {prev['doc_date']} and is {last['value']} {last['unit']} on {last['doc_date']} (change {diff:+}){rng}. Discuss clinical significance with the doctor.",
                       f"{member['name']}: {last['param_id']} {prev['doc_date']} को {prev['value']} {prev['unit']} था और {last['doc_date']} को {last['value']} {last['unit']} है (बदलाव {diff:+}){rng}। इसका चिकित्सीय महत्व डॉक्टर से पूछें।",
                       f"{member['name']}: {last['param_id']} {prev['doc_date']} ko {prev['value']} {prev['unit']} tha, latest {last['doc_date']} ko {last['value']} {last['unit']} hai (change {diff:+}){rng}. Clinical matlab doctor se discuss karo.")
            cites = [f"Report {prev['doc_date']}", f"Report {last['doc_date']}"]
        else:
            text = say(f"{member['name']}: latest confirmed {last['param_id']} is {last['value']} {last['unit']} on {last['doc_date']}{rng}. I can explain the general meaning, but I cannot diagnose.",
                       f"{member['name']}: नवीनतम पुष्ट {last['param_id']} {last['doc_date']} को {last['value']} {last['unit']} है{rng}। मैं सामान्य अर्थ समझा सकता हूँ, निदान नहीं कर सकता।",
                       f"{member['name']}: latest confirmed {last['param_id']} {last['value']} {last['unit']} hai ({last['doc_date']}){rng}. General matlab samjha sakta hoon, diagnosis nahi.")
            cites = [f"Report {last['doc_date']}"]
        return 200, {"ok": True, "answer": text, "citations": cites, "lang": lang}
    latest_date = rows[-1]["doc_date"]
    latest = [r for r in rows if r["doc_date"] == latest_date]
    summary = ", ".join(f"{r['param_id']} {r['value']} {r['unit']}".strip() for r in latest[:12])
    text = say(f"Latest confirmed report for {member['name']} ({latest_date}): {summary}. Ask about a specific value, trend, or medicine schedule.",
               f"{member['name']} की नवीनतम पुष्ट रिपोर्ट ({latest_date}): {summary}। किसी विशेष मान, बदलाव या दवा समय-सारणी के बारे में पूछें।",
               f"{member['name']} ki latest confirmed report ({latest_date}): {summary}. Kisi specific value, trend ya medicine schedule ke baare me poochho.")
    return 200, {"ok": True, "answer": text, "citations": [f"Report {latest_date}"], "lang": lang}

def _summary(c, member):
    docs = []
    for d in c.execute("SELECT * FROM documents WHERE member_id=? ORDER BY doc_date DESC", (member["id"],)):
        obs = [dict(o) for o in c.execute(
            "SELECT param_id,value,unit,ref_low,ref_high FROM observations WHERE document_id=?", (d["id"],))]
        docs.append({**dict(d), "observations": obs})
    meds = [dict(m) for m in c.execute("SELECT * FROM medications WHERE member_id=? ORDER BY id", (member["id"],))]
    return {"member": {k: member[k] for k in member.keys() if k != "owner_id"},
            "documents": docs, "medications": meds,
            "appointments": [dict(a) for a in c.execute(
                "SELECT * FROM appointments WHERE member_id=? ORDER BY at", (member["id"],))],
            "disclaimer": "Educational summary of user-confirmed values only; not a diagnosis or prescription."}

def _pdf_text(summary):
    """Minimal valid PDF (uncompressed text) for doctor summary."""
    m = summary["member"]; lines = ["Family Health Memory - Doctor Summary",
        f"Member: {m['name']}  Relation: {m.get('relation','')}  Birth year: {m.get('birth_year') or ''}",
        f"Allergies (user-recorded): {m.get('allergies') or 'none recorded'}", ""]
    for d in summary["documents"][:10]:
        lines.append(f"Report {d['doc_date']} - {d['title']}")
        for o in d["observations"]:
            rng = f" range {o['ref_low']}-{o['ref_high']}" if o["ref_low"] is not None else ""
            lines.append(f"  {o['param_id']}: {o['value']} {o['unit']}{rng}")
    lines += ["", "Active/confirmed medicines:"]
    for med in summary["medications"]:
        lines.append(f"  {med['name']} {med['dosage']} {med['frequency']} [{med['status']}]")
    lines += ["", summary["disclaimer"]]
    def esc(s): return s.encode("latin-1", "replace").decode().replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = "BT /F1 11 Tf 50 800 Td 14 TL " + " ".join(f"({esc(x[:110])}) Tj T*" for x in lines[:52]) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
    return out

def dispatch_due(c, uid=None, now=None):
    """Create due-dose notifications (timezone-aware) and Web-Push every
    unpushed notification. Delivery never marks a dose taken."""
    now = now or datetime.now(timezone.utc)
    users = [uid] if uid else [r["id"] for r in c.execute("SELECT id FROM users")]
    totals = {"users": len(users), "dose_notifications": 0, "push": {"sent": 0, "expired_removed": 0, "failed": 0, "skipped": 0}}
    for u in users:
        _refresh_notifications(c, u)
        for mem in c.execute("SELECT id FROM family_members WHERE owner_id=?", (u,)):
            for dose in _upcoming(c, mem["id"], days=1):
                when = datetime.fromisoformat(dose["scheduled_at"])
                if dose["status"] == "upcoming" and now - timedelta(hours=2) <= when <= now + timedelta(minutes=15):
                    before = c.execute("SELECT COUNT(*) n FROM notifications WHERE dedupe_key=?",
                                       (f"dose-{dose['medication_id']}-{dose['scheduled_at']}",)).fetchone()["n"]
                    _notify(c, u, "dose", "Medicine reminder",
                            f"{dose['medicine']} {dose['dosage']} for a family member is due. Mark taken/missed in the app.",
                            f"dose-{dose['medication_id']}-{dose['scheduled_at']}")
                    totals["dose_notifications"] += 0 if before else 1
        for n in c.execute("SELECT * FROM notifications WHERE user_id=? AND pushed_at IS NULL ORDER BY id", (u,)).fetchall():
            res = webpush.send_to_user(c, u, n["title"], n["body"], n["kind"] or "reminder")
            for k in totals["push"]: totals["push"][k] += res[k]
            if res["sent"] or res["skipped"]:
                c.execute("UPDATE notifications SET pushed_at=? WHERE id=?", (_now(), n["id"]))
    return totals

def handle_public(c, method, path, body):
    """Routes where a token/secret is the credential (no account session)."""
    init_platform(c)
    if path == "/api/family/share/redeem" and method == "POST":
        tok = _s(body.get("token"), 200)
        row = c.execute("SELECT * FROM shares WHERE token_hash=? AND revoked=0 AND expires_at>?",
                        (hashlib.sha256(tok.encode()).hexdigest(), _now())).fetchone()
        if not row: return _err("invalid_share", "Share link is invalid or expired.", 404)
        mem = c.execute("SELECT * FROM family_members WHERE id=?", (row["member_id"],)).fetchone()
        _audit(c, None, "share.redeem", str(row["member_id"]))
        return 200, {"ok": True, "summary": _summary(c, mem)}
    if path == "/api/family/push/cron" and method == "POST":
        secret = os.environ.get("CRON_SECRET", "")
        if not secret or not hmac.compare_digest(_s(body.get("cron_secret"), 200), secret):
            return _err("unauthorized", "Cron secret required.", 401)
        return 200, {"ok": True, "dispatch": dispatch_due(c)}
    return None

def handle_platform(c, uid, method, path, body, member_fn):
    init_platform(c)
    # Notifications / push / organisations (user-scoped)
    if path == "/api/family/notifications" and method == "GET":
        _refresh_notifications(c, uid)
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100", (uid,))]
        return 200, {"ok": True, "notifications": rows,
                     "push_configured": bool(os.environ.get("VAPID_PUBLIC_KEY")),
                     "push_note": "In-app + browser notifications work while the app is open. "
                                  "Web Push beyond the session needs VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY."}
    if path == "/api/family/notifications/read" and method == "POST":
        c.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND id=?",
                  (_now(), uid, int(body.get("id") or 0))); return 200, {"ok": True}
    if path == "/api/family/push/public-key" and method == "GET":
        return 200, {"ok": True, "public_key": os.environ.get("VAPID_PUBLIC_KEY", ""),
                     "push_configured": webpush.configured()}
    if path == "/api/family/push/subscribe" and method == "POST":
        ep = _s(body.get("endpoint"), 1000); keys = body.get("keys") or {}
        if not ep.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
            return _err("invalid_subscription", "A valid Web Push subscription (https endpoint + keys) is required.", 400)
        c.execute("INSERT OR REPLACE INTO push_subscriptions(user_id,endpoint,keys,created_at) VALUES(?,?,?,?)",
                  (uid, ep, json.dumps({"p256dh": _s(keys["p256dh"], 300), "auth": _s(keys["auth"], 100)}), _now()))
        return 200, {"ok": True, "push_configured": webpush.configured()}
    if path == "/api/family/push/unsubscribe" and method == "POST":
        c.execute("DELETE FROM push_subscriptions WHERE user_id=? AND endpoint=?",
                  (uid, _s(body.get("endpoint"), 1000))); return 200, {"ok": True}
    if path == "/api/family/notification-preferences" and method == "GET":
        r = c.execute("SELECT push_enabled,kinds FROM user_preferences WHERE user_id=?", (uid,)).fetchone()
        return 200, {"ok": True, "push_enabled": bool(r["push_enabled"]) if r else True,
                     "kinds": json.loads(r["kinds"] or "[]") if r else []}
    if path == "/api/family/notification-preferences" and method == "POST":
        kinds = [k for k in (body.get("kinds") or []) if k in
                 ("dose", "refill", "treatment_end", "treatment_complete", "appointment")]
        c.execute("INSERT OR REPLACE INTO user_preferences(user_id,push_enabled,kinds) VALUES(?,?,?)",
                  (uid, 1 if body.get("push_enabled", True) else 0, json.dumps(kinds)))
        return 200, {"ok": True, "push_enabled": bool(body.get("push_enabled", True)), "kinds": kinds}
    if path == "/api/family/push/dispatch" and method == "POST":
        return 200, {"ok": True, "dispatch": dispatch_due(c, uid)}
    if path == "/api/family/organizations" and method == "POST":
        name = _s(body.get("name"), 120)
        if not name: return _err("name_required", "Organisation name required.", 400)
        oid = c.execute("INSERT INTO organizations(name,kind,created_at) VALUES(?,?,?)",
                        (name, _s(body.get("kind"), 30) or "lab", _now())).lastrowid
        c.execute("INSERT INTO org_members VALUES(?,?,'owner')", (oid, uid))
        _audit(c, uid, "org.create", str(oid))
        return 201, {"ok": True, "organization": {"id": oid, "name": name, "role": "owner"}}
    if path == "/api/family/organizations" and method == "GET":
        rows = [dict(r) for r in c.execute("""SELECT o.*,m.role FROM organizations o
            JOIN org_members m ON m.org_id=o.id WHERE m.user_id=? ORDER BY o.id""", (uid,))]
        return 200, {"ok": True, "organizations": rows}
    m = re.fullmatch(r"/api/family/organizations/(\d+)/(invite|dashboard)", path)
    if m:
        oid, what = int(m.group(1)), m.group(2)
        role = c.execute("SELECT role FROM org_members WHERE org_id=? AND user_id=?", (oid, uid)).fetchone()
        if not role: return _err("not_found", "Organisation not found.", 404)
        if what == "invite" and method == "POST":
            if role["role"] not in ("owner", "admin"):
                return _err("forbidden", "Only owner/admin can invite.", 403)
            u = c.execute("SELECT id FROM users WHERE email=?", (_s(body.get("email")).lower(),)).fetchone()
            if not u: return _err("user_not_found", "That email has no account yet.", 404)
            r = _s(body.get("role"), 20)
            if r not in ("admin", "staff", "viewer"): r = "staff"
            c.execute("INSERT OR REPLACE INTO org_members VALUES(?,?,?)", (oid, u["id"], r))
            _audit(c, uid, "org.invite", f"{oid}:{r}"); return 200, {"ok": True, "role": r}
        if what == "dashboard" and method == "GET":
            intakes = [dict(r) for r in c.execute(
                "SELECT id,member_id,status,document_id,created_at FROM lab_intakes WHERE org_id=? ORDER BY id DESC", (oid,))]
            members = [dict(r) for r in c.execute(
                "SELECT user_id,role FROM org_members WHERE org_id=?", (oid,))]
            return 200, {"ok": True, "role": role["role"], "intakes": intakes, "members": members}
    if path == "/api/family/export" and method == "GET":
        members = []
        for mem in c.execute("SELECT * FROM family_members WHERE owner_id=? ORDER BY id", (uid,)):
            members.append(_summary(c, mem))
        _audit(c, uid, "data.export")
        return 200, {"ok": True, "export": {"members": members,
                    "audit_logs": [dict(r) for r in c.execute(
                        "SELECT action,detail,created_at FROM audit_logs WHERE user_id=? ORDER BY id DESC LIMIT 200", (uid,))]}}
    if path == "/api/family/account/delete" and method == "POST":
        if body.get("confirm") != "DELETE":
            return _err("confirm_required", "Type DELETE to confirm account deletion.", 400)
        _audit(c, None, "account.deleted")
        c.execute("DELETE FROM notifications WHERE user_id=?", (uid,))
        c.execute("DELETE FROM push_subscriptions WHERE user_id=?", (uid,))
        c.execute("DELETE FROM user_preferences WHERE user_id=?", (uid,))
        c.execute("DELETE FROM audit_logs WHERE user_id=?", (uid,))
        c.execute("DELETE FROM org_members WHERE user_id=?", (uid,))
        c.execute("DELETE FROM users WHERE id=?", (uid,))  # cascades members/docs/meds
        return 200, {"ok": True, "deleted": True}
    if path == "/api/family/fhir" and method == "GET":
        # FHIR-shaped export only; NOT an ABHA/FHIR server integration.
        entries = []
        for mem in c.execute("SELECT * FROM family_members WHERE owner_id=?", (uid,)):
            entries.append({"resource": {"resourceType": "Patient", "id": str(mem["id"]),
                            "name": [{"text": mem["name"]}]}})
            for r in c.execute("""SELECT o.*,d.doc_date FROM observations o JOIN documents d
                    ON d.id=o.document_id WHERE d.member_id=?""", (mem["id"],)):
                entries.append({"resource": {"resourceType": "Observation", "status": "final",
                    "code": {"text": r["param_id"]}, "subject": {"reference": f"Patient/{mem['id']}"},
                    "effectiveDateTime": r["doc_date"],
                    "valueQuantity": {"value": r["value"], "unit": r["unit"]}}})
        return 200, {"ok": True, "bundle": {"resourceType": "Bundle", "type": "collection", "entry": entries},
                     "note": "FHIR-shaped export only. ABHA integration requires official access/approval/testing and is not claimed."}
    # Doctor share redeem (token is the credential; still under /api/family/)
    if path == "/api/family/share/redeem" and method == "POST":
        tok = _s(body.get("token"), 200)
        row = c.execute("SELECT * FROM shares WHERE token_hash=? AND revoked=0 AND expires_at>?",
                        (hashlib.sha256(tok.encode()).hexdigest(), _now())).fetchone()
        if not row: return _err("invalid_share", "Share link is invalid or expired.", 404)
        mem = c.execute("SELECT * FROM family_members WHERE id=?", (row["member_id"],)).fetchone()
        _audit(c, uid, "share.redeem", str(row["member_id"]))
        return 200, {"ok": True, "summary": _summary(c, mem)}
    # Lab intake redeem: org staff + token + patient consent + confirmed values
    if path == "/api/family/lab-intake/redeem" and method == "POST":
        tok = _s(body.get("token"), 200)
        row = c.execute("SELECT * FROM lab_intakes WHERE token_hash=? AND status='pending' AND expires_at>?",
                        (hashlib.sha256(tok.encode()).hexdigest(), _now())).fetchone()
        if not row: return _err("invalid_intake", "Lab intake link is invalid, used, or expired.", 404)
        role = c.execute("SELECT role FROM org_members WHERE org_id=? AND user_id=?",
                         (row["org_id"], uid)).fetchone()
        if not role or role["role"] == "viewer":
            return _err("forbidden", "Organisation staff access required.", 403)
        if body.get("consent") is not True or body.get("confirmed") is not True:
            return _err("consent_required", "Patient consent and confirmed values are required.", 403)
        values = body.get("values") or {}
        clean = {}
        for k, v in values.items():
            try: clean[_s(k, 80)] = float(v.get("value") if isinstance(v, dict) else v)
            except (TypeError, ValueError): pass
        if not clean: return _err("no_values", "No confirmed values.", 400)
        did = c.execute("INSERT INTO documents(member_id,title,doc_date,kind,created_at) VALUES(?,?,?,?,?)",
                        (row["member_id"], _s(body.get("title"), 120) or "Lab report",
                         _s(body.get("doc_date"), 10) or date.today().isoformat(), "lab_report", _now())).lastrowid
        for k, v in clean.items():
            c.execute("INSERT INTO observations(document_id,param_id,value) VALUES(?,?,?)", (did, k, v))
        c.execute("UPDATE lab_intakes SET status='completed',document_id=? WHERE id=?", (did, row["id"]))
        _audit(c, uid, "lab_intake.complete", str(row["id"]))
        return 201, {"ok": True, "document_id": did, "saved_values": len(clean)}

    m = re.fullmatch(r"/api/family/members/(\d+)/([a-z-]+)(?:/(\d+))?", path)
    if not m: return None
    mid, what, sub = int(m.group(1)), m.group(2), m.group(3)
    member = member_fn(c, uid, mid)
    if not member: return _err("not_found", "Family member not found.", 404)

    if what == "allergies" and method == "POST":
        c.execute("UPDATE family_members SET allergies=? WHERE id=?", (_s(body.get("allergies"), 300), mid))
        return 200, {"ok": True}
    if what == "medications" and method == "GET":
        meds = [dict(r) for r in c.execute(
            "SELECT * FROM medications WHERE member_id=? ORDER BY status,id DESC", (mid,))]
        return 200, {"ok": True, "medications": meds, "upcoming": _upcoming(c, mid)}
    if what == "medications" and method == "POST" and not sub:
        name = _s(body.get("name"), 120)
        if not name: return _err("name_required", "Medicine name required.", 400)
        source = _s(body.get("source"), 30) or "manual"
        if source in ("ocr", "prescription", "photo") and body.get("confirmed") is not True:
            return _err("confirmation_required",
                        "Confirm the medicine name, dose and timing before creating a schedule from a prescription/photo.", 403)
        times = [t for t in (body.get("times") or []) if re.fullmatch(r"\d{2}:\d{2}", str(t))]
        med = {"name": name, "generic": _s(body.get("generic"), 120)}
        warnings = _warnings(c, member, med)
        mid_med = c.execute("""INSERT INTO medications(member_id,name,generic,dosage,frequency,times,timezone,
            start_date,end_date,food,status,quantity,refill_threshold,source,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (mid, name, med["generic"], _s(body.get("dosage"), 60), _s(body.get("frequency"), 60),
             json.dumps(times), _s(body.get("timezone"), 60) or "Asia/Kolkata",
             _s(body.get("start_date"), 10) or date.today().isoformat(),
             _s(body.get("end_date"), 10) or None, _s(body.get("food"), 40), "active",
             body.get("quantity"), body.get("refill_threshold"), source, _now())).lastrowid
        _audit(c, uid, "medication.create", name)
        _refresh_notifications(c, uid)
        return 201, {"ok": True, "medication_id": mid_med, "warnings": warnings,
                     "note": "Warnings are verify-first alerts; dose was stored exactly as confirmed, never changed."}
    if what == "medications" and method == "POST" and sub:
        status = _s(body.get("status"), 20)
        if status not in ("active", "completed", "discontinued"):
            return _err("invalid_status", "Status must be active, completed or discontinued.", 400)
        cur = c.execute("UPDATE medications SET status=? WHERE id=? AND member_id=?",
                        (status, int(sub), mid))
        if not cur.rowcount: return _err("not_found", "Medicine not found.", 404)
        if status == "completed":
            _notify(c, uid, "treatment_complete", "Treatment completed",
                    f"A medicine course for {member['name']} was marked completed.",
                    f"complete-{sub}-{_now()}")
        return 200, {"ok": True}
    if what == "dose" and method == "POST":
        status = _s(body.get("status"), 20)
        if status not in ("taken", "missed", "skipped"):
            return _err("invalid_status", "Dose status must be taken, missed or skipped.", 400)
        med = c.execute("SELECT * FROM medications WHERE id=? AND member_id=?",
                        (int(body.get("medication_id") or 0), mid)).fetchone()
        if not med: return _err("not_found", "Medicine not found.", 404)
        when = _s(body.get("scheduled_at"), 60)
        if not when: return _err("time_required", "Scheduled time required.", 400)
        c.execute("INSERT OR REPLACE INTO dose_logs(medication_id,scheduled_at,status,created_at) VALUES(?,?,?,?)",
                  (med["id"], when, status, _now()))
        if status == "taken" and med["quantity"] is not None:
            c.execute("UPDATE medications SET quantity=MAX(quantity-1,0) WHERE id=?", (med["id"],))
        _refresh_notifications(c, uid)
        return 200, {"ok": True}
    if what == "appointments" and method == "GET":
        return 200, {"ok": True, "appointments": [dict(r) for r in c.execute(
            "SELECT * FROM appointments WHERE member_id=? ORDER BY at", (mid,))]}
    if what == "appointments" and method == "POST":
        if not _s(body.get("title")) or not _s(body.get("at")):
            return _err("required", "Appointment title and time required.", 400)
        aid = c.execute("INSERT INTO appointments(member_id,title,at,note,created_at) VALUES(?,?,?,?,?)",
                        (mid, _s(body.get("title"), 120), _s(body.get("at"), 60),
                         _s(body.get("note"), 300), _now())).lastrowid
        _refresh_notifications(c, uid)
        return 201, {"ok": True, "appointment_id": aid}
    if what == "assistant" and method == "POST":
        return _assistant(c, member, body)
    if what == "summary" and method == "GET":
        return 200, {"ok": True, "summary": _summary(c, member)}
    if what == "doctor-pdf" and method == "GET":
        return 200, {"ok": True, "filename": f"doctor-summary-{mid}.pdf",
                     "pdf_text": _pdf_text(_summary(c, member))}
    if what == "share" and method == "POST":
        if body.get("consent") is not True:
            return _err("consent_required", "Consent is required to share this member's summary.", 403)
        tok = secrets.token_urlsafe(32)
        hours = min(max(int(body.get("hours") or 72), 1), 720)
        c.execute("INSERT INTO shares(member_id,token_hash,expires_at,created_at) VALUES(?,?,?,?)",
                  (mid, hashlib.sha256(tok.encode()).hexdigest(), _now() + hours * 3600, _now()))
        _audit(c, uid, "share.create", str(mid))
        return 201, {"ok": True, "token": tok, "expires_in_hours": hours,
                     "note": "Share this token/link only with the intended doctor. It expires and can be revoked."}
    if what == "share-revoke" and method == "POST":
        c.execute("UPDATE shares SET revoked=1 WHERE member_id=?", (mid,))
        return 200, {"ok": True}
    if what == "lab-intake" and method == "POST":
        if body.get("consent") is not True:
            return _err("consent_required", "Patient consent is required for lab intake.", 403)
        oid = int(body.get("org_id") or 0)
        role = c.execute("SELECT role FROM org_members WHERE org_id=? AND user_id=?", (oid, uid)).fetchone()
        if not role: return _err("not_found", "Organisation not found.", 404)
        tok = secrets.token_urlsafe(32)
        iid = c.execute("INSERT INTO lab_intakes(org_id,member_id,token_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
                        (oid, mid, hashlib.sha256(tok.encode()).hexdigest(), _now() + 7 * 86400, _now())).lastrowid
        _audit(c, uid, "lab_intake.create", str(iid))
        return 201, {"ok": True, "intake_id": iid, "token": tok,
                     "qr_payload": f"family-health-memory://lab-intake/{tok}",
                     "note": "Encode qr_payload as a QR code at the lab counter, or share the token. Expires in 7 days, single use."}
    if what == "pending-prescription" and method == "POST":
        text = _s(body.get("text"), 4000)
        if not text: return _err("text_required", "Prescription text required.", 400)
        pid = c.execute("INSERT INTO pending_prescriptions(member_id,text,created_at) VALUES(?,?,?)",
                        (mid, text, _now())).lastrowid
        return 201, {"ok": True, "pending_id": pid,
                     "note": "Pending confirmation. No medicine schedule is created until each medicine is confirmed."}
    if what == "pending-prescriptions" and method == "GET":
        return 200, {"ok": True, "pending": [dict(r) for r in c.execute(
            "SELECT * FROM pending_prescriptions WHERE member_id=? AND status='pending' ORDER BY id DESC", (mid,))]}
    if what == "activity" and method == "GET":
        events = []
        for d in c.execute("SELECT doc_date,title FROM documents WHERE member_id=? ORDER BY doc_date DESC LIMIT 20", (mid,)):
            events.append({"at": d["doc_date"], "text": f"Report saved: {d['title']}"})
        for med in c.execute("SELECT name,status FROM medications WHERE member_id=? ORDER BY id DESC LIMIT 20", (mid,)):
            events.append({"at": "", "text": f"Medicine {med['name']} ({med['status']})"})
        return 200, {"ok": True, "activity": events}
    return None
