from flask import Flask, render_template, request, redirect, session
import mysql.connector
import bcrypt

app = Flask(__name__)
app.secret_key = "HOSTEL_SECRET_KEY"

# ---------- DATABASE CONNECTION ----------
db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="1234",   # CHANGE THIS
    database="hostel"
)
cursor = db.cursor(dictionary=True)

# ---------- LOGIN ----------
@app.route("/", methods=["GET", "POST"])
def login():
    try:
        if request.method == "POST":
            role = request.form["role"]
            uid = request.form["id"]
            pwd = request.form["password"].encode()

            cursor.execute(
                "SELECT * FROM users WHERE id=%s AND role=%s",
                (uid, role)
            )
            user = cursor.fetchone()

            if not user:
                return render_template("login.html", error="User not found")

            stored_pwd = user["password"]

            # bcrypt safety check
            if not stored_pwd or not stored_pwd.startswith("$2"):
                return render_template(
                    "login.html",
                    error="Invalid password format in database"
                )

            if bcrypt.checkpw(pwd, stored_pwd.encode()):
                session["user"] = uid
                session["role"] = role
                return redirect("/admin") if role == "admin" else redirect("/student")

            return render_template("login.html", error="Wrong password")

        return render_template("login.html")

    except Exception as e:
        return render_template(
            "login.html",
            error="Server error. Check database or credentials."
        )

# ---------- LOGOUT ----------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ---------- ADMIN DASHBOARD ----------
@app.route("/admin")
def admin():
    if session.get("role") != "admin":
        return redirect("/")

    # Aggregate Functions
    cursor.execute("SELECT COUNT(*) AS total_students FROM users WHERE role='student'")
    total_students = cursor.fetchone()["total_students"]

    cursor.execute("SELECT COUNT(*) AS total_rooms FROM rooms")
    total_rooms = cursor.fetchone()["total_rooms"]

    cursor.execute("SELECT AVG(hostel_due + mess_due) AS avg_fee FROM fees")
    avg_fee = cursor.fetchone()["avg_fee"]

    cursor.execute("SELECT MAX(hostel_due + mess_due) AS max_fee FROM fees")
    max_fee = cursor.fetchone()["max_fee"]

    # Existing Dashboard Stats
    cursor.execute("SELECT SUM(occupied_beds) AS occ FROM rooms")
    occ = cursor.fetchone()["occ"] or 0

    cursor.execute("SELECT COUNT(*) AS cnt FROM complaints WHERE read_status='Unread'")
    pcomp = cursor.fetchone()["cnt"]

    cursor.execute("SELECT COUNT(*) AS cnt FROM allocation")
    apps = cursor.fetchone()["cnt"]

    cursor.execute("SELECT hostel_due, mess_due FROM fees WHERE status='Pending'")
    dues = cursor.fetchall()
    due_amt = sum(d["hostel_due"] + d["mess_due"] for d in dues)

    cursor.execute("SELECT * FROM notices ORDER BY date DESC LIMIT 3")
    notes = cursor.fetchall()

    return render_template(
        "admin_dashboard.html",
        occ=occ, pcomp=pcomp, apps=apps, due=due_amt, notices=notes,
        total_students=total_students,
        total_rooms=total_rooms,
        avg_fee=avg_fee,
        max_fee=max_fee
    )


# ---------- ALLOCATE STUDENT ----------
@app.route("/allocate", methods=["GET", "POST"])
def allocate():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        sid = request.form["reg"]
        name = request.form["name"]
        room = request.form["room"]
        bed = request.form.get("bed")
        mess = request.form["mess"]
        email = request.form["email"]
        phone = request.form["phone"]
        raw_password = request.form["password"]

        hashed_pwd = bcrypt.hashpw(
            raw_password.encode(),
            bcrypt.gensalt()
        ).decode()

        cursor.execute(
            "INSERT INTO users (id, role, password, email) VALUES (%s,'student',%s,%s)",
            (sid, hashed_pwd, email)
        )

        cursor.execute(
            """INSERT INTO allocation
               (student_id, student_name, room_no, bed_no, mess, email, phone)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (sid, name, room, bed, mess, email, phone)
        )

        cursor.execute(
            "UPDATE rooms SET occupied_beds = occupied_beds + 1 WHERE room_no=%s",
            (room,)
        )

        hostel_fee = 6000
        mess_fee = 2500 if mess == "Yes" else 0

        cursor.execute(
            """INSERT INTO fees
               (student_id, hostel_due, mess_due, status)
               VALUES (%s,%s,%s,'Pending')""",
            (sid, hostel_fee, mess_fee)
        )

        db.commit()
        return redirect("/admin")

    cursor.execute(
        "SELECT * FROM rooms WHERE sharing='Single' OR occupied_beds < 2"
    )
    rooms = cursor.fetchall()
    return render_template("allocate.html", rooms=rooms)

# ---------- ROOM MANAGEMENT ----------
@app.route("/rooms", methods=["GET", "POST"])
def rooms():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        if "add" in request.form:
            cursor.execute(
                "INSERT INTO rooms (room_no, type, sharing) VALUES (%s,%s,%s)",
                (request.form["room"], request.form["type"], request.form["share"])
            )
        elif "del" in request.form:
            cursor.execute(
                "DELETE FROM rooms WHERE room_no=%s",
                (request.form["room"],)
            )
        db.commit()

    cursor.execute("SELECT * FROM rooms")
    return render_template("rooms.html", rooms=cursor.fetchall())
# ---------- Join Query Report ----------
@app.route("/join_report")
def join_report():
    if session.get("role") != "admin":
        return redirect("/")

    cursor.execute("""
        SELECT a.student_name, r.room_no, r.type, f.hostel_due, f.mess_due
        FROM allocation a
        JOIN rooms r ON a.room_no = r.room_no
        JOIN fees f ON a.student_id = f.student_id
    """)
    data = cursor.fetchall()
    return render_template("join_report.html", data=data)

# ---------- VIEW BASED REPORT ----------
@app.route("/view_report")
def view_report():
    if session.get("role") != "admin":
        return redirect("/")

    cursor.execute("SELECT * FROM student_full_info")  # MySQL VIEW
    data = cursor.fetchall()
    return render_template("view_report.html", data=data)

# ---------- TRIGGER DEMO DELETE ----------
@app.route("/delete_student", methods=["POST"])
def delete_student():
    if session.get("role") != "admin":
        return redirect("/")

    sid = request.form["sid"]
    cursor.execute("DELETE FROM users WHERE id=%s", (sid,))
    db.commit()
    return redirect("/admin")

# ---------- FEE MANAGEMENT ----------
@app.route("/fees")
def fees():
    if session.get("role") != "admin":
        return redirect("/")

    cursor.execute("SELECT * FROM fees WHERE status='Pending'")
    return render_template("fees.html", students=cursor.fetchall())

# ---------- COMPLAINTS ----------
@app.route("/complaints", methods=["GET", "POST"])
def complaints():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        if "reply" in request.form:
            cursor.execute(
                "UPDATE complaints SET reply=%s, read_status='Read' WHERE comp_id=%s",
                (request.form["reply"], request.form["cid"])
            )
        elif "read" in request.form:
            cursor.execute(
                "UPDATE complaints SET read_status='Read' WHERE comp_id=%s",
                (request.form["cid"],)
            )
        db.commit()

    cursor.execute("SELECT * FROM complaints")
    return render_template("complaints.html", complaints=cursor.fetchall())

# ---------- NOTICES ----------
@app.route("/notices", methods=["GET", "POST"])
def notices():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        cursor.execute(
            "INSERT INTO notices (notice) VALUES (%s)",
            (request.form["n"],)
        )
        db.commit()
        return redirect("/admin")

    return render_template("notices.html")

# ---------- ATTENDANCE ----------
@app.route("/attendance", methods=["GET", "POST"])
def attendance():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        cursor.execute(
            "INSERT INTO attendance (student_id, date, status) VALUES (%s,%s,%s)",
            (request.form["id"], request.form["date"], request.form["status"])
        )
        db.commit()

    cursor.execute("SELECT * FROM attendance")
    return render_template("attendance.html", records=cursor.fetchall())

# ---------- LEAVE (ADMIN) ----------
@app.route("/leave_admin", methods=["GET", "POST"])
def leave_admin():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        cursor.execute(
            "UPDATE leave_requests SET status=%s WHERE leave_id=%s",
            (request.form["status"], request.form["lid"])
        )
        db.commit()

    cursor.execute("SELECT * FROM leave_requests")
    return render_template("leave_admin.html", leaves=cursor.fetchall())

# ---------- STUDENT DASHBOARD ----------
@app.route("/student")
def student():
    if session.get("role") != "student":
        return redirect("/")

    sid = session["user"]

    cursor.execute(
        """SELECT r.* FROM rooms r
           JOIN allocation a ON r.room_no=a.room_no
           WHERE a.student_id=%s""",
        (sid,)
    )
    room = cursor.fetchone()

    cursor.execute("SELECT * FROM fees WHERE student_id=%s", (sid,))
    fee = cursor.fetchone()

    cursor.execute("SELECT * FROM notices ORDER BY date DESC LIMIT 3")
    notes = cursor.fetchall()

    return render_template(
        "student_dashboard.html",
        room=room, fee=fee, notices=notes
    )

# ---------- STUDENT ACTIONS ----------
@app.route("/pay_fee")
def pay_fee():
    if session.get("role") != "student":
        return redirect("/")
    return render_template("pay_fee.html", hostel=6000, mess=2500, total=8500)

@app.route("/grievance", methods=["GET", "POST"])
def grievance():
    if session.get("role") != "student":
        return redirect("/")

    if request.method == "POST":
        cursor.execute(
            "INSERT INTO complaints (student_id, complaint) VALUES (%s,%s)",
            (session["user"], request.form["g"])
        )
        db.commit()
        return redirect("/student")

    return render_template("grievance.html")

@app.route("/attendance_view")
def attendance_view():
    if session.get("role") != "student":
        return redirect("/")

    cursor.execute(
        "SELECT * FROM attendance WHERE student_id=%s ORDER BY date DESC",
        (session["user"],)
    )
    return render_template("attendance_view.html", records=cursor.fetchall())

@app.route("/leave_student", methods=["GET", "POST"])
def leave_student():
    if session.get("role") != "student":
        return redirect("/")

    if request.method == "POST":
        cursor.execute(
            "INSERT INTO leave_requests (student_id, request) VALUES (%s,%s)",
            (session["user"], request.form["l"])
        )
        db.commit()
        return redirect("/student")

    return render_template("leave_student.html")

# ---------- RUN ----------
if __name__ == "__main__":
    app.run(debug=True)
