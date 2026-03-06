import os
import csv
import subprocess
from flask import (
    Flask, render_template, send_from_directory,
    redirect, url_for, jsonify, request, abort
)
from werkzeug.utils import secure_filename

# ----------------- CONFIG -----------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_FOLDER = os.path.join(BASE_DIR, "Images")
ATTENDANCE_FILE = os.path.join(BASE_DIR, "Attendance.csv")
STUDENTS_FILE = os.path.join(BASE_DIR, "students.csv")
SUBJECTS_FILE = os.path.join(BASE_DIR, "subjects.csv")
MAIN_PY = os.path.join(BASE_DIR, "main.py")
SESSION_FILE = os.path.join(BASE_DIR, "session_info.txt")

os.makedirs(IMAGES_FOLDER, exist_ok=True)

def ensure_file_header(path, header_line):
    if not os.path.exists(path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(header_line + "\n")

# create files with header if missing
ensure_file_header(ATTENDANCE_FILE, "Name,Date,Time,Subject,Slot")
ensure_file_header(STUDENTS_FILE, "Name,Roll,Department,ImageFile")
ensure_file_header(SUBJECTS_FILE, "SubjectID,SubjectName,Slot")

app = Flask(__name__, static_folder="static", template_folder="templates")

# ----------------- HELPERS -----------------
def read_attendance():
    rows = []
    if os.path.exists(ATTENDANCE_FILE):
        with open(ATTENDANCE_FILE, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)  # skip header
            for row in reader:
                while len(row) < 5:
                    row.append("")
                rows.append({
                    "name": row[0],
                    "date": row[1],
                    "time": row[2],
                    "subject": row[3],
                    "slot": row[4]
                })
    return rows[::-1]  # newest first

def read_students():
    data = []
    mapping_by_image = {}
    if os.path.exists(STUDENTS_FILE):
        with open(STUDENTS_FILE, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)
            for row in reader:
                if len(row) >= 4:
                    student = {"name": row[0], "roll": row[1], "dept": row[2], "image": row[3]}
                    data.append(student)
                    mapping_by_image[row[3]] = student
    return data, mapping_by_image

def read_subjects():
    subjects = []
    if os.path.exists(SUBJECTS_FILE):
        with open(SUBJECTS_FILE, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)
            for row in reader:
                if len(row) >= 3:
                    subjects.append({"id": row[0], "name": row[1], "slot": row[2]})
    return subjects

# ----------------- ROUTES -----------------

@app.route("/")
def index():
    attendance = read_attendance()
    students, _ = read_students()
    subjects = read_subjects()

    subject_counts = {}
    for a in attendance:
        sub = (a.get("subject") or "").strip()
        if sub != "":
            subject_counts[sub] = subject_counts.get(sub, 0) + 1

    chart_labels = list(subject_counts.keys())
    chart_values = list(subject_counts.values())

    # Dashboard totals + recent attendance
    return render_template(
        "index.html",
        attendance=attendance[:10],
        total_att=len(attendance),
        total_students=len(students),
        total_subjects=len(subjects),
        chart_labels=chart_labels,
        chart_values=chart_values
    )

@app.route("/attendance")
def attendance_view():
    all_att = read_attendance()
    name_filter = request.args.get("name", "").strip().lower()
    date_filter = request.args.get("date", "").strip()
    subject_filter = request.args.get("subject", "").strip().lower()

    filtered = []
    for a in all_att:
        if name_filter and name_filter not in (a["name"] or "").lower():
            continue
        if date_filter and date_filter != (a["date"] or ""):
            continue
        if subject_filter and subject_filter not in (a["subject"] or "").lower():
            continue
        filtered.append(a)

    subjects = read_subjects()
    return render_template("attendance.html", attendance=filtered, subjects=subjects)

@app.route("/students")
def students():
    students, _ = read_students()
    return render_template("students.html", students=students)

@app.route("/student/<roll>")
def student_profile(roll):
    students, _ = read_students()
    attendance = read_attendance()
    student = next((s for s in students if s["roll"] == roll), None)
    if student is None:
        return render_template("not_found.html", message="Student not found"), 404
    student_attendance = [a for a in attendance if (a["name"] or "").strip().lower() == student["name"].strip().lower()]
    total = len(student_attendance)
    return render_template("student_profile.html", student=student, attendance=student_attendance, total=total)

@app.route("/images/<path:filename>")
def images(filename):
    return send_from_directory(IMAGES_FOLDER, filename)

@app.route("/camera")
def camera():
    # Hardcoded subjects handled in template (Option 1)
    return render_template("camera.html")

# Background process handle for main.py
process = None

@app.route("/start-attendance", methods=["POST"])
def start_attendance():
    global process
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"status": "error", "message": "No JSON payload received"}), 400

    subject = data.get("subject", "").strip()
    slot = data.get("slot", "").strip()
    if not subject or not slot:
        return jsonify({"status": "error", "message": "Subject and Slot required"}), 400

    try:
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            f.write(subject + "\n")
            f.write(slot + "\n")
    except Exception as e:
        return jsonify({"status": "error", "message": f"Failed to write session: {e}"}), 500

    if process is not None and process.poll() is None:
        return jsonify({"status": "already_running"})

    python_exe = os.sys.executable
    try:
        process = subprocess.Popen([python_exe, MAIN_PY], cwd=BASE_DIR)
    except Exception as e:
        return jsonify({"status": "error", "message": f"Failed to start script: {e}"}), 500

    return jsonify({"status": "started", "pid": process.pid})

@app.route("/stop-attendance", methods=["POST"])
def stop_attendance():
    global process
    if process is None or process.poll() is not None:
        return jsonify({"status": "not_running"})
    try:
        process.terminate()
        process.wait(timeout=5)
    except Exception:
        pass
    process = None
    return jsonify({"status": "stopped"})

@app.route("/download-attendance")
def download_attendance():
    if not os.path.exists(ATTENDANCE_FILE):
        abort(404)
    return send_from_directory(directory=BASE_DIR, path=os.path.basename(ATTENDANCE_FILE), as_attachment=True)

@app.route("/register")
def register_student():
    return render_template("register.html")

@app.route("/add-student", methods=["POST"])
def add_student():
    name = request.form.get("name", "").strip()
    roll = request.form.get("roll", "").strip()
    dept = request.form.get("department", "").strip()

    if not name or not roll:
        return "Name and roll are required", 400

    file = request.files.get("image")
    if not file:
        return "Image file required", 400

    # secure filename and create standard filename: roll_name.ext
    ext = os.path.splitext(secure_filename(file.filename))[1]
    safe_name = "_".join(name.split()).lower()
    filename = f"{roll}_{safe_name}{ext}"
    save_path = os.path.join(IMAGES_FOLDER, filename)
    file.save(save_path)

    # append to students.csv (ensure header exists)
    with open(STUDENTS_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([name, roll, dept, filename])

    return redirect(url_for("students"))

@app.route("/subjects")
def manage_subjects():
    subjects = read_subjects()
    return render_template("subjects_manage.html", subjects=subjects)

@app.route("/add-subject", methods=["POST"])
def add_subject():
    name = request.form.get("subject_name", "").strip()
    slot = request.form.get("slot", "").strip()
    if not name:
        return "Subject name required", 400

    subjects = read_subjects()
    new_id = str(len(subjects) + 1)
    with open(SUBJECTS_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([new_id, name, slot])
    return redirect(url_for("manage_subjects"))

@app.route("/delete-subject/<id>", methods=["POST"])
def delete_subject(id):
    if not os.path.exists(SUBJECTS_FILE):
        return redirect(url_for("manage_subjects"))
    with open(SUBJECTS_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows:
        return redirect(url_for("manage_subjects"))
    header = rows[0]
    new_rows = [header]
    for row in rows[1:]:
        if row and row[0] != id:
            new_rows.append(row)
    with open(SUBJECTS_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(new_rows)
    return redirect(url_for("manage_subjects"))

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)