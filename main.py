"""
main.py
Simple, reliable face-attendance runner.
It reads session_info.txt for Subject + Slot (written by app.py),
loads students.csv to map filenames -> student name, loads encodings
from Images/ and runs the camera until one attendance is marked.
"""

import os
import csv
import time
from datetime import datetime
import cv2
import numpy as np
import face_recognition

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(BASE_DIR, "Images")
STUDENTS_FILE = os.path.join(BASE_DIR, "students.csv")
ATTENDANCE_FILE = os.path.join(BASE_DIR, "Attendance.csv")
SESSION_FILE = os.path.join(BASE_DIR, "session_info.txt")


students_map = {}   # filename -> {"name":..., "roll":..., "dept":...}
if os.path.exists(STUDENTS_FILE):
    with open(STUDENTS_FILE, newline='', encoding='utf-8') as f:
        reader = csv.reader(f)
        next(reader, None)
        for row in reader:
            if len(row) >= 4:
                name, roll, dept, imagefile = row[0], row[1], row[2], row[3]
                students_map[imagefile] = {"name": name, "roll": roll, "dept": dept}

# ---------------- load known encodings from Images/ -------------------------
known_encodings = []
known_names = []

if os.path.isdir(IMAGES_DIR):
    for fname in sorted(os.listdir(IMAGES_DIR)):
        if not fname.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        path = os.path.join(IMAGES_DIR, fname)
        img = cv2.imread(path)
        if img is None:
            print(f"⚠ Cannot read image {fname}")
            continue
        # convert to RGB
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        # use hog model (faster on CPU)
        encs = face_recognition.face_encodings(rgb)
        if not encs:
            print(f"⚠ No face encoding found in {fname}")
            continue
        enc = encs[0]
        known_encodings.append(enc)
        # map filename -> student name (fallback to filename base)
        info = students_map.get(fname)
        if info:
            known_names.append(info["name"])
        else:
            known_names.append(os.path.splitext(fname)[0])
print(f"✔ Loaded {len(known_encodings)} registered face encodings.")

# ---------------- read session info (subject + slot) -----------------------
subject = "Unknown"
slot = "Unknown"
if os.path.exists(SESSION_FILE):
    try:
        with open(SESSION_FILE, "r", encoding="utf-8") as f:
            lines = [l.strip() for l in f.readlines() if l.strip()]
            if len(lines) >= 1:
                subject = lines[0]
            if len(lines) >= 2:
                slot = lines[1]
    except Exception as e:
        print("⚠ Failed to read session_info.txt:", e)
print(f"Session: Subject = {subject} ; Slot = {slot}")

# ---------------- helper: write attendance (no duplicates for same date) -----
def ensure_attendance_header():
    if not os.path.exists(ATTENDANCE_FILE):
        with open(ATTENDANCE_FILE, "w", encoding="utf-8") as f:
            f.write("Name,Date,Time,Subject,Slot\n")

def already_marked(name, date_str, subject):
    if not os.path.exists(ATTENDANCE_FILE):
        return False
    with open(ATTENDANCE_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if name in line and date_str in line and subject in line:
                return True
    return False

def mark_attendance(name):
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")
    ensure_attendance_header()
    if already_marked(name, date_str, subject):
        print(f"⚠ Already marked today: {name}")
        return False
    with open(ATTENDANCE_FILE, "a", encoding="utf-8") as f:
        f.write(f"{name},{date_str},{time_str},{subject},{slot}\n")
    print(f"✔ Marked attendance: {name} | {subject} | {slot} at {time_str}")
    return True

# ---------------- start camera (blocking, simpler, more reliable) -----------
cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("❌ Cannot open webcam (VideoCapture failed). Exiting.")
    exit(1)

# optionally set a small resolution for speed
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

print("📷 Camera started. Press ESC to quit manually.")
attendance_done = False
t0 = time.time()
try:
    while True:
        ret, frame = cap.read()
        if not ret:
            print("⚠ Failed to grab frame.")
            break

        
        small = cv2.resize(frame, (0,0), fx=0.25, fy=0.25)
        rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)

            
        face_locations = face_recognition.face_locations(rgb_small, model='hog')
        encodings = face_recognition.face_encodings(rgb_small, face_locations)

        for enc, loc in zip(encodings, face_locations):
            if not known_encodings:
                continue
            distances = face_recognition.face_distance(known_encodings, enc)
            best_idx = np.argmin(distances)
          
            if distances[best_idx] < 0.50:
                name = known_names[best_idx]
              
                success = mark_attendance(name)
                attendance_done = True if success else attendance_done

                top, right, bottom, left = loc
                top *= 4; right *= 4; bottom *= 4; left *= 4
                cv2.rectangle(frame, (left, top), (right, bottom), (0,255,0), 2)
                cv2.putText(frame, name, (left, top - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0,255,0), 2)
                print("Detected:", name, "dist:", float(distances[best_idx]))

        cv2.imshow("Attendance Camera", frame)

        if attendance_done:
            print("🛑 Attendance marked. Closing camera.")
            cv2.waitKey(1000)
            break

        if cv2.waitKey(1) == 27:  # ESC
            print("User requested exit (ESC).")
            break

        # safety timeout (optional) — close after 2 minutes if nothing happens
        if time.time() - t0 > 120:
            print("⏱ Timeout reached (no attendance). Exiting.")
            break

finally:
    cap.release()
    cv2.destroyAllWindows()
    print("✔ Camera closed. main.py finished.")
