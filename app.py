"""JanaSeva: Smart Citizen Grievance, Risk Prioritization & FloodGuard AI System. Run: python app.py"""
import csv
import io
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    Response,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from sklearn.metrics.pairwise import cosine_similarity
from werkzeug.security import check_password_hash, generate_password_hash

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.ai_module import (
    build_stepwise_tracking_stages,
    answer_chatbot_doubt,
    build_bilingual_acknowledgement,
    compute_flood_risk_score,
    detect_inappropriate_language,
    evaluate_risk_and_priority,
    generate_ai_response,
)
from src.engine import GrievanceRouter
from src.generate_data import WARDS
from src.preprocess import mask_pii, normalize_text
from src.open_data_sync import ensure_extended_schema, geocode_place_cached, sync_wards_weather
from src.civic_intelligence import (
    analyze_root_causes_and_clusters,
    build_resource_plan,
    compute_citizen_impact,
    compute_disruption_alerts,
    detect_repeat_issues,
    detect_secondary_departments,
    ensure_nine_features_schema,
    infer_root_cause,
    record_accountability_event,
    suggest_resolution_knowledge,
)

for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if (ROOT / ".env").exists() else []:
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

app = Flask(__name__, static_folder="static", static_url_path="/static")

class VercelPathFixMiddleware:
    """Ensure Vercel rewrites to /api/index.py or /app.py preserve the original Flask route path."""
    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path in ("/api/index", "/api/index.py", "/app", "/app.py", "/index", "/index.py"):
            orig = (
                environ.get("HTTP_X_FORWARDED_URI")
                or environ.get("HTTP_X_ORIGINAL_URL")
                or environ.get("HTTP_X_REWRITE_URL")
                or environ.get("HTTP_X_INVOKE_PATH")
                or environ.get("HTTP_X_MATCHED_PATH")
                or environ.get("REQUEST_URI", "").split("?")[0]
                or environ.get("RAW_URI", "").split("?")[0]
                or "/"
            )
            if orig in ("", "/api/index", "/api/index.py", "/app", "/app.py", "/index", "/index.py"):
                orig = "/"
            environ["PATH_INFO"] = orig
        return self.wsgi_app(environ, start_response)

app.wsgi_app = VercelPathFixMiddleware(app.wsgi_app)
app.secret_key = (os.environ.get("SECRET_KEY") or "").strip() or "janaseva-ps17-infinitiq-fixed-secret-2026"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_NAME"] = "janaseva_admin_session"
app.config["SESSION_COOKIE_PATH"] = "/"
app.config["SESSION_COOKIE_SECURE"] = bool(os.environ.get("VERCEL"))
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
WRITABLE_ROOT = Path("/tmp") if os.environ.get("VERCEL") else ROOT
DB_ENV = (os.environ.get("DATABASE_URL") or "").strip()
if DB_ENV.startswith("sqlite:///"):
    _cand_db = Path(DB_ENV.replace("sqlite:///", "", 1))
elif DB_ENV.endswith(".db") or DB_ENV.endswith(".sqlite") or DB_ENV.endswith(".sqlite3"):
    _cand_db = Path(DB_ENV)
else:
    _cand_db = WRITABLE_ROOT / "janaseva.db"

try:
    _cand_db.parent.mkdir(parents=True, exist_ok=True)
    # Verify write permission when not pointing into read-only bundle
    if os.environ.get("VERCEL") and not str(_cand_db).startswith("/tmp"):
        _cand_db = Path("/tmp") / _cand_db.name
        _cand_db.parent.mkdir(parents=True, exist_ok=True)
    DB = _cand_db
except Exception:
    DB = Path("/tmp") / "janaseva.db"
    DB.parent.mkdir(parents=True, exist_ok=True)
SLA_H = {"CRITICAL": 6, "HIGH": 12, "MEDIUM": 24, "LOW": 48}
PRIORITY_ORDER_SQL = "CASE priority WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END"
STATUSES = ["Submitted", "Under Review", "Acknowledged", "Assigned", "In Progress", "Resolved", "Closed"]
DEPTS = [
    "Water Supply",
    "Electricity",
    "Roads & Infrastructure",
    "Sanitation & Waste",
    "Public Health",
    "Police and Public Safety",
    "Education",
    "Agriculture & Rural Support",
    "Municipal Administration",
    "Other / Unclassified",
]
AREAS = {w[0]: (w[1], w[2]) for w in WARDS}
LOW_CONF, DUP_THR = 0.40, 0.55
EMERGENCY = "If life is at risk call 112 (emergency), 108 (ambulance) or 100 (police) now; do not wait for this portal. JanaSeva is not an emergency-response service."

def load_or_train_router():
    model_file = WRITABLE_ROOT / "models" / "grievance_router.pkl"
    try:
        source_model = model_file if model_file.exists() else (ROOT / "models" / "grievance_router.pkl")
        if source_model.exists():
            r = GrievanceRouter.load(str(source_model))
            # Smoke-test prediction to catch cross-version scikit-learn unpickle errors
            r.predict("water pipe leak test", "Ward 1 - Kallur")
            low_t = (text or "").lower()
        if any(k in low_t for k in ("streetlight", "street light", "velagatledu", "వీధి దీప")):
            r["department"] = "Electricity"
            r["sub_category"] = "Streetlight Fault"
        return r
    except Exception:
        pass
    import pandas as pd
    from src.generate_data import generate_dataset
    data_file = ROOT / "data" / "grievances_dataset.csv"
    df = pd.read_csv(data_file) if data_file.exists() else generate_dataset(n_samples=600, out_path=str(data_file))
    r = GrievanceRouter().fit(df)
    os.makedirs(model_file.parent, exist_ok=True)
    r.save(str(model_file))
    return r

router = load_or_train_router()
(WRITABLE_ROOT / "uploads").mkdir(exist_ok=True)
(WRITABLE_ROOT / "reports").mkdir(exist_ok=True)



_SQLITE_COMPAT_DONE = False
def _ensure_sqlite_compat(conn):
    global _SQLITE_COMPAT_DONE
    if _SQLITE_COMPAT_DONE:
        return
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(complaints)").fetchall()}
        needed = {
            "category": "TEXT DEFAULT 'Complaint'",
            "ai_dept": "TEXT",
            "dept": "TEXT",
            "sub": "TEXT",
            "priority": "TEXT DEFAULT 'MEDIUM'",
            "score": "INTEGER DEFAULT 50",
            "why": "TEXT",
            "sla_due": "TEXT",
            "status": "TEXT DEFAULT 'Submitted'",
            "master_id": "TEXT",
            "lang": "TEXT DEFAULT 'en'",
            "photo": "TEXT",
            "phrases": "TEXT",
            "remarks": "TEXT",
            "user_id": "TEXT",
            "ai_reply_en": "TEXT",
            "ai_reply_te": "TEXT",
            "emergency_flag": "INTEGER DEFAULT 0",
            "officer": "TEXT",
            "escalated": "INTEGER DEFAULT 0",
            "fake_flag": "INTEGER DEFAULT 0",
            "escalation_level": "INTEGER DEFAULT 2",
            "supporter_count": "INTEGER DEFAULT 0",
            "impact_score": "INTEGER DEFAULT 50",
            "impact_reason": "TEXT",
            "secondary_depts": "TEXT",
            "root_cause": "TEXT",
        }
        for col, col_def in needed.items():
            if cols and col not in cols:
                try:
                    conn.execute(f"ALTER TABLE complaints ADD COLUMN {col} {col_def}")
                except Exception:
                    pass
        conn.execute("""
            CREATE TABLE IF NOT EXISTS department_tasks(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cid TEXT,
                dept TEXT,
                role_type TEXT,
                responsibility TEXT,
                status TEXT,
                updated_at TEXT
            )
        """)
        conn.commit()
        _SQLITE_COMPAT_DONE = True
    except Exception:
        pass

def connect_db():
    conn = sqlite3.connect(DB, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    except Exception:
        pass
    _ensure_sqlite_compat(conn)
    return conn


def db():
    if "db" not in g:
        if not DB.exists() or DB.stat().st_size == 0:
            init_db()
        g.db = connect_db()
    return g.db


@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d:
        d.close()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(cid, status, note, public=1):
    db().execute("INSERT INTO history VALUES(?,?,?,?,?)", (cid, now(), status, note, public))


def init_db():
    c = connect_db()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS complaints(
            id TEXT PRIMARY KEY, created TEXT, name TEXT, mobile TEXT, district TEXT, area TEXT,
            title TEXT, description TEXT, category TEXT, ai_dept TEXT, dept TEXT, sub TEXT,
            priority TEXT, score INT, why TEXT, sla_due TEXT, status TEXT, master_id TEXT,
            lang TEXT, photo TEXT, phrases TEXT, remarks TEXT DEFAULT '',
            user_id INT, resolution TEXT, ai_reply_en TEXT DEFAULT '', ai_reply_te TEXT DEFAULT '',
            emergency_flag INT DEFAULT 0, rating INT, feedback TEXT DEFAULT '', officer TEXT DEFAULT '',
            priority_override_reason TEXT DEFAULT '', escalated INT DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS history(cid TEXT, ts TEXT, status TEXT, note TEXT, public INT);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE, mobile TEXT, pw TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INT, cid TEXT, msg TEXT, ts TEXT, seen INT DEFAULT 0);
        CREATE TABLE IF NOT EXISTS departments(name TEXT PRIMARY KEY, head TEXT, contact TEXT, active INT DEFAULT 1);
        CREATE TABLE IF NOT EXISTS announcements(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, body TEXT, area TEXT, created TEXT, active INT DEFAULT 1);
        CREATE TABLE IF NOT EXISTS duplicate_links(id INTEGER PRIMARY KEY AUTOINCREMENT, master_id TEXT, duplicate_cid TEXT, similarity REAL, status TEXT DEFAULT 'Suggested', created TEXT);
        CREATE TABLE IF NOT EXISTS evidence_files(id INTEGER PRIMARY KEY AUTOINCREMENT, cid TEXT, filename TEXT, mime_type TEXT, uploaded_at TEXT);
        CREATE TABLE IF NOT EXISTS feedback_entries(id INTEGER PRIMARY KEY AUTOINCREMENT, cid TEXT, rating INT, comment TEXT, created TEXT);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(complaints)")]
    for col, t in (
        ("user_id", "INT"),
        ("resolution", "TEXT"),
        ("ai_reply_en", "TEXT DEFAULT ''"),
        ("ai_reply_te", "TEXT DEFAULT ''"),
        ("emergency_flag", "INT DEFAULT 0"),
        ("rating", "INT"),
        ("feedback", "TEXT DEFAULT ''"),
        ("officer", "TEXT DEFAULT ''"),
        ("priority_override_reason", "TEXT DEFAULT ''"),
        ("escalated", "INT DEFAULT 0"),
        ("fake_flag", "INT DEFAULT 0"),
        ("escalation_level", "INT DEFAULT 2"),
        ("supervisor_note", "TEXT DEFAULT ''"),
        ("admin_action", "TEXT DEFAULT ''"),
        ("escalated_at", "TEXT DEFAULT ''"),
    ):
        if col not in cols:
            c.execute(f"ALTER TABLE complaints ADD COLUMN {col} {t}")
    c.executescript("""
        CREATE TABLE IF NOT EXISTS escalation_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cid TEXT NOT NULL,
            from_level INT NOT NULL,
            to_level INT NOT NULL,
            authority_role TEXT NOT NULL,
            reason TEXT NOT NULL,
            actor TEXT DEFAULT 'System SLA Monitor',
            created TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_escalation_events_cid ON escalation_events(cid);
        CREATE TABLE IF NOT EXISTS handoff_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_cid TEXT NOT NULL,
            target_cid TEXT NOT NULL,
            from_dept TEXT NOT NULL,
            to_dept TEXT NOT NULL,
            handoff_reason TEXT NOT NULL,
            trigger_type TEXT DEFAULT 'Auto Cross-Department Workflow',
            created TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_handoff_source ON handoff_events(source_cid);
        CREATE INDEX IF NOT EXISTS idx_handoff_target ON handoff_events(target_cid);
    """)
    cols2 = [r[1] for r in c.execute("PRAGMA table_info(complaints)")]
    for col, t in (
        ("parent_cid", "TEXT DEFAULT ''"),
        ("forwarded_to_cid", "TEXT DEFAULT ''"),
        ("handoff_stage", "INT DEFAULT 1"),
        ("after_photo", "TEXT DEFAULT ''"),
        ("resolution_verified", "INT DEFAULT 0"),
        ("verification_status", "TEXT DEFAULT 'Pending'"),
        ("citizen_confirmed", "INT DEFAULT 0"),
        ("citizen_confirm_note", "TEXT DEFAULT ''"),
        ("before_after_score", "REAL DEFAULT 0.0"),
        ("verification_summary", "TEXT DEFAULT ''"),
    ):
        if col not in cols2:
            c.execute(f"ALTER TABLE complaints ADD COLUMN {col} {t}")
    c.executescript("""
        CREATE TABLE IF NOT EXISTS civicpulse_predictions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            area TEXT NOT NULL,
            dept TEXT NOT NULL,
            pattern_type TEXT NOT NULL,
            risk_score INT NOT NULL,
            risk_level TEXT NOT NULL,
            complaint_count INT DEFAULT 0,
            recommendation TEXT NOT NULL,
            created TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_civicpulse_area ON civicpulse_predictions(area, dept);
    """)
    for d in DEPTS:
        c.execute("INSERT OR IGNORE INTO departments(name,head,contact,active) VALUES(?,?,?,1)", (d, "Duty Nodal Officer", "08518-220000"))
    if c.execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO announcements(title,body,area,created,active) VALUES(?,?,?,?,1)",
            (
                "Pre-Monsoon Drain & Ward Inspection Notice",
                "Municipal and sanitation teams are inspecting key wards ahead of seasonal rainfall. Report waterlogging or broken drains with location details.",
                "All Wards",
                now(),
            ),
        )
    ensure_extended_schema(c)
    ensure_nine_features_schema(c)
    c.commit()
    c.close()


init_db()


def seed_demo():
    import random
    import pandas as pd

    c = connect_db()
    if c.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]:
        c.close()
        return
    rng = random.Random(5)
    csv_candidates = [
        ROOT / "data" / "grievances_dataset.csv",
        Path(__file__).resolve().parent / "data" / "grievances_dataset.csv",
        Path.cwd() / "data" / "grievances_dataset.csv",
    ]
    csv_path = next((p for p in csv_candidates if p.exists()), None)
    if csv_path:
        df = pd.read_csv(str(csv_path)).head(40)
    else:
        from src.generate_data import generate_dataset
        df = generate_dataset(n_samples=60, out_path=None).head(40)
    for i, r in enumerate(df.itertuples(), 1):
        risk = evaluate_risk_and_priority(r.sub_category, mask_pii(r.complaint_text), r.department, int(r.urgency_score))
        pri = risk["priority"]
        t0 = datetime.now() - timedelta(hours=rng.randint(1, 150))
        cid = f"JANASEVA-2026-{i:04d}"
        st = rng.choice(["Resolved", "Resolved", "In Progress", "Assigned", "Acknowledged", "Submitted"])
        rating = rng.choice([4, 5, 4, 3, 5]) if st == "Resolved" else None
        fb = "Timely action by civic team (simulated demo feedback)." if rating else ""
        due = (t0 + timedelta(hours=SLA_H[pri])).strftime("%Y-%m-%d %H:%M:%S")
        rep = generate_ai_response(r.sub_category, mask_pii(r.complaint_text), r.department, pri, st, cid)
        c.execute(
            """INSERT INTO complaints(
                id,created,name,mobile,district,area,title,description,category,ai_dept,dept,sub,
                priority,score,why,sla_due,status,master_id,lang,photo,phrases,remarks,
                ai_reply_en,ai_reply_te,emergency_flag,rating,feedback,officer,escalated
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?,?,?,?,?,?,?)""",
            (
                cid, t0.strftime("%Y-%m-%d %H:%M:%S"), "", "", "Kurnool", r.ward,
                f"Demo {r.sub_category}", mask_pii(r.complaint_text), "Complaint", r.department, r.department, r.sub_category,
                pri, risk["score"], risk["explanation"],
                due, st, cid, "en", None, "",
                rep["en"], rep["te"], 1 if pri == "CRITICAL" else 0, rating, fb, "Ward Nodal Officer",
                1 if pri == "CRITICAL" else 0,
            ),
        )
        c.execute("INSERT INTO history VALUES(?,?,?,?,1)", (cid, t0.strftime("%Y-%m-%d %H:%M:%S"), "Submitted", "Simulated demo complaint."))
        if rating:
            c.execute("INSERT INTO feedback_entries(cid,rating,comment,created) VALUES(?,?,?,?)", (cid, rating, fb, now()))
    if c.execute("SELECT COUNT(*) FROM weather_telemetry").fetchone()[0] == 0:
        ts_now = now()
        for w_name, w_lat, w_lon in WARDS:
            c.execute(
                "INSERT INTO weather_telemetry(ward, lat, lon, rainfall_mm, temperature_c, humidity_pct, wind_kmh, source, fetched_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (w_name, w_lat, w_lon, 35.0, 29.0, 65.0, 11.5, "open-meteo-ready-baseline", ts_now),
            )
        c.execute(
            "INSERT INTO api_sync_log(provider, endpoint, status, records_synced, detail, synced_at) VALUES(?,?,?,?,?,?)",
            ("Open-Meteo", "https://api.open-meteo.com/v1/forecast", "seeded", len(WARDS), "Initial ward weather baseline seeded in SQLite.", ts_now),
        )
    c.commit()
    sync_escalations(c)
    c.close()


seed_demo()


def dlist():
    return [r[0] for r in db().execute("SELECT name FROM departments WHERE active=1 ORDER BY name")]



def check_repeat_mobile_flag(mobile: str) -> tuple[int, str]:
    m = (mobile or "").strip()
    if len(m) < 8:
        return 0, ""
    cutoff = (datetime.now() - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    cnt = db().execute(
        "SELECT COUNT(*) FROM complaints WHERE mobile=? AND created >= ?",
        (m, cutoff),
    ).fetchone()[0]
    if cnt >= 2:
        return 1, f"Auto-flagged: {cnt + 1} submissions from same contact within 24h (verify authenticity)."
    return 0, ""


def next_complaint_id():
    year = datetime.now().year
    prefix = f"JANASEVA-{year}-"
    rows = db().execute("SELECT id FROM complaints WHERE id LIKE ?", (prefix + "%",)).fetchall()
    max_seq = 0
    for r in rows:
        cid_val = (r["id"] if isinstance(r, sqlite3.Row) else r[0]) or ""
        tail = cid_val.replace(prefix, "")
        if tail.isdigit():
            val = int(tail)
            if val > max_seq:
                max_seq = val
    seq = max_seq + 1
    while True:
        candidate = f"{prefix}{seq:04d}"
        exists = db().execute("SELECT 1 FROM complaints WHERE id=?", (candidate,)).fetchone()
        if not exists:
            return candidate
        seq += 1


def classify(text, area):
    try:
        r = router.predict(text, area)
        if r["confidence"] < LOW_CONF:
            r["department"] = "Other / Unclassified"
        return r
    except Exception:
        return {
            "masked_text": mask_pii(text),
            "department": "Municipal Administration",
            "sub_category": "General Civic Issue",
            "confidence": 0.65,
            "urgency_score": 60,
            "priority_tier": "MEDIUM",
            "sla_hours": 120,
            "key_phrases": ["civic grievance"],
            "duplicates": [],
            "is_duplicate": False,
            "ack_english": f"Your complaint in {area} has been registered.",
            "ack_telugu": f"{area} ప్రాంతానికి సంబంధించిన మీ ఫిర్యాదు నమోదు చేయబడింది.",
        }


def find_dup(text, area):
    try:
        rows = db().execute(
            "SELECT id,master_id,description FROM complaints WHERE area=? AND status NOT IN ('Resolved','Closed')",
            (area,),
        ).fetchall()
        if not rows:
            return None
        X = router.vectorizer.transform([normalize_text(r["description"]) for r in rows])
        s = cosine_similarity(router.vectorizer.transform([normalize_text(text)]), X).ravel()
        j = int(s.argmax())
        return (rows[j]["master_id"] or rows[j]["id"], rows[j]["id"], float(s[j])) if s[j] >= DUP_THR else None
    except Exception:
        return None


ESCALATION_ROLES = {
    1: "Level 1 – Citizen Submission & Unique ID",
    2: "Level 2 – Department Officer",
    3: "Level 3 – Department Supervisor",
    4: "Level 4 – Higher-Level Administrator",
}


def overdue_sql():
    return "status NOT IN ('Resolved','Closed') AND sla_due < datetime('now','localtime')"


def sync_escalations(conn=None):
    """Automatically evaluate active complaints against SLA deadlines and promote Level 2 -> Level 3 -> Level 4."""
    c = conn or db()
    now_dt = datetime.now()
    now_s = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    rows = c.execute(
        """SELECT id, status, priority, sla_due, dept, officer, COALESCE(escalation_level, 2) AS lvl, escalated
           FROM complaints
           WHERE status NOT IN ('Resolved', 'Closed')"""
    ).fetchall()
    promoted = 0
    for r in rows:
        try:
            due_dt = datetime.strptime(r["sla_due"], "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        cur_lvl = max(2, int(r["lvl"] or 2))
        if now_dt <= due_dt:
            continue
        overdue_hrs = max(0.1, (now_dt - due_dt).total_seconds() / 3600.0)
        sla_window = float(SLA_H.get(r["priority"], 24))
        target_lvl = 4 if overdue_hrs >= sla_window else 3
        if target_lvl > cur_lvl or int(r["escalated"] or 0) == 0:
            role_label = ESCALATION_ROLES[target_lvl]
            reason = (
                f"SLA deadline ({r['sla_due']}) exceeded by {overdue_hrs:.1f}h "
                f"({'repeated delay threshold reached' if target_lvl == 4 else 'supervisor review triggered'}). "
                f"Moved from Level {cur_lvl} to {role_label}."
            )
            c.execute(
                "UPDATE complaints SET escalation_level=?, escalated=1, escalated_at=? WHERE id=?",
                (target_lvl, now_s, r["id"]),
            )
            c.execute(
                "INSERT INTO escalation_events(cid, from_level, to_level, authority_role, reason, actor, created) VALUES(?,?,?,?,?,?,?)",
                (r["id"], cur_lvl, target_lvl, role_label, reason, "Automated SLA Escalation Engine", now_s),
            )
            c.execute(
                "INSERT INTO history(cid, ts, status, note, public) VALUES(?,?,?,?,1)",
                (r["id"], now_s, r["status"], f"Auto-escalated to {role_label}: {reason}"),
            )
            uid_row = c.execute("SELECT user_id FROM complaints WHERE id=?", (r["id"],)).fetchone()
            if uid_row and uid_row["user_id"]:
                c.execute(
                    "INSERT INTO notifications(user_id, cid, msg, ts) VALUES(?,?,?,?)",
                    (uid_row["user_id"], r["id"], f"{r['id']}: Escalated to {role_label} due to SLA delay.", now_s),
                )
            promoted += 1
    if promoted:
        c.commit()
    return promoted

CROSS_DEPT_WORKFLOWS = [
    {
        "match_keywords": ("drain", "drainage", "gutter", "sewage", "silt", "desilt", "manhole", "నాలా", "డ్రైనేజీ", "మురుగు"),
        "from_depts": ("Sanitation & Waste", "Water Supply", "Municipal Administration"),
        "next_dept": "Sanitation & Waste",
        "next_sub": "Roadside Silt & Garbage Clearance",
        "stage_label": "Stage 2 Handoff: Roadside Drain Silt & Garbage Removal",
        "default_desc": "Follow-up clearance required: silt/garbage removed from drain cleaning is dumped on the roadside and needs immediate lifting and disposal.",
    },
    {
        "match_keywords": ("pipe", "pipeline", "water leak", "leakage", "burst", "underground", "నీటి పైపు", "లీకేజీ"),
        "from_depts": ("Water Supply",),
        "next_dept": "Roads & Infrastructure",
        "next_sub": "Post-Repair Road Trench & Pothole Restoration",
        "stage_label": "Stage 2 Handoff: Road Surface Restoration After Pipe Repair",
        "default_desc": "Follow-up restoration required: road surface dug up during water pipeline repair needs leveling and patchwork.",
    },
    {
        "match_keywords": ("tree", "branch", "pole", "wire", "transformer", "cable", "కొమ్మ", "తీగ"),
        "from_depts": ("Electricity",),
        "next_dept": "Sanitation & Waste",
        "next_sub": "Fallen Branch & Electrical Debris Clearance",
        "stage_label": "Stage 2 Handoff: Roadside Debris & Branch Clearance",
        "default_desc": "Follow-up clearance required: cut branches/debris left on roadside after electrical line repair need immediate removal.",
    },
    {
        "match_keywords": ("pothole", "road", "culvert", "debris", "rubble", "గుంత", "రోడ్డు"),
        "from_depts": ("Roads & Infrastructure",),
        "next_dept": "Sanitation & Waste",
        "next_sub": "Construction Rubble & Roadside Sweeping",
        "stage_label": "Stage 2 Handoff: Post-Roadwork Rubble Clearance",
        "default_desc": "Follow-up clearance required: leftover gravel and roadwork debris on the roadside need sweeping and disposal.",
    },
]


def detect_next_workflow_step(complaint_row, followup_text: str = "") -> dict | None:
    """Detect whether resolving/updating this complaint requires automatic forwarding to a downstream department."""
    combined = f"{complaint_row['title'] or ''} {complaint_row['description'] or ''} {complaint_row['sub'] or ''} {followup_text}".lower()
    cur_dept = complaint_row["dept"] or ""
    for wf in CROSS_DEPT_WORKFLOWS:
        if any(kw in combined for kw in wf["match_keywords"]):
            if cur_dept in wf["from_depts"] or followup_text:
                return wf
    # If citizen explicitly describes roadside garbage/debris after cleaning, always route to Sanitation & Waste
    if any(w in followup_text.lower() for w in ("road side", "roadside", "dropped", "dumped", "garbage", "silt", "waste", "left on road", "చెత్త")):
        return {
            "next_dept": "Sanitation & Waste",
            "next_sub": "Roadside Garbage & Silt Clearance",
            "stage_label": "Stage 2 Handoff: Roadside Garbage Clearance",
            "default_desc": "Follow-up clearance required: garbage/silt taken out during previous work was left on the roadside.",
        }
    return None


def forward_to_next_department(
    source_cid: str,
    target_dept: str | None = None,
    followup_note: str = "",
    trigger_type: str = "Automatic Cross-Department Handoff",
    conn=None,
) -> str | None:
    """Create and link a Stage-2 complaint in the downstream department without requiring the citizen to file a new complaint."""
    c = conn or db()
    src = c.execute("SELECT * FROM complaints WHERE id=?", (source_cid,)).fetchone()
    if not src:
        return None

    # Avoid duplicate auto-handoff if already forwarded unless citizen reported new roadside residue
    if src["forwarded_to_cid"] and trigger_type.startswith("Automatic"):
        existing = c.execute("SELECT id FROM complaints WHERE id=?", (src["forwarded_to_cid"],)).fetchone()
        if existing:
            return existing["id"]

    wf = detect_next_workflow_step(src, followup_note)
    next_dept = (target_dept or "").strip() if (target_dept or "").strip() in DEPTS else (wf["next_dept"] if wf else "Sanitation & Waste")
    next_sub = wf["next_sub"] if wf else "Post-Resolution Roadside / Follow-Up Clearance"
    stage_label = wf["stage_label"] if wf else f"Stage 2 Handoff -> {next_dept}"

    # Generate next unique ID
    row_cnt = c.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
    next_cid = f"JANASEVA-2026-{row_cnt + 1:04d}"
    while c.execute("SELECT 1 FROM complaints WHERE id=?", (next_cid,)).fetchone():
        row_cnt += 1
        next_cid = f"JANASEVA-2026-{row_cnt + 1:04d}"

    residue_detail = followup_note.strip() or (wf["default_desc"] if wf else "Follow-up roadside cleanup required after primary departmental work.")
    next_title = f"[Forwarded Stage 2] {next_sub} ({src['area']})"
    next_desc = (
        f"Auto-forwarded from {src['id']} ({src['dept']}): {residue_detail} "
        f"[Original issue: {mask_pii(src['description'])[:160]}]"
    )

    risk = evaluate_risk_and_priority(
        title=next_title,
        description=next_desc,
        dept=next_dept,
        base_ml_score=max(72, int(src["score"] or 70)),
        has_photo=bool(src["photo"]),
        affected_count=1,
        emergency_flag=False,
    )
    pri = risk["priority"]
    score = risk["score"]
    why = f"Auto-forwarded from {src['id']} ({src['dept']}) -> {next_dept} for Stage-2 clearance. {risk['explanation']}"
    due = (datetime.now() + timedelta(hours=SLA_H[pri])).strftime("%Y-%m-%d %H:%M:%S")

    dept_row = c.execute("SELECT head FROM departments WHERE name=?", (next_dept,)).fetchone()
    assigned_officer = (dept_row["head"] if dept_row and dept_row["head"] else "Duty Nodal Officer")
    ack = build_bilingual_acknowledgement(next_cid, next_dept, pri, due)
    ai_resp = generate_ai_response(next_title, next_desc, next_dept, pri, "Submitted", next_cid)
    ts_now = now()

    c.execute(
        """INSERT INTO complaints(
            id,created,name,mobile,district,area,title,description,category,ai_dept,dept,sub,
            priority,score,why,sla_due,status,master_id,lang,photo,phrases,remarks,
            user_id,ai_reply_en,ai_reply_te,emergency_flag,officer,escalated,fake_flag,
            escalation_level,parent_cid,handoff_stage
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?,?,?,?,?,?,?,?,?,?)""",
        (
            next_cid, ts_now, src["name"], src["mobile"], src["district"], src["area"],
            next_title, next_desc, "Complaint", next_dept, next_dept, next_sub,
            pri, score, why, due, "Submitted", src["master_id"] or src["id"], src["lang"] or "en",
            src["photo"], src["phrases"] or "", src["user_id"],
            ack["en"], ack["te"], 0, assigned_officer, 1 if pri == "CRITICAL" else 0, 0,
            2, src["id"], int(src["handoff_stage"] or 1) + 1,
        ),
    )

    c.execute("UPDATE complaints SET forwarded_to_cid=? WHERE id=?", (next_cid, src["id"]))
    c.execute(
        "INSERT INTO handoff_events(source_cid, target_cid, from_dept, to_dept, handoff_reason, trigger_type, created) VALUES(?,?,?,?,?,?,?)",
        (src["id"], next_cid, src["dept"], next_dept, f"{stage_label}: {residue_detail}", trigger_type, ts_now),
    )
    c.execute(
        "INSERT INTO history(cid, ts, status, note, public) VALUES(?,?,?,?,1)",
        (
            src["id"], ts_now, src["status"],
            f"Automatically forwarded to {next_dept} as {next_cid} ({stage_label}) — no new complaint needed from citizen.",
        ),
    )
    c.execute(
        "INSERT INTO history(cid, ts, status, note, public) VALUES(?,?,?,?,1)",
        (
            next_cid, ts_now, "Submitted",
            f"Auto-created from Stage-1 complaint {src['id']} ({src['dept']}) and routed to {next_dept} ({assigned_officer}) with SLA {due}.",
        ),
    )
    c.execute(
        "INSERT INTO escalation_events(cid, from_level, to_level, authority_role, reason, actor, created) VALUES(?,?,?,?,?,?,?)",
        (next_cid, 1, 2, ESCALATION_ROLES[2], f"Auto-forwarded Stage-2 ticket {next_cid} from {src['id']} assigned to {next_dept} ({assigned_officer}).", trigger_type, ts_now),
    )
    c.commit()
    return next_cid



def save_evidence(f, cid=""):
    if not f or not f.filename:
        return None
    ext = Path(f.filename).suffix.lower()
    head = f.stream.read(16)
    f.stream.seek(0)
    is_img = (ext in (".jpg", ".jpeg") and head[:2] == b"\xff\xd8") or (ext == ".png" and head[:4] == b"\x89PNG")
    is_vid = ext in (".mp4", ".webm") and len(head) >= 4
    if not (is_img or is_vid):
        raise ValueError("Evidence must be JPG/JPEG/PNG image or MP4/WEBM video (max 12 MB).")
    name = uuid.uuid4().hex + ext
    up_dir = WRITABLE_ROOT / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    f.save(up_dir / name)
    if cid:
        db().execute("INSERT INTO evidence_files(cid,filename,mime_type,uploaded_at) VALUES(?,?,?,?)", (cid, name, ext.lstrip("."), now()))
    return name


def notify(cid, msg):
    r = db().execute("SELECT user_id FROM complaints WHERE id=?", (cid,)).fetchone()
    if r and r["user_id"]:
        db().execute("INSERT INTO notifications(user_id,cid,msg,ts) VALUES(?,?,?,?)", (r["user_id"], cid, msg, now()))


@app.context_processor
def inject():
    uid, n = session.get("uid"), 0
    if uid:
        n = db().execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND seen=0", (uid,)).fetchone()[0]
    anns = db().execute("SELECT * FROM announcements WHERE active=1 ORDER BY id DESC LIMIT 3").fetchall()
    crit_open = db().execute("SELECT COUNT(*) FROM complaints WHERE priority='CRITICAL' AND status NOT IN ('Resolved','Closed')").fetchone()[0]
    return dict(uid=uid, uname=session.get("uname"), unread=n, announcements=anns, crit_open=crit_open)


def admin_only(fn):
    @wraps(fn)
    def w(*a, **k):
        return fn(*a, **k) if session.get("admin") else redirect(url_for("login"))
    return w


def citizen_only(fn):
    @wraps(fn)
    def w(*a, **k):
        return fn(*a, **k) if session.get("uid") else redirect(url_for("clogin"))
    return w



@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(ROOT / "static", filename)



@app.route("/logo.png")
def serve_logo():
    return send_from_directory(ROOT / "static", "logo.png")


@app.route("/favicon.png")
def serve_favicon():
    return send_from_directory(ROOT / "static", "favicon.png")


@app.route("/style.css")
def serve_style():
    return send_from_directory(ROOT / "static", "style.css")


@app.route("/app.js")
def serve_app_js():
    return send_from_directory(ROOT / "static", "app.js")


@app.route("/lang.js")
def serve_lang_js():
    resp = send_from_directory(ROOT / "static", "lang.js")
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


@app.get("/api/sla-summary")
def api_sla_summary():
    sync_escalations()
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    return jsonify(
        total=q("1"),
        pending=q("status NOT IN ('Resolved','Closed')"),
        in_progress=q("status='In Progress'"),
        resolved=q("status IN ('Resolved','Closed')"),
        critical_open=q("priority='CRITICAL' AND status NOT IN ('Resolved','Closed')"),
        overdue=q(overdue_sql()),
        repeat_flagged=q("fake_flag=1"),
        level_2_officer=q("status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=2"),
        level_3_supervisor=q("status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=3"),
        level_4_admin=q("status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=4"),
    )


@app.route("/api/escalations/sync", methods=["GET", "POST"])
def api_escalations_sync():
    promoted = sync_escalations()
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    return jsonify(
        status="ok",
        newly_escalated=promoted,
        level_2_officer=q("status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=2"),
        level_3_supervisor=q("status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=3"),
        level_4_admin=q("status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=4"),
    )


@app.route("/api/weather/sync", methods=["GET", "POST"])
def api_weather_sync():
    """Retrieve free Open-Meteo rainfall/weather data for wards and store in SQLite."""
    fallback_rain = float(request.args.get("fallback_rain", 35.0) or 35.0)
    res = sync_wards_weather(db(), WARDS, fallback_rain_mm=fallback_rain)
    return jsonify(res)


@app.get("/api/weather/latest")
def api_weather_latest():
    """Return latest stored ward weather telemetry and SLA policy rules from SQLite."""
    rows = db().execute(
        """
        SELECT w.ward, w.lat, w.lon, w.rainfall_mm, w.temperature_c, w.humidity_pct, w.wind_kmh, w.source, w.fetched_at
        FROM weather_telemetry w
        INNER JOIN (
            SELECT ward, MAX(id) AS max_id FROM weather_telemetry GROUP BY ward
        ) latest ON w.id = latest.max_id
        ORDER BY w.ward
        """
    ).fetchall()
    sla_rows = db().execute(
        "SELECT priority, response_hours, resolution_hours, escalation_role, description FROM sla_policies ORDER BY response_hours"
    ).fetchall()
    sync_logs = db().execute(
        "SELECT provider, status, records_synced, detail, synced_at FROM api_sync_log ORDER BY id DESC LIMIT 10"
    ).fetchall()
    return jsonify(
        weather=[dict(r) for r in rows],
        sla_policies=[dict(r) for r in sla_rows],
        recent_syncs=[dict(r) for r in sync_logs],
    )


@app.get("/api/geocode")
def api_geocode():
    """Geocode a place/ward using cached SQLite geo_cache and free Nominatim OpenStreetMap API."""
    q_text = request.args.get("q", "Ward 1 - Kallur, Kurnool")
    res = geocode_place_cached(db(), q_text)
    return jsonify(res)



def _compare_before_after_images(before_filename: str, after_filename: str) -> tuple[float, str]:
    """Compare before-and-after repair evidence images using basic pixel/size heuristics or byte similarity."""
    if not after_filename:
        return 0.0, "No after-repair photograph uploaded yet."
    if not before_filename:
        return 60.0, "After-repair photograph uploaded (no before photo was attached during submission)."
    try:
        p1 = WRITABLE_ROOT / "uploads" / before_filename
        p2 = WRITABLE_ROOT / "uploads" / after_filename
        if not p1.exists() or not p2.exists():
            return 50.0, "Before/after evidence recorded."
        b1 = p1.read_bytes()
        b2 = p2.read_bytes()
        if b1 == b2:
            return 0.0, "Warning: After-repair photo appears identical to the before photo. Officer should upload a new post-repair image."
        # Compute simple byte-distribution difference score (0-100 where higher means more visual change)
        len_min = min(len(b1), len(b2))
        if len_min == 0:
            return 50.0, "Before/after evidence recorded."
        step = max(1, len_min // 2048)
        diffs = sum(1 for i in range(0, len_min, step) if abs(b1[i] - b2[i]) > 18)
        sampled = max(1, len(range(0, len_min, step)))
        change_pct = round(min(100.0, (diffs / sampled) * 100.0), 1)
        size_diff_pct = round(abs(len(b1) - len(b2)) / max(1, max(len(b1), len(b2))) * 100.0, 1)
        combined = round(min(99.0, max(15.0, change_pct * 0.75 + size_diff_pct * 0.25)), 1)
        if combined >= 35.0:
            msg = f"Before-and-after images show distinct visual change ({combined}% difference). Ready for citizen verification."
        else:
            msg = f"Low visual difference detected ({combined}%). Please review closely or ask citizen to verify on-site."
        return combined, msg
    except Exception:
        return 50.0, "Before/after evidence recorded for citizen verification."


def compute_civicpulse_insights(conn=None) -> list[dict]:
    """Predict emerging ward/department hotspots before new complaints escalate (predictive governance)."""
    c = conn or db()
    rows = c.execute(
        """SELECT area, dept, COUNT(*) AS cnt,
                  SUM(CASE WHEN status NOT IN ('Resolved','Closed') THEN 1 ELSE 0 END) AS open_cnt,
                  SUM(CASE WHEN priority IN ('CRITICAL','HIGH') THEN 1 ELSE 0 END) AS hi_cnt,
                  ROUND(AVG(score), 1) AS avg_score
           FROM complaints
           GROUP BY area, dept
           ORDER BY cnt DESC, avg_score DESC"""
    ).fetchall()

    insights = []
    for r in rows:
        cnt = int(r["cnt"] or 0)
        open_cnt = int(r["open_cnt"] or 0)
        hi_cnt = int(r["hi_cnt"] or 0)
        avg_s = float(r["avg_score"] or 50.0)
        dept = r["dept"] or "Municipal Administration"
        area = r["area"] or "All Wards"

        risk = int(min(99, round(avg_s * 0.45 + cnt * 8 + open_cnt * 6 + hi_cnt * 5)))
        if risk >= 75:
            level = "CRITICAL"
        elif risk >= 55:
            level = "HIGH"
        elif risk >= 35:
            level = "MEDIUM"
        else:
            level = "LOW"

        if "Sanitation" in dept or "Water" in dept:
            pattern = "Possible Drainage Blockage / Waterlogging Hotspot"
            rec = "Schedule proactive drain desilting, culvert inspection, and pre-monsoon pump readiness before complaints spike."
        elif "Road" in dept:
            pattern = "Road Damage & Maintenance Priority Zone"
            rec = "Prioritize preventive pothole patching, surface leveling, and structural inspection ahead of heavy traffic or rainfall."
        elif "Electric" in dept:
            pattern = "Power Infrastructure & Safety Inspection Zone"
            rec = "Conduct preventive transformer, feeder line, and streetlight audit to reduce outages and electrical hazards."
        elif "Health" in dept:
            pattern = "Public Health & Vector-Borne Risk Watch"
            rec = "Deploy preventive fogging, sanitation drive, and community health screening in the ward."
        else:
            pattern = f"Recurring {dept} Service Cluster"
            rec = f"Allocate preventive field inspection team for {dept} in {area} to address recurring issues early."

        insights.append({
            "area": area,
            "dept": dept,
            "complaint_count": cnt,
            "open_count": open_cnt,
            "high_priority_count": hi_cnt,
            "avg_score": avg_s,
            "risk_score": risk,
            "risk_level": level,
            "pattern_type": pattern,
            "recommendation": rec,
        })

    # Persist latest snapshot into civicpulse_predictions
    ts_now = now()
    c.execute("DELETE FROM civicpulse_predictions")
    for it in insights[:30]:
        c.execute(
            """INSERT INTO civicpulse_predictions(area, dept, pattern_type, risk_score, risk_level, complaint_count, recommendation, created)
               VALUES(?,?,?,?,?,?,?,?)""",
            (it["area"], it["dept"], it["pattern_type"], it["risk_score"], it["risk_level"], it["complaint_count"], it["recommendation"], ts_now),
        )
    c.commit()
    return insights


@app.route("/civicpulse")
def civicpulse():
    insights = compute_civicpulse_insights()
    high_risk = [x for x in insights if x["risk_level"] in ("CRITICAL", "HIGH")]
    return render_template("civicpulse.html", insights=insights, high_risk=high_risk, total_patterns=len(insights))


@app.get("/api/civicpulse")
def api_civicpulse():
    insights = compute_civicpulse_insights()
    return jsonify(status="ok", count=len(insights), predictions=insights)




@app.route("/intelligence")
def intelligence():
    root_causes = analyze_root_causes_and_clusters(db())
    disruption_alerts = compute_disruption_alerts(db())
    resource_plan = build_resource_plan(db())
    repeat_issues = detect_repeat_issues(db())
    top_supported = db().execute(
        """SELECT id, area, dept, sub, status, priority, score, COALESCE(supporter_count,0) AS sup_cnt, COALESCE(impact_score,50) AS imp_score, description
           FROM complaints ORDER BY COALESCE(supporter_count,0) DESC, COALESCE(impact_score,50) DESC LIMIT 8"""
    ).fetchall()
    kb_items = suggest_resolution_knowledge(db(), "", limit=6)
    return render_template(
        "intelligence.html",
        root_causes=root_causes,
        disruption_alerts=disruption_alerts,
        resource_plan=resource_plan,
        repeat_issues=repeat_issues,
        top_supported=top_supported,
        kb_items=kb_items,
    )


@app.get("/api/intelligence")
def api_intelligence():
    return jsonify(
        status="ok",
        root_causes=analyze_root_causes_and_clusters(db()),
        disruption_alerts=compute_disruption_alerts(db()),
        resource_plan=build_resource_plan(db()),
        repeat_issues=detect_repeat_issues(db()),
        knowledge_hub=suggest_resolution_knowledge(db(), request.args.get("q", ""), dept=request.args.get("dept", ""), limit=5),
    )


@app.route("/")
def home():
    if db().execute("SELECT COUNT(*) FROM complaints").fetchone()[0] == 0:
        seed_demo()
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    stats = dict(
        Total=q("1"),
        Pending=q("status NOT IN ('Resolved','Closed')"),
        Resolved=q("status IN ('Resolved','Closed')"),
        Critical=q("priority='CRITICAL'"),
        Overdue=q(overdue_sql()),
    )
    return render_template("index.html", stats=stats, depts=dlist(), emergency=EMERGENCY)


@app.post("/api/predict")
def api_predict():
    d = request.get_json(force=True) or {}
    txt = d.get("text", "")
    area = d.get("area", WARDS[0][0])
    r = classify(txt, area)
    risk = evaluate_risk_and_priority("", txt, r["department"], r["urgency_score"])
    abusive = detect_inappropriate_language(txt)
    return jsonify(
        dept=r["department"],
        sub=r["sub_category"],
        conf=r["confidence"],
        priority=risk["priority"],
        score=risk["score"],
        why=risk["explanation"],
        abusive=abusive,
    )


@app.post("/api/chat")
def api_chat():
    d = request.get_json(force=True) or {}
    res = answer_chatbot_doubt(
        d.get("message", ""),
        d.get("lang", "en"),
        audio_enabled=bool(d.get("audio", False)),
    )
    return jsonify(res)


def _nearest_ward(lat: float, lon: float) -> str:
    best_w = WARDS[0][0]
    best_d = 1e18
    for w_name, w_lat, w_lon in WARDS:
        d2 = (lat - w_lat) ** 2 + (lon - w_lon) ** 2
        if d2 < best_d:
            best_d = d2
            best_w = w_name
    return best_w


@app.route("/submit", methods=["GET", "POST"])
def submit():
    try:
        if request.method == "GET":
            return render_template("submit.html", areas=list(AREAS), wards_meta=WARDS, emergency=EMERGENCY)
        f = request.form
        desc = f.get("description", "").strip()
        title = f.get("title", "").strip()
        mobile_raw = "".join(ch for ch in f.get("mobile", "") if ch.isdigit())
        loc_mode = (f.get("location_mode") or "preset").strip()
        custom_loc = f.get("custom_location", "").strip()
        lat_str = f.get("lat", "").strip()
        lon_str = f.get("lon", "").strip()
        area_input = f.get("area", "").strip()

        if loc_mode in ("current", "other") and custom_loc:
            area = custom_loc[:120]
        elif area_input:
            area = area_input[:120]
        elif lat_str and lon_str:
            try:
                area = f"{_nearest_ward(float(lat_str), float(lon_str))} (GPS {float(lat_str):.4f}, {float(lon_str):.4f})"
            except Exception:
                area = WARDS[0][0]
        else:
            area = ""

        if len(mobile_raw) < 10:
            flash("Please enter a valid 10-digit Mobile Number (no email or password needed).", "danger")
            return render_template("submit.html", areas=list(AREAS), wards_meta=WARDS, emergency=EMERGENCY, prefill=dict(f))
        if not area:
            flash("Please choose a location, use your current GPS location, or enter another address.", "danger")
            return render_template("submit.html", areas=list(AREAS), wards_meta=WARDS, emergency=EMERGENCY, prefill=dict(f))
        if len(desc) < 10:
            flash("Please describe your problem in at least 10 characters (by voice or typing).", "danger")
            return render_template("submit.html", areas=list(AREAS), wards_meta=WARDS, emergency=EMERGENCY, prefill=dict(f))

        try:
            lang_check = detect_inappropriate_language(f"{title} {desc}")
        except Exception:
            lang_check = {"flagged": False}
        if lang_check.get("flagged"):
            return render_template(
                "submit.html",
                areas=list(AREAS),
                wards_meta=WARDS,
                emergency=EMERGENCY,
                profanity_warning=lang_check,
                prefill=dict(f),
            )

        cid = next_complaint_id()
        photo = ""
        try:
            photo = save_evidence(request.files.get("photo"), cid=cid)
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("submit"))
        except Exception:
            photo = ""

        combined_problem = (title + ". " if title else "") + desc
        try:
            r = classify(combined_problem, area)
        except Exception:
            r = {"department": DEPTS[0], "sub_category": "General Civic Issue", "urgency_score": 0.5, "key_phrases": []}
        dept = r.get("department") or DEPTS[0]

        d = None
        try:
            d = find_dup(desc, area)
        except Exception:
            d = None
        master = d[0] if d else cid
        affected_cnt = 1
        if d:
            try:
                affected_cnt = db().execute("SELECT COUNT(*) FROM complaints WHERE master_id=?", (master,)).fetchone()[0] + 1
                db().execute(
                    "INSERT INTO duplicate_links(master_id,duplicate_cid,similarity,status,created) VALUES(?,?,?,'Suggested',?)",
                    (master, cid, round(d[2], 3), now()),
                )
            except Exception:
                affected_cnt = 1

        danger_words = ("live wire", "electric wire", "sparking", "shock", "fire", "gas leak", "manhole", "open manhole", "flood", "drowning", "accident", "bleeding", "unconscious", "collapse", "dengue", "contaminated", "కరెంట్ తీగ", "షాక్", "మంటలు", "ప్రమాదం")
        is_emerg = any(w in combined_problem.lower() for w in danger_words)
        try:
            risk = evaluate_risk_and_priority(
                title=title,
                description=desc,
                dept=dept,
                base_ml_score=r.get("urgency_score", 0.5),
                has_photo=bool(photo),
                affected_count=affected_cnt,
                emergency_flag=is_emerg,
            )
        except Exception:
            risk = {"priority": "HIGH" if is_emerg else "MEDIUM", "score": 80 if is_emerg else 55, "explanation": "Rule-based fallback routing."}
        pri = risk.get("priority", "MEDIUM")
        score = risk.get("score", 55)
        why = risk.get("explanation", "")
        due = (datetime.now() + timedelta(hours=SLA_H.get(pri, 24))).strftime("%Y-%m-%d %H:%M:%S")

        assigned_officer = "Duty Nodal Officer"
        try:
            dept_row = db().execute("SELECT head FROM departments WHERE name=?", (dept,)).fetchone()
            if dept_row and dept_row["head"]:
                assigned_officer = dept_row["head"]
        except Exception:
            pass

        try:
            ack = build_bilingual_acknowledgement(cid, dept, pri, due)
        except Exception:
            ack = {"en": f"Complaint {cid} registered.", "te": f"ఫిర్యాదు {cid} నమోదైంది."}
        try:
            ai_resp = generate_ai_response(title, desc, dept, pri, "Submitted", cid)
        except Exception:
            ai_resp = f"Complaint {cid} assigned to {dept}."
        escalated_flag = 1 if pri == "CRITICAL" else 0
        init_esc_level = 2
        try:
            fake_flag, fake_note = check_repeat_mobile_flag(mobile_raw)
        except Exception:
            fake_flag, fake_note = 0, ""
        if fake_note:
            why = f"{why} | {fake_note}"

        auto_title = title if title else f"{r.get('sub_category', 'Civic Issue')} ({area})"

        try:
            root_cause_str, _ = infer_root_cause(desc, dept, r.get("sub_category", ""))
        except Exception:
            root_cause_str = "Infrastructure / Service Delay"
        try:
            sec_pairs = detect_secondary_departments(desc, dept, dlist())
        except Exception:
            sec_pairs = []
        sec_dept_names = ", ".join(sd for sd, _ in sec_pairs)
        try:
            imp_score, imp_reason = compute_citizen_impact(db(), area, dept, desc, supporter_count=0, base_score=score)
        except Exception:
            imp_score, imp_reason = score, "Standard ward impact"
        why = f"{why} | {imp_reason}"

        conn = db()
        # Ensure complaints table exists even if a custom schema was used
        conn.execute("""
            CREATE TABLE IF NOT EXISTS complaints(
                id TEXT PRIMARY KEY,created TEXT,name TEXT,mobile TEXT,district TEXT,area TEXT,title TEXT,description TEXT,
                category TEXT,ai_dept TEXT,dept TEXT,sub TEXT,priority TEXT,score INTEGER,why TEXT,sla_due TEXT,
                status TEXT,master_id TEXT,lang TEXT,photo TEXT,phrases TEXT,remarks TEXT,user_id TEXT,
                ai_reply_en TEXT,ai_reply_te TEXT,emergency_flag INTEGER,officer TEXT,escalated INTEGER,
                fake_flag INTEGER,escalation_level INTEGER,supporter_count INTEGER,impact_score INTEGER,
                impact_reason TEXT,secondary_depts TEXT,root_cause TEXT
            )
        """)
        conn.execute(
            """INSERT INTO complaints(
                id,created,name,mobile,district,area,title,description,category,ai_dept,dept,sub,
                priority,score,why,sla_due,status,master_id,lang,photo,phrases,remarks,
                user_id,ai_reply_en,ai_reply_te,emergency_flag,officer,escalated,fake_flag,escalation_level,
                supporter_count,impact_score,impact_reason,secondary_depts,root_cause
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                cid, now(), f.get("name", "").strip(), mobile_raw, f.get("district", "Kurnool").strip() or "Kurnool", area,
                auto_title, desc, "Complaint", dept, dept, r.get("sub_category", "General"), pri, score, why, due,
                "Submitted", master, f.get("lang", "en"), photo, ", ".join(r.get("key_phrases", [])), "",
                None, ack.get("en", ""), ack.get("te", ""), 1 if is_emerg else 0, assigned_officer, escalated_flag, fake_flag, init_esc_level,
                0, imp_score, imp_reason, sec_dept_names, root_cause_str,
            ),
        )
        for sd_name, sd_resp in sec_pairs:
            try:
                conn.execute(
                    "INSERT INTO department_tasks(cid, dept, role_type, responsibility, status, updated_at) VALUES(?,?, 'Supporting', ?, 'Pending', ?)",
                    (cid, sd_name, sd_resp, now()),
                )
            except Exception:
                pass
        try:
            record_accountability_event(
                conn, cid, "Submission & Routing", "Citizen / JanaSeva AI",
                f"Registered {cid} under {dept} ({r.get('sub_category', 'General')}), Root Cause: {root_cause_str}. {imp_reason}",
                evidence_ref=photo or "",
            )
        except Exception:
            pass
        log_msg = f"Complaint registered ({pri} risk, score {score}/100) and routed to {dept} ({assigned_officer})."
        if d:
            log_msg += f" Grouped under Master Incident {master} ({affected_cnt} affected reports; individual ID preserved)."
        if escalated_flag:
            log_msg += " Immediate CRITICAL administrator alert triggered."
        try:
            log(cid, "Submitted", log_msg)
        except Exception:
            pass
        try:
            role_2 = ESCALATION_ROLES[2] if isinstance(ESCALATION_ROLES, (list, tuple)) and len(ESCALATION_ROLES) > 2 else "Ward Nodal Officer"
            conn.execute(
                "INSERT INTO escalation_events(cid, from_level, to_level, authority_role, reason, actor, created) VALUES(?,?,?,?,?,?,?)",
                (cid, 1, 2, role_2, f"Level 1 unique ID {cid} generated and routed to {dept} officer ({assigned_officer}) with SLA {due}.", "JanaSeva Intake Router", now()),
            )
        except Exception:
            pass
        conn.commit()

        selected_lang = f.get("lang", "en")
        if selected_lang not in ("en", "te"):
            selected_lang = "en"

        return render_template(
            "done.html",
            cid=cid,
            r=r,
            dept=dept,
            pri=pri,
            score=score,
            due=due,
            why=why,
            dup=d,
            affected_cnt=affected_cnt,
            ack=ack,
            ai_resp=ai_resp,
            lang=selected_lang,
            officer=assigned_officer,
            emergency=EMERGENCY,
        )
    except Exception as _submit_exc:
        import traceback
        print('SUBMIT ERROR:', traceback.format_exc())
        try:
            db().rollback()
        except Exception:
            pass
        _err_msg = f"{type(_submit_exc).__name__}: {str(_submit_exc)[:180]}"
        flash(f'Complaint could not be saved ({_err_msg}). Please retry.', 'danger')
        return render_template('submit.html', areas=list(AREAS), wards_meta=WARDS, emergency=EMERGENCY, prefill=dict(request.form))
@app.route("/receipt/<cid>")
def receipt(cid):
    cid_norm = cid.strip().upper()
    c = db().execute("SELECT * FROM complaints WHERE UPPER(id)=?", (cid_norm,)).fetchone()
    if not c:
        flash("Complaint receipt not found.", "warning")
        return redirect(url_for("track"))
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=A4)
        pdf.setTitle(f"JanaSeva_Receipt_{c['id']}")
        y = 780
        pdf.setFont("Helvetica-Bold", 16)
        pdf.drawString(50, y, "JanaSeva - Official Grievance Acknowledgement Receipt")
        y -= 30
        pdf.setFont("Helvetica", 11)
        lines = [
            f"Complaint ID: {c['id']}",
            f"Submission Date: {c['created']}",
            f"District / Area: {c['district']} - {c['area']}",
            f"Assigned Department: {c['dept']} | Sub-Category: {c['sub']}",
            f"Assigned Officer: {c['officer'] or 'Duty Nodal Officer'}",
            f"Risk Priority: {c['priority']} (Score: {c['score']}/100) | Status: {c['status']}",
            f"SLA Deadline: {c['sla_due']}",
            f"Master Incident ID: {c['master_id']}",
            f"Issue Summary: {mask_pii(c['description'])[:105]}",
        ]
        for ln in lines:
            pdf.drawString(50, y, ln)
            y -= 22
        pdf.save()
        buf.seek(0)
        return Response(buf.getvalue(), mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename={c['id']}_receipt.pdf"})
    except Exception:
        txt = (
            f"JanaSeva Official Receipt\n"
            f"Complaint ID: {c['id']}\n"
            f"Submitted: {c['created']}\n"
            f"Area: {c['area']}, {c['district']}\n"
            f"Department: {c['dept']} ({c['sub']})\n"
            f"Priority: {c['priority']} ({c['score']}/100)\n"
            f"Status: {c['status']}\n"
            f"SLA Deadline: {c['sla_due']}\n"
            f"Master Incident: {c['master_id']}\n"
        )
        return Response(txt, mimetype="text/plain", headers={"Content-Disposition": f"attachment; filename={c['id']}_receipt.txt"})


@app.route("/track", methods=["GET", "POST"])
def track():
    if request.method == "POST":
        cid_post = request.form.get("cid", "").strip().upper()
        rating = request.form.get("rating", type=int)
        comment = request.form.get("feedback", "").strip()
        action_type = (request.form.get("action") or "feedback").strip()
        if cid_post and action_type == "forward_next":
            row_c = db().execute("SELECT * FROM complaints WHERE id=?", (cid_post,)).fetchone()
            if row_c:
                residue_note = mask_pii(comment) or "Drain/site was cleaned, but removed garbage/silt was left on the roadside and needs clearance."
                next_id = forward_to_next_department(
                    cid_post,
                    target_dept="Sanitation & Waste",
                    followup_note=residue_note,
                    trigger_type="Citizen Roadside Residue Report (Auto-Forwarded)",
                )
                if next_id:
                    flash(
                        f"No need to file a new complaint! Automatically forwarded to Sanitation & Waste for roadside cleanup under linked ID {next_id}.",
                        "success",
                    )
                    return redirect(url_for("track", id=next_id))
            return redirect(url_for("track", id=cid_post))
        if cid_post and action_type == "support_issue":
            sup_mob = "".join(ch for ch in (request.form.get("supporter_mobile") or "") if ch.isdigit())
            sup_note = mask_pii((request.form.get("feedback") or "").strip()) or "Also affected by this same problem in the area."
            if len(sup_mob) >= 10:
                row_c = db().execute("SELECT * FROM complaints WHERE id=?", (cid_post,)).fetchone()
                if row_c:
                    try:
                        db().execute(
                            "INSERT INTO community_supporters(cid, supporter_mobile, note, created) VALUES(?,?,?,?)",
                            (cid_post, sup_mob[-10:], sup_note, now()),
                        )
                        new_cnt = db().execute("SELECT COUNT(*) FROM community_supporters WHERE cid=?", (cid_post,)).fetchone()[0]
                        new_imp, new_imp_reason = compute_citizen_impact(
                            db(), row_c["area"], row_c["dept"], row_c["description"], supporter_count=new_cnt, base_score=int(row_c["score"] or 50)
                        )
                        db().execute(
                            "UPDATE complaints SET supporter_count=?, impact_score=?, impact_reason=? WHERE id=?",
                            (new_cnt, new_imp, new_imp_reason, cid_post),
                        )
                        record_accountability_event(
                            db(), cid_post, "Community Support", f"Citizen (+{sup_mob[-4:]})",
                            f"Supporting report added ({new_cnt} total supporters). {new_imp_reason} Note: {sup_note}",
                        )
                        db().commit()
                        flash(f"Your supporting report was recorded! Total community supporters for {cid_post}: {new_cnt}.", "success")
                    except Exception:
                        flash("This mobile number has already registered support for this complaint.", "info")
            else:
                flash("Enter a valid 10-digit mobile number to add a supporting report.", "warning")
            return redirect(url_for("track", id=cid_post))
        if cid_post and action_type == "confirm_resolved":
            row_c = db().execute("SELECT * FROM complaints WHERE id=?", (cid_post,)).fetchone()
            if row_c:
                cnote = mask_pii(comment) or "Citizen confirmed the problem is fixed."
                db().execute(
                    "UPDATE complaints SET citizen_confirmed=1, resolution_verified=1, verification_status='Citizen Confirmed', citizen_confirm_note=?, status='Closed' WHERE id=?",
                    (cnote, cid_post),
                )
                log(cid_post, "Closed", f"Resolution verified and confirmed by citizen: {cnote}", 1)
                notify(cid_post, f"{cid_post}: Thank you for confirming the resolution!")
                db().commit()
                flash("Thank you! You have verified and confirmed that this complaint is resolved.", "success")
            return redirect(url_for("track", id=cid_post))
        if cid_post and action_type == "reopen":
            row_c = db().execute("SELECT * FROM complaints WHERE id=?", (cid_post,)).fetchone()
            if row_c:
                reopen_reason = mask_pii(comment) or "Citizen reported the problem still remains after officer marked it resolved."
                new_due = (datetime.now() + timedelta(hours=SLA_H.get(row_c["priority"], 48))).strftime("%Y-%m-%d %H:%M:%S")
                db().execute(
                    "UPDATE complaints SET status='In Progress', sla_due=?, escalated=1, citizen_confirmed=0, resolution_verified=0, verification_status='Disputed - Reopened', citizen_confirm_note=? WHERE id=?",
                    (new_due, reopen_reason, cid_post),
                )
                log(cid_post, "In Progress", f"Resolution disputed & reopened by citizen: {reopen_reason} (New SLA: {new_due}).", 1)
                notify(cid_post, f"{cid_post}: Reopened by citizen because problem remains — {reopen_reason}")
                db().commit()
                flash("Complaint reopened and moved back to In Progress for further action.", "warning")
            return redirect(url_for("track", id=cid_post))
        if False and action_type == "reopen":
            row_c = db().execute("SELECT * FROM complaints WHERE id=?", (cid_post,)).fetchone()
            if row_c:
                reopen_reason = mask_pii(comment) or "Citizen reported issue is still unresolved."
                new_due = (datetime.now() + timedelta(hours=SLA_H.get(row_c["priority"], 48))).strftime("%Y-%m-%d %H:%M:%S")
                db().execute(
                    "UPDATE complaints SET status='In Progress', sla_due=?, escalated=1 WHERE id=?",
                    (new_due, cid_post),
                )
                log(cid_post, "In Progress", f"Reopened by citizen follow-up: {reopen_reason} (New SLA: {new_due}).", 1)
                notify(cid_post, f"{cid_post}: Reopened by citizen for follow-up — {reopen_reason}")
                db().commit()
                flash("Complaint reopened and moved back to In Progress with an updated SLA deadline.", "warning")
            return redirect(url_for("track", id=cid_post))
        if cid_post and rating and 1 <= rating <= 5:
            safe_fb = mask_pii(comment)
            db().execute("UPDATE complaints SET rating=?, feedback=? WHERE id=?", (rating, safe_fb, cid_post))
            db().execute("INSERT INTO feedback_entries(cid,rating,comment,created) VALUES(?,?,?,?)", (cid_post, rating, safe_fb, now()))
            db().commit()
            flash("Thank you! Your feedback and rating have been recorded.", "success")
        return redirect(url_for("track", id=cid_post))

    sync_escalations()
    raw_query = request.args.get("id", "").strip()
    cid = raw_query.upper()
    c = h = master_row = None
    esc_events = []
    mobile_matches = []
    affected_count = 0
    if cid:
        c = db().execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
        if not c:
            digits = "".join(ch for ch in raw_query if ch.isdigit())
            if len(digits) >= 10:
                mobile_matches = db().execute(
                    "SELECT * FROM complaints WHERE REPLACE(REPLACE(mobile,' ',''),'+','') LIKE ? ORDER BY created DESC LIMIT 20",
                    ("%" + digits[-10:],),
                ).fetchall()
                if len(mobile_matches) == 1:
                    c = mobile_matches[0]
                    cid = c["id"]
        if c:
            h = db().execute("SELECT ts,status,note FROM history WHERE cid=? AND public=1 ORDER BY ts", (c["id"],)).fetchall()
            esc_events = db().execute("SELECT * FROM escalation_events WHERE cid=? ORDER BY id", (c["id"],)).fetchall()
            master_row = db().execute("SELECT * FROM complaints WHERE id=?", (c["master_id"],)).fetchone()
            affected_count = db().execute("SELECT COUNT(*) n FROM complaints WHERE master_id=?", (c["master_id"],)).fetchone()["n"]
    od = bool(c and c["status"] not in ("Resolved", "Closed") and c["sla_due"] < now())
    steps = (
        build_stepwise_tracking_stages(
            c["status"],
            c["dept"],
            c["officer"] or "Duty Nodal Officer",
            c["sla_due"],
            c["master_id"],
            affected_count,
            escalation_level=int(c["escalation_level"] or 2),
            overdue=od,
        )
        if c
        else []
    )
    parent_row = db().execute("SELECT * FROM complaints WHERE id=?", (c["parent_cid"],)).fetchone() if (c and c["parent_cid"]) else None
    child_row = db().execute("SELECT * FROM complaints WHERE id=?", (c["forwarded_to_cid"],)).fetchone() if (c and c["forwarded_to_cid"]) else None
    handoff_logs = (
        db().execute(
            "SELECT * FROM handoff_events WHERE source_cid=? OR target_cid=? ORDER BY id",
            (c["id"], c["id"]),
        ).fetchall()
        if c
        else []
    )
    suggested_wf = detect_next_workflow_step(c) if c else None
    acc_logs = db().execute("SELECT * FROM accountability_logs WHERE cid=? ORDER BY id DESC", (c["id"],)).fetchall() if c else []
    dept_tasks = db().execute("SELECT * FROM department_tasks WHERE cid=? ORDER BY id", (c["id"],)).fetchall() if c else []
    sup_count = int(c["supporter_count"] or 0) if (c and "supporter_count" in c.keys()) else 0
    return render_template(
        "track.html",
        c=c, h=h, esc_events=esc_events, esc_roles=ESCALATION_ROLES, mobile_matches=mobile_matches,
        parent_row=parent_row, child_row=child_row, handoff_logs=handoff_logs, suggested_wf=suggested_wf,
        acc_logs=acc_logs, dept_tasks=dept_tasks, sup_count=sup_count,
        cid=raw_query, master=affected_count, master_row=master_row,
        overdue=od, desc=mask_pii(c["description"]) if c else "", statuses=STATUSES, steps=steps,
    )


@app.route("/map")
def hotspot():
    rain = request.args.get("rain", "35", type=str)
    drain = request.args.get("drain", "65", type=str)
    return render_template("map.html", depts=dlist(), rain=rain, drain=drain)


@app.route("/api/hotspots")
def hotspots():
    w, a = [], []
    for k, col in (("dept", "dept"), ("priority", "priority")):
        if request.args.get(k):
            w.append(f"{col}=?")
            a.append(request.args[k])
    rain = float(request.args.get("rain", 35) or 35)
    drain = float(request.args.get("drain", 65) or 65)
    rows = db().execute(
        f"SELECT area, COUNT(*) n, ROUND(AVG(score)) s FROM complaints {'WHERE ' + ' AND '.join(w) if w else ''} GROUP BY area",
        a,
    ).fetchall()
    out = []
    for r in rows:
        if r["area"] in AREAS:
            fl = compute_flood_risk_score(r["area"], r["n"], r["s"] or 50, rain, drain)
            out.append(
                dict(
                    area=r["area"], n=r["n"], score=r["s"],
                    lat=AREAS[r["area"]][0], lon=AREAS[r["area"]][1],
                    flood_score=fl["risk_score"], flood_level=fl["risk_level"], flood_action=fl["recommended_action"],
                )
            )
    if not out:
        for w_name, w_lat, w_lon in WARDS:
            fl = compute_flood_risk_score(w_name, 1, 50.0, rain, drain)
            out.append(
                dict(
                    area=w_name, n=0, score=50,
                    lat=w_lat, lon=w_lon,
                    flood_score=fl["risk_score"], flood_level=fl["risk_level"], flood_action=fl["recommended_action"],
                )
            )
    return jsonify(out)



@app.route("/analytics")
def analytics():
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    tot, res = q("1"), q("status IN ('Resolved','Closed')")
    crit_cnt = q("priority='CRITICAL'")
    high_open = q("priority='HIGH' AND status NOT IN ('Resolved','Closed')")
    avg_rating = db().execute("SELECT ROUND(AVG(rating), 2) FROM feedback_entries").fetchone()[0] or 0.0
    fb_count = db().execute("SELECT COUNT(*) FROM feedback_entries").fetchone()[0]
    area_rows = db().execute(
        """SELECT area, COUNT(*) total_c,
                  SUM(status NOT IN ('Resolved','Closed')) open_c,
                  ROUND(AVG(score), 1) avg_urg
           FROM complaints GROUP BY area ORDER BY total_c DESC"""
    ).fetchall()
    area_stats = []
    for ar in area_rows:
        fl = compute_flood_risk_score(ar["area"], ar["total_c"], ar["avg_urg"] or 50, 45.0, 60.0)
        area_stats.append(dict(area=ar["area"], total=ar["total_c"], open_c=ar["open_c"], avg_urg=ar["avg_urg"], flood=fl))

    masters = db().execute(
        """SELECT master_id, MIN(area) area, MIN(dept) dept, MIN(status) status, COUNT(*) citizens
           FROM complaints GROUP BY master_id HAVING COUNT(*) > 1 ORDER BY citizens DESC LIMIT 15"""
    ).fetchall()
    recent_fb = db().execute("SELECT cid, rating, comment, created FROM feedback_entries ORDER BY id DESC LIMIT 10").fetchall()
    dept_perf = db().execute(
        """SELECT dept, COUNT(*) total,
                  SUM(status IN ('Resolved','Closed')) resolved,
                  ROUND(AVG(score), 1) avg_score
           FROM complaints GROUP BY dept ORDER BY total DESC"""
    ).fetchall()
    return render_template(
        "analytics.html",
        tot=tot, res=res, crit_cnt=crit_cnt, high_open=high_open,
        avg_rating=avg_rating, fb_count=fb_count,
        area_stats=area_stats, masters=masters, recent_fb=recent_fb, dept_perf=dept_perf,
    )


@app.route("/dashboard")
def dashboard():
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    tot, res = q("1"), q("status IN ('Resolved','Closed')")
    depts = db().execute("SELECT dept, COUNT(*) n, SUM(status IN ('Resolved','Closed')) r FROM complaints GROUP BY dept ORDER BY n DESC").fetchall()
    areas = db().execute("SELECT area, COUNT(*) n FROM complaints WHERE status NOT IN ('Resolved','Closed') GROUP BY area ORDER BY n DESC LIMIT 5").fetchall()
    feed = [
        dict(id=r["id"], dept=r["dept"], area=r["area"], priority=r["priority"], status=r["status"], text=mask_pii(r["description"])[:110])
        for r in db().execute(f"SELECT * FROM complaints ORDER BY {PRIORITY_ORDER_SQL}, score DESC, created DESC LIMIT 10")
    ]
    return render_template(
        "dashboard.html",
        tot=tot, res=res, rate=round(100 * res / tot) if tot else 0,
        crit=q("priority='CRITICAL' AND status NOT IN ('Resolved','Closed')"),
        late=q(overdue_sql()), depts=depts, areas=areas, feed=feed,
    )


@app.route("/reports")
def reports():
    by = lambda col: [dict(k=r[0], n=r[1]) for r in db().execute(f"SELECT {col}, COUNT(*) FROM complaints GROUP BY {col}")]
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    summary = dict(
        total=q("1"),
        resolved=q("status IN ('Resolved','Closed')"),
        pending=q("status NOT IN ('Resolved','Closed')"),
        overdue=q(overdue_sql()),
        critical=q("priority='CRITICAL'"),
        avg_rating=db().execute("SELECT ROUND(AVG(rating), 2) FROM feedback_entries").fetchone()[0] or 0.0,
    )
    top_areas = db().execute("SELECT area, COUNT(*) n FROM complaints GROUP BY area ORDER BY n DESC LIMIT 5").fetchall()
    return render_template("reports.html", dept=by("dept"), status=by("status"), pri=by("priority"), summary=summary, top_areas=top_areas)


@app.route("/reports.csv")
def reports_csv():
    rows = db().execute(
        f"SELECT id,created,area,dept,sub,priority,score,status,sla_due,master_id,rating FROM complaints ORDER BY {PRIORITY_ORDER_SQL}, score DESC"
    ).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(rows[0].keys() if rows else ["no data"])
    w.writerows([list(r) for r in rows])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=janaseva_report.csv"})


@app.route("/reports.pdf")
def reports_pdf():
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=A4)
        pdf.setTitle("JanaSeva_Weekly_Report")
        pdf.setFont("Helvetica-Bold", 15)
        pdf.drawString(50, 780, "JanaSeva - Weekly Grievance & Risk Analytics Report (Simulated Demo)")
        pdf.setFont("Helvetica", 11)
        lines = [
            f"Generated At: {now()}",
            "Total Complaints: " + str(q("1")) + " | Resolved: " + str(q("status IN ('Resolved','Closed')")),
            "Pending: " + str(q("status NOT IN ('Resolved','Closed')")) + " | Overdue: " + str(q(overdue_sql())),
            "Critical Priority: " + str(q("priority='CRITICAL'")),
        ]
        y = 745
        for ln in lines:
            pdf.drawString(50, y, ln)
            y -= 24
        pdf.save()
        buf.seek(0)
        return Response(buf.getvalue(), mimetype="application/pdf", headers={"Content-Disposition": "attachment; filename=janaseva_weekly_report.pdf"})
    except Exception:
        return redirect(url_for("reports"))


@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        payload = request.get_json(silent=True) if request.is_json else None
        u = ((payload.get("user") if payload else request.form.get("user")) or "").strip()
        p = ((payload.get("password") if payload else request.form.get("password")) or "").strip()
        env_user = (os.environ.get("ADMIN_USER") or "").strip()
        env_pass = (os.environ.get("ADMIN_PASSWORD") or "").strip()
        env_hash = (os.environ.get("ADMIN_PASSWORD_HASH") or "").strip()

        valid_default = (u == "admin" and p == "InfinitIQ")
        valid_env_plain = bool(env_pass and u == (env_user or "admin") and p == env_pass)
        valid_env_hash = False
        if env_hash and u == (env_user or "admin") and p:
            try:
                valid_env_hash = check_password_hash(env_hash, p)
            except Exception:
                valid_env_hash = False

        if valid_default or valid_env_plain or valid_env_hash:
            session.clear()
            session.permanent = True
            session["admin"] = True
            session["admin_user"] = u or "admin"
            session.modified = True
            target_url = url_for("admin")
            if payload:
                return jsonify(ok=True, redirect=target_url)
            resp = redirect(target_url, code=303)
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return resp
        if payload:
            return jsonify(ok=False, error="Invalid credentials. Use username 'admin' and password 'InfinitIQ'."), 401
        flash("Invalid credentials. Use username 'admin' and password 'InfinitIQ'.", "danger")
    return render_template("login.html")


@app.route("/uploads/<name>")
@admin_only
def uploads(name):
    return send_from_directory(WRITABLE_ROOT / "uploads", name)


@app.route("/admin/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/admin/complaints", methods=["GET", "POST"])
@admin_only
def admin_complaints():
    return admin()


@app.route("/admin", methods=["GET", "POST"])
@admin_only
def admin():
    if request.method == "POST" and request.form.get("action") == "announce":
        atitle = request.form.get("ann_title", "").strip()
        abody = request.form.get("ann_body", "").strip()
        aarea = request.form.get("ann_area", "All Wards").strip()
        if atitle and abody:
            db().execute("INSERT INTO announcements(title,body,area,created,active) VALUES(?,?,?,?,1)", (atitle, abody, aarea, now()))
            db().commit()
            flash("Public announcement published.", "success")
        return redirect(url_for("admin"))

    # Run 4-level SLA escalation engine & prevent low-risk complaints from aging indefinitely (> 5 days -> bump to MEDIUM)
    sync_escalations()
    stale_cutoff = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
    db().execute(
        "UPDATE complaints SET priority='MEDIUM', escalated=1, escalation_level=MAX(COALESCE(escalation_level,2), 3) WHERE priority='LOW' AND status NOT IN ('Resolved','Closed') AND created < ?",
        (stale_cutoff,),
    )
    db().commit()

    w, a = [], []
    for k in ("status", "dept", "priority", "area", "category"):
        val = (request.args.get(k) or "").strip()
        if val:
            w.append(f"{k}=?")
            a.append(val)
    if (request.args.get("date") or "").strip():
        w.append("date(created)=?")
        a.append(request.args["date"].strip())
    if (request.args.get("esc_level") or "").strip() in ("2", "3", "4"):
        w.append("COALESCE(escalation_level, 2)=?")
        a.append(int(request.args["esc_level"].strip()))
    if (request.args.get("q") or "").strip():
        q_val = request.args["q"].strip().upper()
        w.append("(UPPER(id) LIKE ? OR UPPER(title) LIKE ? OR UPPER(description) LIKE ? OR UPPER(name) LIKE ?)")
        like_q = "%" + q_val + "%"
        a.extend([like_q, like_q, like_q, like_q])

    rows = db().execute(
        f"""SELECT *, ({overdue_sql()}) AS late
            FROM complaints {'WHERE ' + ' AND '.join(w) if w else ''}
            ORDER BY {PRIORITY_ORDER_SQL}, score DESC, created DESC LIMIT 200""",
        a,
    ).fetchall()
    cnt = lambda *x: db().execute(f"SELECT COUNT(*) FROM complaints WHERE status IN ({','.join('?' * len(x))})", x).fetchone()[0]
    sm = dict(
        Total=cnt(*STATUSES),
        Pending=cnt("Submitted", "Under Review", "Acknowledged", "Assigned"),
        **{"In Progress": cnt("In Progress")},
        Resolved=cnt("Resolved", "Closed"),
    )
    critical_alerts = db().execute(
        "SELECT id, title, area, dept, score, sla_due FROM complaints WHERE priority='CRITICAL' AND status NOT IN ('Resolved','Closed') ORDER BY score DESC LIMIT 5"
    ).fetchall()
    dups = db().execute("SELECT * FROM duplicate_links ORDER BY id DESC LIMIT 20").fetchall()
    anns = db().execute("SELECT * FROM announcements ORDER BY id DESC LIMIT 10").fetchall()
    ev_rows = db().execute("SELECT cid, COUNT(*) cnt FROM evidence_files GROUP BY cid").fetchall()
    ev_counts = {r["cid"]: r["cnt"] for r in ev_rows}
    categories = ["Complaint", "Safety hazard", "Request", "Suggestion"]
    esc_counts = {
        "L2": db().execute("SELECT COUNT(*) FROM complaints WHERE status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=2").fetchone()[0],
        "L3": db().execute("SELECT COUNT(*) FROM complaints WHERE status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=3").fetchone()[0],
        "L4": db().execute("SELECT COUNT(*) FROM complaints WHERE status NOT IN ('Resolved','Closed') AND COALESCE(escalation_level,2)=4").fetchone()[0],
    }
    return render_template(
        "admin.html",
        rows=rows, statuses=STATUSES, depts=dlist(), sm=sm, esc_counts=esc_counts,
        critical_alerts=critical_alerts, dups=dups, anns=anns, areas=list(AREAS),
        ev_counts=ev_counts, categories=categories,
    )


@app.post("/admin/dup/<int:did>/<decision>")
@admin_only
def dup_decision(did, decision):
    if decision in ("Confirmed", "Dismissed"):
        db().execute("UPDATE duplicate_links SET status=? WHERE id=?", (decision, did))
        db().commit()
        flash(f"Duplicate suggestion marked as {decision}.", "info")
    return redirect(url_for("admin"))


@app.route("/register", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def clogin():
    flash("No email or password login is required! Submit or track directly using your Complaint ID or Mobile Number.", "info")
    return redirect(url_for("track"))


@app.route("/logout")
def clogout():
    for k in ("uid", "uname", "umobile"):
        session.pop(k, None)
    return redirect(url_for("home"))


@app.route("/my")
def my():
    return redirect(url_for("track"))


@app.route("/admin/c/<cid>")
@admin_only
def admin_detail(cid):
    sync_escalations()
    c = db().execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    if not c:
        return redirect(url_for("admin"))
    h = db().execute("SELECT * FROM history WHERE cid=? ORDER BY ts", (cid,)).fetchall()
    ev = db().execute("SELECT * FROM evidence_files WHERE cid=?", (cid,)).fetchall()
    esc_events = db().execute("SELECT * FROM escalation_events WHERE cid=? ORDER BY id", (cid,)).fetchall()
    handoff_logs = db().execute("SELECT * FROM handoff_events WHERE source_cid=? OR target_cid=? ORDER BY id", (cid, cid)).fetchall()
    suggested_wf = detect_next_workflow_step(c)
    acc_logs = db().execute("SELECT * FROM accountability_logs WHERE cid=? ORDER BY id DESC", (cid,)).fetchall()
    dept_tasks = db().execute("SELECT * FROM department_tasks WHERE cid=? ORDER BY id", (cid,)).fetchall()
    kb_suggestions = suggest_resolution_knowledge(db(), c["description"] or "", dept=c["dept"] or "", limit=3)
    rc_label, rc_action = infer_root_cause(c["description"] or "", c["dept"] or "", c["sub"] or "")
    return render_template(
        "admin_detail.html",
        c=c, h=h, ev=ev, esc_events=esc_events, esc_roles=ESCALATION_ROLES,
        handoff_logs=handoff_logs, suggested_wf=suggested_wf,
        acc_logs=acc_logs, dept_tasks=dept_tasks, kb_suggestions=kb_suggestions,
        rc_label=rc_label, rc_action=rc_action,
        statuses=STATUSES, depts=dlist(), pris=list(SLA_H),
    )


@app.route("/admin/departments", methods=["GET", "POST"])
@admin_only
def departments():
    if request.method == "POST":
        f = request.form
        name = f.get("name", "").strip()
        if name:
            db().execute(
                """INSERT INTO departments(name,head,contact,active) VALUES(?,?,?,?)
                   ON CONFLICT(name) DO UPDATE SET head=excluded.head, contact=excluded.contact, active=excluded.active""",
                (name, f.get("head", ""), f.get("contact", ""), 1 if f.get("active", "1") == "1" else 0),
            )
            db().commit()
        return redirect(url_for("departments"))
    rows = db().execute("SELECT d.*, (SELECT COUNT(*) FROM complaints c WHERE c.dept=d.name) n FROM departments d ORDER BY name").fetchall()
    return render_template("departments.html", rows=rows)


@app.post("/admin/update/<cid>")
@admin_only
def update(cid):
    f = request.form
    c = db().execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    if not c:
        return redirect(url_for("admin"))
    st = f.get("status", c["status"])
    dept = f.get("dept", c["dept"])
    pri = f.get("priority", c["priority"])
    officer = f.get("officer", c["officer"] or "").strip()
    override_reason = f.get("override_reason", "").strip()
    extra_update = f.get("new_info", "").strip()

    if st not in STATUSES or dept not in dlist() or pri not in SLA_H:
        flash("Invalid status, department or priority.", "danger")
        return redirect(url_for("admin_detail", cid=cid))

    # Recalculate risk if new info is added, or record officer override reason if priority was manually changed
    new_score = c["score"]
    new_why = c["why"]
    if extra_update:
        recalc = evaluate_risk_and_priority(
            c["title"], f"{c['description']} {extra_update}", dept, c["score"], has_photo=bool(c["photo"])
        )
        new_score = recalc["score"]
        new_why = recalc["explanation"]
        if pri == c["priority"]:
            pri = recalc["priority"]

    if pri != c["priority"] and override_reason:
        new_why = f"{new_why} | Officer priority override ({c['priority']} -> {pri}): {override_reason}"

    due = (
        c["sla_due"]
        if pri == c["priority"]
        else (datetime.strptime(c["created"], "%Y-%m-%d %H:%M:%S") + timedelta(hours=SLA_H[pri])).strftime("%Y-%m-%d %H:%M:%S")
    )
    res = f.get("resolution", "").strip() or c["resolution"]
    rem_parts = []
    if f.get("remark"):
        rem_parts.append(f"[{now()}] {f['remark']}")
    if override_reason:
        rem_parts.append(f"[{now()}] Priority Override ({c['priority']}->{pri}): {override_reason}")
    rem = ("\n".join(rem_parts) + "\n") if rem_parts else ""

    cur_esc = int(c["escalation_level"] or 2)
    req_esc = f.get("escalation_level")
    new_esc = int(req_esc) if req_esc in ("2", "3", "4") else cur_esc
    sup_note = f.get("supervisor_note", "").strip()
    adm_act = f.get("admin_action", "").strip()

    after_photo_name = c["after_photo"] if "after_photo" in c.keys() else ""
    before_after_score = float(c["before_after_score"] or 0.0) if "before_after_score" in c.keys() else 0.0
    ver_summary = (c["verification_summary"] or "") if "verification_summary" in c.keys() else ""
    ver_status = (c["verification_status"] or "Pending") if "verification_status" in c.keys() else "Pending"

    after_file = request.files.get("after_photo")
    if after_file and after_file.filename:
        try:
            saved_after = save_evidence(after_file, cid=cid)
            if saved_after:
                after_photo_name = saved_after
                before_after_score, ver_summary = _compare_before_after_images(c["photo"] or "", after_photo_name)
                ver_status = "Awaiting Citizen Confirmation"
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("admin_detail", cid=cid))
    elif st in ("Resolved", "Closed") and not after_photo_name:
        ver_status = "Awaiting After-Repair Photo & Citizen Confirmation"
        ver_summary = "Marked resolved without an after-repair photograph yet. Please upload proof so citizens can verify."

    ai_resp = generate_ai_response(c["title"], c["description"], dept, pri, st, cid)
    db().execute(
        """UPDATE complaints
           SET status=?,dept=?,priority=?,score=?,why=?,sla_due=?,resolution=?,
               remarks=COALESCE(remarks,'')||?,officer=?,ai_reply_en=?,ai_reply_te=?,
               priority_override_reason=CASE WHEN ?!='' THEN ? ELSE priority_override_reason END,
               escalation_level=?, escalated=CASE WHEN ?>2 THEN 1 ELSE escalated END,
               supervisor_note=CASE WHEN ?!='' THEN ? ELSE supervisor_note END,
               admin_action=CASE WHEN ?!='' THEN ? ELSE admin_action END,
               after_photo=?, before_after_score=?, verification_summary=?, verification_status=?
           WHERE id=?""",
        (
            st, dept, pri, new_score, new_why, due, res, rem, officer, ai_resp["en"], ai_resp["te"],
            override_reason, override_reason, new_esc, new_esc, sup_note, sup_note, adm_act, adm_act,
            after_photo_name, before_after_score, ver_summary, ver_status, cid,
        ),
    )
    if new_esc != cur_esc or sup_note or adm_act:
        role_lbl = ESCALATION_ROLES.get(new_esc, f"Level {new_esc}")
        esc_msg = f"Authority level set to {role_lbl}."
        if sup_note:
            esc_msg += f" Supervisor review: {sup_note}."
        if adm_act:
            esc_msg += f" Admin action: {adm_act}."
        db().execute(
            "INSERT INTO escalation_events(cid, from_level, to_level, authority_role, reason, actor, created) VALUES(?,?,?,?,?,?,?)",
            (cid, cur_esc, new_esc, role_lbl, esc_msg, "Admin / Supervisor Console", now()),
        )
    note = f.get("public_note") or f"Status updated to {st}."
    if officer:
        note += f" Assigned officer: {officer}."
    if f.get("mark_fake") == "1":
        st = "Closed"
        note = f"Marked as invalid/fake report and closed. {note}"
    if res and st in ("Resolved", "Closed"):
        note += f" Resolution: {res}"
    log(cid, st, note, 1)
    record_accountability_event(
        db(), cid, f"Status -> {st}", officer or "Admin / Nodal Officer",
        note, evidence_ref=after_photo_name or (c["photo"] or ""),
    )
    notify(cid, f"{cid}: {note}")
    db().commit()

    # Cross-Department Auto-Forwarding:
    # Triggers if officer explicitly checks "forward_next_dept" OR automatically when resolving a multi-stage workflow (e.g., drain cleaning -> roadside garbage clearance)
    auto_forward_checked = f.get("forward_next_dept") == "1"
    wf_match = detect_next_workflow_step(c, f"{res or ''} {note}")
    forwarded_id = None
    if auto_forward_checked or (st in ("Resolved", "Closed") and wf_match and not c["forwarded_to_cid"]):
        target_d = f.get("next_dept") or (wf_match["next_dept"] if wf_match else "Sanitation & Waste")
        handoff_note = f.get("handoff_note", "").strip() or (wf_match["default_desc"] if wf_match else "Follow-up roadside cleanup required after primary department work.")
        forwarded_id = forward_to_next_department(
            cid,
            target_dept=target_d,
            followup_note=handoff_note,
            trigger_type="Officer / Auto Cross-Department Handoff",
        )

    if forwarded_id:
        flash(
            f"Complaint updated AND automatically forwarded to {f.get('next_dept') or (wf_match['next_dept'] if wf_match else 'Sanitation & Waste')} as {forwarded_id} for roadside/follow-up clearance!",
            "success",
        )
    else:
        flash("Complaint updated" + (" and the citizen was notified." if c["user_id"] else "."), "success")
    return redirect(url_for("admin_detail", cid=cid))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--hash":
        print(generate_password_hash(sys.argv[2]))
        sys.exit()
    try:
        from waitress import serve
        print("Serving JanaSeva on http://127.0.0.1:5000 (Waitress WSGI)")
        serve(app, host="127.0.0.1", port=5000)
    except ImportError:
        import logging
        import flask.cli
        flask.cli.show_server_banner = lambda *args, **kwargs: None
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        print("Serving JanaSeva on http://127.0.0.1:5000")
        app.run(host="127.0.0.1", port=5000, debug=False)


@app.errorhandler(500)
def handle_500(err):
    import traceback
    tb = traceback.format_exc()
    print("JanaSeva 500 error:", tb)
    try:
        flash("Something went wrong on the server. Please try again without an attachment or check your details.", "danger")
        return redirect(request.referrer or url_for("home"))
    except Exception:
        return "Internal Server Error — please retry.", 500


@app.errorhandler(404)
def handle_404(err):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error="Not found"), 404
    try:
        return redirect(url_for("home"))
    except Exception:
        return "Not Found", 404


# === V60 Serverless DB & Seed Bootstrap ===
def _serverless_db_status():
    db_url = (os.environ.get("DATABASE_URL") or os.environ.get("TURSO_DATABASE_URL") or "").strip()
    is_vercel = bool(os.environ.get("VERCEL"))
    engine = "sqlite-tmp" if is_vercel else "sqlite-local"
    if db_url.startswith(("postgres://", "postgresql://")):
        engine = "postgres-env"
    elif db_url.startswith(("libsql://", "https://")):
        engine = "libsql-env"
    return {
        "ok": True,
        "vercel": is_vercel,
        "engine": engine,
        "db_path": str(DB),
        "db_exists": DB.exists(),
        "dataset_exists": (ROOT / "data" / "grievances_dataset.csv").exists(),
        "model_exists": (ROOT / "models" / "grievance_router.pkl").exists(),
    }

@app.route("/api/health/serverless")
def api_health_serverless():
    try:
        conn = connect_db()
        cnt = conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
        return jsonify(**_serverless_db_status(), complaints_count=cnt)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc), **_serverless_db_status()), 200


# === V66 Persistence & Sequence Hardening ===
@app.route("/api/complaints/export")
def api_complaints_export():
    try:
        conn = connect_db()
        rows = [dict(r) for r in conn.execute("SELECT * FROM complaints ORDER BY created DESC LIMIT 200").fetchall()]
        return jsonify(ok=True, count=len(rows), complaints=rows)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 200
