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
from src.kaggle_loader import load_civic_dataset
from src.generate_data import WARDS
from src.preprocess import mask_pii, normalize_text

for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if (ROOT / ".env").exists() else []:
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

app = Flask(__name__, static_folder="public", static_url_path="/static")

class VercelPathFixMiddleware:
    """Ensure Vercel rewrites to /api/index.py or /app.py preserve the original Flask route path."""
    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path in ("/api/index", "/api/index.py", "/app", "/app.py", "/index", "/index.py"):
            orig = (
                environ.get("HTTP_X_INVOKE_PATH")
                or environ.get("HTTP_X_MATCHED_PATH")
                or environ.get("RAW_URI", "").split("?")[0]
                or "/"
            )
            if orig in ("", "/api/index", "/api/index.py", "/app", "/app.py", "/index", "/index.py"):
                orig = "/"
            environ["PATH_INFO"] = orig
        return self.wsgi_app(environ, start_response)

app.wsgi_app = VercelPathFixMiddleware(app.wsgi_app)
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(24)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
WRITABLE_ROOT = Path("/tmp") if os.environ.get("VERCEL") else ROOT
DB_ENV = (os.environ.get("DATABASE_URL") or "").strip()
if DB_ENV.startswith("sqlite:///"):
    DB = Path(DB_ENV.replace("sqlite:///", "", 1))
elif DB_ENV.endswith(".db") or DB_ENV.endswith(".sqlite") or DB_ENV.endswith(".sqlite3"):
    DB = Path(DB_ENV)
else:
    DB = WRITABLE_ROOT / "janaseva.db"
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
        if model_file.exists():
            r = GrievanceRouter.load(str(model_file))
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


def connect_db():
    conn = sqlite3.connect(DB, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    except Exception:
        pass
    return conn


def db():
    if "db" not in g:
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
    ):
        if col not in cols:
            c.execute(f"ALTER TABLE complaints ADD COLUMN {col} {t}")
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
        df, _ = load_civic_dataset(str(csv_path))
        df = df.head(40)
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
    c.commit()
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
    row = db().execute("SELECT id FROM complaints WHERE id LIKE ? ORDER BY id DESC LIMIT 1", (prefix + "%",)).fetchone()
    seq = 1
    if row and row["id"]:
        tail = row["id"].replace(prefix, "")
        if tail.isdigit():
            seq = int(tail) + 1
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


def overdue_sql():
    return "status NOT IN ('Resolved','Closed') AND sla_due < datetime('now','localtime')"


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
    f.save(WRITABLE_ROOT / "uploads" / name)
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
    p = ROOT / "public" / "logo.png"
    if not p.exists():
        p = ROOT / "static" / "logo.png"
    resp = send_from_directory(p.parent, p.name)
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


@app.route("/favicon.png")
def serve_favicon():
    p = ROOT / "public" / "favicon.png"
    if not p.exists():
        p = ROOT / "static" / "favicon.png"
    resp = send_from_directory(p.parent, p.name)
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


@app.route("/style.css")
def serve_style():
    p = ROOT / "public" / "style.css"
    if not p.exists():
        p = ROOT / "static" / "style.css"
    resp = send_from_directory(p.parent, p.name)
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


@app.route("/app.js")
def serve_app_js():
    p = ROOT / "public" / "app.js"
    if not p.exists():
        p = ROOT / "static" / "app.js"
    resp = send_from_directory(p.parent, p.name)
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


@app.route("/lang.js")
def serve_lang_js():
    p = ROOT / "public" / "lang.js"
    if not p.exists():
        p = ROOT / "static" / "lang.js"
    resp = send_from_directory(p.parent, p.name)
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp

@app.get("/api/sla-summary")
def api_sla_summary():
    q = lambda w: db().execute(f"SELECT COUNT(*) FROM complaints WHERE {w}").fetchone()[0]
    return jsonify(
        total=q("1"),
        pending=q("status NOT IN ('Resolved','Closed')"),
        in_progress=q("status='In Progress'"),
        resolved=q("status IN ('Resolved','Closed')"),
        critical_open=q("priority='CRITICAL' AND status NOT IN ('Resolved','Closed')"),
        overdue=q(overdue_sql()),
        repeat_flagged=q("fake_flag=1"),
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


@app.route("/submit", methods=["GET", "POST"])
def submit():
    if request.method == "GET":
        return render_template("submit.html", areas=list(AREAS), depts=dlist(), emergency=EMERGENCY)
    f = request.form
    desc = f.get("description", "").strip()
    title = f.get("title", "").strip()
    area = f.get("area", "")
    if len(desc) < 10 or area not in AREAS:
        flash("Please choose an area and describe the issue (at least 10 characters).", "danger")
        return redirect(url_for("submit"))

    lang_check = detect_inappropriate_language(f"{title} {desc}")
    if lang_check["flagged"]:
        return render_template(
            "submit.html",
            areas=list(AREAS),
            depts=dlist(),
            emergency=EMERGENCY,
            profanity_warning=lang_check,
            prefill=dict(f),
        )

    cid = next_complaint_id()
    try:
        photo = save_evidence(request.files.get("photo"), cid=cid)
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("submit"))

    r = classify((title + ". " if title else "") + desc, area)
    dept = f.get("dept") if f.get("dept") in dlist() else r["department"]

    d = find_dup(desc, area)
    master = d[0] if d else cid
    affected_cnt = 1
    if d:
        affected_cnt = db().execute("SELECT COUNT(*) FROM complaints WHERE master_id=?", (master,)).fetchone()[0] + 1
        db().execute(
            "INSERT INTO duplicate_links(master_id,duplicate_cid,similarity,status,created) VALUES(?,?,?,'Suggested',?)",
            (master, cid, round(d[2], 3), now()),
        )

    danger_words = ("live wire", "electric wire", "sparking", "shock", "fire", "gas leak", "manhole", "open manhole", "flood", "drowning", "accident", "bleeding", "unconscious", "collapse", "dengue", "contaminated", "కరెంట్ తీగ", "షాక్", "మంటలు", "ప్రమాదం")
    is_emerg = (f.get("emergency_flag") == "1") or any(w in f"{title} {desc}".lower() for w in danger_words)
    risk = evaluate_risk_and_priority(
        title=title,
        description=desc,
        dept=dept,
        base_ml_score=r["urgency_score"],
        has_photo=bool(photo),
        affected_count=affected_cnt,
        emergency_flag=is_emerg,
    )
    pri = risk["priority"]
    score = risk["score"]
    why = risk["explanation"]
    due = (datetime.now() + timedelta(hours=SLA_H[pri])).strftime("%Y-%m-%d %H:%M:%S")

    dept_row = db().execute("SELECT head FROM departments WHERE name=?", (dept,)).fetchone()
    assigned_officer = (dept_row["head"] if dept_row and dept_row["head"] else "Duty Nodal Officer")

    ack = build_bilingual_acknowledgement(cid, dept, pri, due)
    ai_resp = generate_ai_response(title, desc, dept, pri, "Submitted", cid)
    escalated_flag = 1 if pri == "CRITICAL" else 0
    fake_flag, fake_note = check_repeat_mobile_flag(f.get("mobile", ""))
    if fake_note:
        why = f"{why} | {fake_note}"

    db().execute(
        """INSERT INTO complaints(
            id,created,name,mobile,district,area,title,description,category,ai_dept,dept,sub,
            priority,score,why,sla_due,status,master_id,lang,photo,phrases,remarks,
            user_id,ai_reply_en,ai_reply_te,emergency_flag,officer,escalated,fake_flag
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?,?,?,?,?,?,?)""",
        (
            cid, now(), f.get("name", ""), f.get("mobile", ""), f.get("district", "Kurnool"), area, title, desc,
            f.get("category", "Complaint"), r["department"], dept, r["sub_category"], pri, score, why, due,
            "Submitted", master, f.get("lang", "en"), photo, ", ".join(r["key_phrases"]), session.get("uid"),
            ack["en"], ack["te"], 1 if is_emerg else 0, assigned_officer, escalated_flag, fake_flag,
        ),
    )
    log_msg = f"Complaint registered ({pri} risk, score {score}/100) and routed to {dept} ({assigned_officer})."
    if d:
        log_msg += f" Grouped under Master Incident {master} ({affected_cnt} affected reports; individual ID preserved)."
    if escalated_flag:
        log_msg += " Immediate CRITICAL administrator alert triggered."
    log(cid, "Submitted", log_msg)
    db().commit()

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


@app.route("/receipt/<cid>")
def receipt(cid):
    c = db().execute("SELECT * FROM complaints WHERE id=?", (cid.strip().upper(),)).fetchone()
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
        if cid_post and action_type == "reopen":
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

    cid = request.args.get("id", "").strip().upper()
    c = h = master_row = None
    affected_count = 0
    if cid:
        c = db().execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
        if c:
            h = db().execute("SELECT ts,status,note FROM history WHERE cid=? AND public=1 ORDER BY ts", (cid,)).fetchall()
            master_row = db().execute("SELECT * FROM complaints WHERE id=?", (c["master_id"],)).fetchone()
            affected_count = db().execute("SELECT COUNT(*) n FROM complaints WHERE master_id=?", (c["master_id"],)).fetchone()["n"]
    od = bool(c and c["status"] not in ("Resolved", "Closed") and c["sla_due"] < now())
    steps = (
        build_stepwise_tracking_stages(
            c["status"], c["dept"], c["officer"] or "Duty Nodal Officer", c["sla_due"], c["master_id"], affected_count
        )
        if c
        else []
    )
    return render_template(
        "track.html",
        c=c, h=h, cid=cid, master=affected_count, master_row=master_row,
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
        ph = os.environ.get("ADMIN_PASSWORD_HASH", "")
        if ph and request.form.get("user") == os.environ.get("ADMIN_USER", "admin") and check_password_hash(ph, request.form.get("password", "")):
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("Invalid credentials, or ADMIN_PASSWORD_HASH is not set in .env.", "danger")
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

    # Auto-escalate overdue complaints & prevent low-risk complaints from aging indefinitely (> 5 days -> bump to MEDIUM)
    db().execute(f"UPDATE complaints SET escalated=1 WHERE {overdue_sql()}")
    stale_cutoff = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
    db().execute(
        "UPDATE complaints SET priority='MEDIUM', escalated=1 WHERE priority='LOW' AND status NOT IN ('Resolved','Closed') AND created < ?",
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
    return render_template(
        "admin.html",
        rows=rows, statuses=STATUSES, depts=dlist(), sm=sm,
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
def register():
    if request.method == "POST":
        f = request.form
        email = f.get("email", "").strip().lower()
        if "@" not in email or len(f.get("password", "")) < 6 or not f.get("name", "").strip():
            flash("Enter your name, a valid email and a password of at least 6 characters.", "danger")
        elif db().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            flash("That email is already registered. Please log in.", "warning")
        else:
            cur = db().execute(
                "INSERT INTO users(name,email,mobile,pw,created) VALUES(?,?,?,?,?)",
                (f["name"].strip(), email, f.get("mobile", ""), generate_password_hash(f["password"]), now()),
            )
            db().commit()
            session.update(uid=cur.lastrowid, uname=f["name"].strip(), umobile=f.get("mobile", ""))
            return redirect(url_for("my"))
    return render_template("citizen_auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def clogin():
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE email=?", (request.form.get("email", "").strip().lower(),)).fetchone()
        if u and check_password_hash(u["pw"], request.form.get("password", "")):
            session.update(uid=u["id"], uname=u["name"], umobile=u["mobile"])
            return redirect(url_for("my"))
        flash("Wrong email or password.", "danger")
    return render_template("citizen_auth.html", mode="login")


@app.route("/logout")
def clogout():
    for k in ("uid", "uname", "umobile"):
        session.pop(k, None)
    return redirect(url_for("home"))


@app.route("/my")
@citizen_only
def my():
    uid = session["uid"]
    rows = db().execute(f"SELECT * FROM complaints WHERE user_id=? ORDER BY {PRIORITY_ORDER_SQL}, created DESC", (uid,)).fetchall()
    notes = db().execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 20", (uid,)).fetchall()
    db().execute("UPDATE notifications SET seen=1 WHERE user_id=?", (uid,))
    db().commit()
    st = lambda *s: sum(r["status"] in s for r in rows)
    stats = dict(
        Total=len(rows),
        Pending=st("Submitted", "Under Review", "Acknowledged", "Assigned"),
        **{"In Progress": st("In Progress")},
        Resolved=st("Resolved", "Closed"),
    )
    prog = {r["id"]: round(100 * STATUSES.index(r["status"]) / (len(STATUSES) - 1)) for r in rows}
    return render_template("my.html", rows=rows, notes=notes, stats=stats, prog=prog)


@app.route("/admin/c/<cid>")
@admin_only
def admin_detail(cid):
    c = db().execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    if not c:
        return redirect(url_for("admin"))
    h = db().execute("SELECT * FROM history WHERE cid=? ORDER BY ts", (cid,)).fetchall()
    ev = db().execute("SELECT * FROM evidence_files WHERE cid=?", (cid,)).fetchall()
    return render_template("admin_detail.html", c=c, h=h, ev=ev, statuses=STATUSES, depts=dlist(), pris=list(SLA_H))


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

    ai_resp = generate_ai_response(c["title"], c["description"], dept, pri, st, cid)
    db().execute(
        """UPDATE complaints
           SET status=?,dept=?,priority=?,score=?,why=?,sla_due=?,resolution=?,
               remarks=COALESCE(remarks,'')||?,officer=?,ai_reply_en=?,ai_reply_te=?,
               priority_override_reason=CASE WHEN ?!='' THEN ? ELSE priority_override_reason END
           WHERE id=?""",
        (st, dept, pri, new_score, new_why, due, res, rem, officer, ai_resp["en"], ai_resp["te"], override_reason, override_reason, cid),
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
    notify(cid, f"{cid}: {note}")
    db().commit()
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
        import flask.cli
        flask.cli.show_server_banner = lambda *args, **kwargs: None
        print("Serving JanaSeva on http://127.0.0.1:5000")
        app.run(host="127.0.0.1", port=5000, debug=False)
