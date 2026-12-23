import os
import sqlite3
import secrets
from datetime import datetime, date, time, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, abort

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-deployment")
DB = os.path.join(os.path.dirname(__file__), "queuesense.db")
ADMIN_PIN = os.environ.get("ADMIN_PIN", "1234")
SLOT_MINUTES = 10
DEFAULT_CONSULT_MINUTES = 10

DOCTORS = [
    ("General Physician", "General Medicine"),
    ("Cardiologist", "Heart Specialist"),
    ("Dermatologist", "Skin Specialist"),
    ("Pediatrician", "Child Specialist")
]

def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS doctors (
            name TEXT PRIMARY KEY, speciality TEXT NOT NULL,
            available INTEGER NOT NULL DEFAULT 1,
            start_time TEXT NOT NULL DEFAULT '09:00',
            end_time TEXT NOT NULL DEFAULT '17:00'
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token TEXT UNIQUE NOT NULL,
            patient_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            doctor TEXT NOT NULL,
            appointment_date TEXT NOT NULL,
            appointment_time TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Confirmed',
            queue_status TEXT NOT NULL DEFAULT 'Waiting',
            called_at TEXT,
            updated_at TEXT NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS status_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL
        )""")
        for name, speciality in DOCTORS:
            con.execute("""INSERT OR IGNORE INTO doctors
                (name, speciality, available, start_time, end_time)
                VALUES (?, ?, 1, '09:00', '17:00')""", (name, speciality))

def now_text():
    return datetime.now().isoformat(timespec="seconds")

def log_status(con, appointment_id, status, note=""):
    con.execute("""INSERT INTO status_history
        (appointment_id, status, note, created_at) VALUES (?, ?, ?, ?)""",
        (appointment_id, status, note, now_text()))

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

def slot_list(doctor, day):
    with connect() as con:
        d = con.execute("SELECT * FROM doctors WHERE name=?", (doctor,)).fetchone()
        if not d or not d["available"]:
            return []
        booked = set(r["appointment_time"] for r in con.execute("""
            SELECT appointment_time FROM appointments
            WHERE doctor=? AND appointment_date=?
              AND status NOT IN ('Cancelled')
        """, (doctor, day)).fetchall())
    start = datetime.strptime(d["start_time"], "%H:%M")
    end = datetime.strptime(d["end_time"], "%H:%M")
    current = datetime.combine(date.today(), datetime.now().time())
    result = []
    cursor = start
    while cursor + timedelta(minutes=SLOT_MINUTES) <= end:
        value = cursor.strftime("%H:%M")
        slot_dt = datetime.combine(date.fromisoformat(day), cursor.time())
        if value not in booked and slot_dt > datetime.now():
            result.append(value)
        cursor += timedelta(minutes=SLOT_MINUTES)
    return result

def doctor_queue(doctor, appointment_date):
    with connect() as con:
        rows = con.execute("""
            SELECT * FROM appointments
            WHERE doctor=? AND appointment_date=?
              AND status!='Cancelled'
            ORDER BY appointment_time, id
        """, (doctor, appointment_date)).fetchall()
    return rows

def estimate_for(patient):
    rows = doctor_queue(patient["doctor"], patient["appointment_date"])
    active_or_ahead = 0
    for row in rows:
        if row["id"] == patient["id"]:
            break
        if row["queue_status"] not in ("Completed", "Skipped", "Cancelled"):
            active_or_ahead += 1
    with connect() as con:
        doctor = con.execute("SELECT * FROM doctors WHERE name=?", (patient["doctor"],)).fetchone()
    # Estimate is an approximate queue estimate, not a guaranteed consultation time.
    minutes = active_or_ahead * DEFAULT_CONSULT_MINUTES
    return active_or_ahead, minutes

@app.route("/")
def home():
    with connect() as con:
        doctors = con.execute("SELECT * FROM doctors ORDER BY name").fetchall()
    return render_template("home.html", doctors=doctors, today=date.today().isoformat())

@app.route("/slots")
def slots():
    doctor = request.args.get("doctor", "")
    day = request.args.get("date", "")
    try:
        date.fromisoformat(day)
    except ValueError:
        return jsonify({"slots": []})
    with connect() as con:
        d = con.execute("SELECT available FROM doctors WHERE name=?", (doctor,)).fetchone()
    if not d or not d["available"]:
        return jsonify({"slots": [], "message": "Doctor is unavailable on this date."})
    return jsonify({"slots": slot_list(doctor, day)})

@app.route("/book", methods=["GET", "POST"])
def book():
    with connect() as con:
        doctors = con.execute("SELECT * FROM doctors ORDER BY name").fetchall()
    if request.method == "POST":
        name = request.form.get("patient_name", "").strip()
        phone = request.form.get("phone", "").strip()
        doctor = request.form.get("doctor", "")
        day = request.form.get("appointment_date", "")
        slot = request.form.get("appointment_time", "")
        if not name or not phone.isdigit() or len(phone) != 10:
            flash("Enter patient name and a valid 10-digit mobile number.", "error")
            return redirect(url_for("book"))
        try:
            selected = date.fromisoformat(day)
            datetime.strptime(slot, "%H:%M")
        except ValueError:
            flash("Choose a valid appointment date and time.", "error")
            return redirect(url_for("book"))
        if selected < date.today():
            flash("Past dates cannot be booked.", "error")
            return redirect(url_for("book"))
        if slot not in slot_list(doctor, day):
            flash("This slot is no longer available. Please choose another slot.", "error")
            return redirect(url_for("book"))
        token = "QS" + secrets.token_hex(3).upper()
        with connect() as con:
            try:
                cur = con.execute("""INSERT INTO appointments
                    (token, patient_name, phone, doctor, appointment_date,
                     appointment_time, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (token, name, phone, doctor, day, slot, now_text(), now_text()))
                log_status(con, cur.lastrowid, "Confirmed", "Appointment booked")
            except sqlite3.IntegrityError:
                flash("Booking conflict. Please select another slot.", "error")
                return redirect(url_for("book"))
        # SMS is intentionally not faked. Configure a provider before sending real SMS.
        return redirect(url_for("track", token=token))
    return render_template("book.html", doctors=doctors, today=date.today().isoformat())

@app.route("/track/<token>")
def track(token):
    with connect() as con:
        patient = con.execute("SELECT * FROM appointments WHERE token=?", (token.upper(),)).fetchone()
    if not patient:
        abort(404)
    ahead, wait = estimate_for(patient)
    return render_template("track.html", patient=patient, ahead=ahead, wait=wait)

@app.route("/api/track/<token>")
def api_track(token):
    with connect() as con:
        patient = con.execute("SELECT * FROM appointments WHERE token=?", (token.upper(),)).fetchone()
        if not patient:
            return jsonify({"found": False}), 404
        history = con.execute("""SELECT status, note, created_at FROM status_history
            WHERE appointment_id=? ORDER BY id""", (patient["id"],)).fetchall()
    ahead, wait = estimate_for(patient)
    return jsonify({
        "found": True, "token": patient["token"], "patient_name": patient["patient_name"],
        "doctor": patient["doctor"], "appointment_date": patient["appointment_date"],
        "appointment_time": patient["appointment_time"], "status": patient["status"],
        "queue_status": patient["queue_status"], "patients_ahead": ahead,
        "estimated_wait": wait, "updated_at": patient["updated_at"],
        "history": [dict(x) for x in history]
    })

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("pin") == ADMIN_PIN:
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("Incorrect admin PIN.", "error")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin():
    with connect() as con:
        doctors = con.execute("SELECT * FROM doctors ORDER BY name").fetchall()
        patients = con.execute("""SELECT * FROM appointments
            WHERE appointment_date=? ORDER BY doctor, appointment_time""",
            (date.today().isoformat(),)).fetchall()
    return render_template("admin.html", doctors=doctors, patients=patients,
                           today=date.today().isoformat())

@app.route("/admin/doctor", methods=["POST"])
@admin_required
def update_doctor():
    name = request.form.get("doctor")
    available = 1 if request.form.get("available") == "1" else 0
    start = request.form.get("start_time", "09:00")
    end = request.form.get("end_time", "17:00")
    try:
        if datetime.strptime(start, "%H:%M") >= datetime.strptime(end, "%H:%M"):
            raise ValueError()
    except ValueError:
        flash("Invalid doctor working hours.", "error")
        return redirect(url_for("admin"))
    with connect() as con:
        con.execute("""UPDATE doctors SET available=?, start_time=?, end_time=?
            WHERE name=?""", (available, start, end, name))
    flash("Doctor schedule updated.", "success")
    return redirect(url_for("admin"))

@app.route("/admin/action", methods=["POST"])
@admin_required
def admin_action():
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    patient_id = data.get("id")
    allowed = {
        "call": "Called", "serving": "Serving", "complete": "Completed",
        "skip": "Skipped", "rejoin": "Waiting", "cancel": "Cancelled"
    }
    if action not in allowed:
        return jsonify({"ok": False, "error": "Invalid action"}), 400
    with connect() as con:
        patient = con.execute("SELECT * FROM appointments WHERE id=?", (patient_id,)).fetchone()
        if not patient:
            return jsonify({"ok": False, "error": "Appointment not found"}), 404
        new_status = allowed[action]
        if action == "serving" and patient["queue_status"] != "Called":
            return jsonify({"ok": False, "error": "Call the patient first."}), 400
        if action == "call" and patient["queue_status"] not in ("Waiting", "Skipped"):
            return jsonify({"ok": False, "error": "Only waiting/skipped patients can be called."}), 400
        con.execute("""UPDATE appointments SET queue_status=?, called_at=?,
            updated_at=? WHERE id=?""",
            (new_status, now_text() if action == "call" else patient["called_at"],
             now_text(), patient_id))
        log_status(con, patient_id, new_status, "Admin updated queue status")
    return jsonify({"ok": True, "status": new_status})

@app.route("/admin/correct", methods=["POST"])
@admin_required
def correct_status():
    # Admin-only correction prevents a mistaken Complete/Skip action from being permanent.
    patient_id = request.form.get("id")
    status = request.form.get("status")
    valid = ("Waiting", "Called", "Serving", "Completed", "Skipped")
    if status not in valid:
        flash("Invalid correction status.", "error")
        return redirect(url_for("admin"))
    with connect() as con:
        patient = con.execute("SELECT id FROM appointments WHERE id=?", (patient_id,)).fetchone()
        if patient:
            con.execute("UPDATE appointments SET queue_status=?, updated_at=? WHERE id=?",
                        (status, now_text(), patient_id))
            log_status(con, patient_id, status, "Admin correction")
    flash("Queue status corrected.", "success")
    return redirect(url_for("admin"))

@app.route("/qr")
def qr():
    return render_template("qr.html")

@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
