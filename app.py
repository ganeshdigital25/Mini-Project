import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash
)
from werkzeug.security import generate_password_hash, check_password_hash


# ---------------------------------
# APPLICATION CONFIGURATION
# ---------------------------------

app = Flask(
    __name__,
    static_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"),
    static_url_path="/static"
)

app.secret_key = "campuscare_demo_secret_key_change_later"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "database.db")


# ---------------------------------
# DATABASE CONNECTION
# ---------------------------------

def get_db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


# ---------------------------------
# CREATE AND UPDATE DATABASE TABLES
# ---------------------------------

def create_tables():
    connection = get_db()
    cursor = connection.cursor()

    # Complaints table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS complaints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            category TEXT NOT NULL,
            subject TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT DEFAULT 'Pending',
            priority TEXT DEFAULT 'Medium',
            created_at TEXT
        )
    """)

    # Check old database and add missing columns
    cursor.execute("PRAGMA table_info(complaints)")
    columns = [column["name"] for column in cursor.fetchall()]

    if "priority" not in columns:
        cursor.execute("""
            ALTER TABLE complaints
            ADD COLUMN priority TEXT DEFAULT 'Medium'
        """)

    if "created_at" not in columns:
        cursor.execute("""
            ALTER TABLE complaints
            ADD COLUMN created_at TEXT
        """)

    # Students table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    connection.commit()
    connection.close()


create_tables()


# ---------------------------------
# LOGIN PROTECTION
# ---------------------------------

def student_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "student_email" not in session:
            flash("Please log in as a student first.", "error")
            return redirect(url_for("home"))

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            flash("Please log in as admin first.", "error")
            return redirect(url_for("home"))

        return function(*args, **kwargs)

    return wrapper


# ---------------------------------
# HOME PAGE
# ---------------------------------

@app.route("/")
def home():
    return render_template("index.html")


# ---------------------------------
# STUDENT REGISTRATION
# ---------------------------------

@app.route("/register", methods=["POST"])
def register():

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not name or not email or not password:
        flash("Please fill in all registration fields.", "error")
        return redirect(url_for("home"))

    if len(password) < 6:
        flash("Password must contain at least 6 characters.", "error")
        return redirect(url_for("home"))

    hashed_password = generate_password_hash(password)

    connection = get_db()

    try:
        connection.execute("""
            INSERT INTO students (name, email, password)
            VALUES (?, ?, ?)
        """, (name, email, hashed_password))

        connection.commit()

        flash("Registration successful! You can now log in.", "success")

    except sqlite3.IntegrityError:
        flash("This email is already registered.", "error")

    finally:
        connection.close()

    return redirect(url_for("home"))


# ---------------------------------
# STUDENT LOGIN
# ---------------------------------

@app.route("/student-login", methods=["POST"])
def student_login():

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    connection = get_db()

    student = connection.execute("""
        SELECT * FROM students
        WHERE email = ?
    """, (email,)).fetchone()

    connection.close()

    if student and check_password_hash(student["password"], password):

        session.clear()
        session["student_email"] = student["email"]

        flash("Student login successful!", "success")

        return redirect(url_for("student_dashboard"))

    flash("Invalid student email or password.", "error")
    return redirect(url_for("home"))


# ---------------------------------
# STUDENT DASHBOARD
# ---------------------------------

@app.route("/student-dashboard")
@student_required
def student_dashboard():

    connection = get_db()

    student = connection.execute("""
        SELECT id, name, email
        FROM students
        WHERE email = ?
    """, (session["student_email"],)).fetchone()

    complaints = connection.execute("""
        SELECT *
        FROM complaints
        WHERE LOWER(email) = ?
        ORDER BY id DESC
    """, (session["student_email"],)).fetchall()

    connection.close()

    if student is None:
        session.clear()
        flash("Student account not found. Please log in again.", "error")
        return redirect(url_for("home"))

    return render_template(
        "student_dashboard.html",
        student=student,
        complaints=complaints
    )


# ---------------------------------
# ADMIN LOGIN
# ---------------------------------

@app.route("/admin-login", methods=["POST"])
def admin_login():

    username = request.form.get("username", "")
    password = request.form.get("password", "")

    # Demo credentials
    if username == "admin" and password == "admin123":

        session.clear()
        session["admin"] = True

        flash("Admin login successful!", "success")

        return redirect(url_for("admin_dashboard"))

    flash("Invalid admin username or password.", "error")
    return redirect(url_for("home"))


# ---------------------------------
# ADMIN DASHBOARD
# ---------------------------------

@app.route("/admin")
@admin_required
def admin_dashboard():

    search = request.args.get("search", "").strip()

    connection = get_db()

    total = connection.execute("""
        SELECT COUNT(*) FROM complaints
    """).fetchone()[0]

    pending = connection.execute("""
        SELECT COUNT(*) FROM complaints
        WHERE status = 'Pending'
    """).fetchone()[0]

    in_progress = connection.execute("""
        SELECT COUNT(*) FROM complaints
        WHERE status = 'In Progress'
    """).fetchone()[0]

    resolved = connection.execute("""
        SELECT COUNT(*) FROM complaints
        WHERE status = 'Resolved'
    """).fetchone()[0]

    if search:
        complaints = connection.execute("""
            SELECT * FROM complaints
            WHERE CAST(id AS TEXT) LIKE ?
               OR name LIKE ?
               OR email LIKE ?
               OR subject LIKE ?
               OR category LIKE ?
            ORDER BY id DESC
        """, (
            f"%{search}%",
            f"%{search}%",
            f"%{search}%",
            f"%{search}%",
            f"%{search}%"
        )).fetchall()

    else:
        complaints = connection.execute("""
            SELECT * FROM complaints
            ORDER BY id DESC
        """).fetchall()

    connection.close()

    return render_template(
        "admin.html",
        total=total,
        pending=pending,
        in_progress=in_progress,
        resolved=resolved,
        complaints=complaints
    )


# ---------------------------------
# SUBMIT COMPLAINT
# ---------------------------------

@app.route("/submit", methods=["POST"])
def submit_complaint():

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    category = request.form.get("category", "").strip()
    subject = request.form.get("subject", "").strip()
    description = request.form.get("description", "").strip()
    priority = request.form.get("priority", "Medium")

    allowed_priorities = ["Low", "Medium", "High"]

    if not all([name, email, category, subject, description]):
        flash("Please fill in all complaint fields.", "error")
        return redirect(url_for("home"))

    if priority not in allowed_priorities:
        priority = "Medium"

    connection = get_db()

    cursor = connection.execute("""
        INSERT INTO complaints (
            name,
            email,
            category,
            subject,
            description,
            status,
            priority,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        name,
        email,
        category,
        subject,
        description,
        "Pending",
        priority,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    complaint_id = cursor.lastrowid

    connection.commit()
    connection.close()

    flash(
        f"Complaint submitted successfully! Your Complaint ID is {complaint_id}.",
        "success"
    )

    return redirect(url_for("home"))


# ---------------------------------
# CHECK COMPLAINT STATUS
# ---------------------------------

@app.route("/check-status", methods=["GET", "POST"])
def check_status():

    complaint = None
    error = None

    if request.method == "POST":

        complaint_id = request.form.get("complaint_id", "").strip()

        if not complaint_id.isdigit():
            error = "Please enter a valid Complaint ID."

        else:
            connection = get_db()

            complaint = connection.execute("""
                SELECT * FROM complaints
                WHERE id = ?
            """, (int(complaint_id),)).fetchone()

            connection.close()

            if complaint is None:
                error = "No complaint found with this ID."

    return render_template(
        "check_status.html",
        complaint=complaint,
        error=error
    )


# ---------------------------------
# UPDATE COMPLAINT STATUS
# ---------------------------------

@app.route("/update-status/<int:complaint_id>", methods=["POST"])
@admin_required
def update_status(complaint_id):

    status = request.form.get("status", "")

    allowed_statuses = [
        "Pending",
        "In Progress",
        "Resolved"
    ]

    if status not in allowed_statuses:
        flash("Invalid complaint status.", "error")
        return redirect(url_for("admin_dashboard"))

    connection = get_db()

    cursor = connection.execute("""
        UPDATE complaints
        SET status = ?
        WHERE id = ?
    """, (status, complaint_id))

    connection.commit()
    connection.close()

    if cursor.rowcount == 0:
        flash("Complaint not found.", "error")
    else:
        flash("Complaint status updated successfully!", "success")

    return redirect(url_for("admin_dashboard"))


# ---------------------------------
# LOGOUT
# ---------------------------------

@app.route("/logout")
def logout():

    session.clear()

    flash("You have been logged out.", "success")

    return redirect(url_for("home"))


# ---------------------------------
# RUN APPLICATION
# ---------------------------------

if __name__ == "__main__":
    app.run(debug=True)