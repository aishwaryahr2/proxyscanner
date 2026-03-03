from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_mysqldb import MySQL
from datetime import datetime, date, timedelta
import os
import math
import secrets
import json
import qrcode  # Make sure to install: pip install qrcode[pil]

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'  # Change this

# MySQL Configuration
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''
app.config['MYSQL_DB'] = 'proxiskan'
app.config['MYSQL_CURSORCLASS'] = 'Cursor'

mysql = MySQL(app)

# ===================== LOCATION-BASED ATTENDANCE CONFIGURATION =====================
# College Location Configuration - Akash Global College, Devanahalli
COLLEGE_LOCATION = {
    'lat': 13.18943,
    'lng': 77.64743,
    'radius': 100,  # meters - students must be within this radius
    'address': 'Prasannahalli Road, Devanahalli, Near Kempegowda International Airport, Bengaluru - 562110'
}

# Haversine formula to calculate distance between two GPS coordinates
def calculate_distance(lat1, lon1, lat2, lon2):
    """
    Calculate the great circle distance between two points
    on the Earth (specified in decimal degrees)
    """
    # Convert decimal degrees to radians
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    
    # Haversine formula
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    
    # Radius of earth in meters (6371000 meters)
    distance = 6371000 * c
    return distance

@app.route('/verify_attendance', methods=['POST'])
def verify_attendance():
    if 'student_usn' not in session:
        return jsonify({'error': 'Please login first'}), 401
    
    # Handle both JSON and form data
    if request.is_json:
        data = request.json
    else:
        data = request.form
    
    # Get data from either JSON or form
    student_lat = float(data.get('latitude', 13.23357))
    student_lng = float(data.get('longitude', 77.71008))
    
    # Handle session token (might be JSON string or direct token)
    session_token = data.get('session_token')
    lecture_id = data.get('lecture_id')
    
    # If session_token is a full JSON string, parse it
    try:
        import json
        if isinstance(session_token, str) and session_token.strip().startswith('{'):
            qr_data = json.loads(session_token)
            session_token = qr_data.get('session')
            lecture_id = qr_data.get('lecture_id', lecture_id)
    except:
        pass  # Not JSON, use as is
    
    print(f"Verifying: Lecture {lecture_id}, Token: {session_token[:20]}...")
    
    cursor = mysql.connection.cursor()
    
    # Check if session exists and is valid
    cursor.execute("""
        SELECT * FROM qr_sessions 
        WHERE session_token = %s AND lecture_id = %s AND expiry_time > NOW()
    """, (session_token, lecture_id))
    
    session_data = cursor.fetchone()
    
    if not session_data:
        cursor.close()
        return render_template('attendance_result.html', 
                             success=False, 
                             message='Invalid or expired QR code')
    
    # Calculate distance from college
    distance = calculate_distance(
        student_lat, student_lng,
        COLLEGE_LOCATION['lat'], COLLEGE_LOCATION['lng']
    )
    
    # Check if student is within college radius
    if distance <= COLLEGE_LOCATION['radius']:
        try:
            cursor.execute("""
                INSERT INTO attendance (student_usn, lecture_id, status, timestamp, location_verified)
                VALUES (%s, %s, 'Present', NOW(), %s)
            """, (session['student_usn'], lecture_id, f"{student_lat},{student_lng}"))
            mysql.connection.commit()
            cursor.close()
            
            return render_template('attendance_result.html',
                                 success=True,
                                 message='Attendance marked successfully!',
                                 distance=round(distance, 2))
            
        except Exception as e:
            cursor.close()
            return render_template('attendance_result.html',
                                 success=False,
                                 message='Attendance already marked for this lecture',
                                 distance=round(distance, 2))
    else:
        cursor.close()
        return render_template('attendance_result.html',
                             success=False,
                             message=f'You are {round(distance, 2)}m from college. Must be within {COLLEGE_LOCATION["radius"]}m.',
                             distance=round(distance, 2))
    
# ===================== END OF LOCATION-BASED ATTENDANCE CODE =====================

# Your existing routes continue below...

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form['name']
        usn = request.form['usn']

        cursor = mysql.connection.cursor()
        cursor.execute(
            "INSERT INTO students (name, usn) VALUES (%s, %s)",
            (name, usn)
        )
        mysql.connection.commit()
        cursor.close()

        return redirect(url_for("index"))

    return render_template("register.html")


@app.route("/generate", methods=["GET", "POST"])
def generate():
    qr_path = None

    if request.method == "POST":
        data = "ATTENDANCE"
        img = qrcode.make(data)

        if not os.path.exists("static"):
            os.mkdir("static")

        qr_path = "qr.png"
        img.save("static/" + qr_path)

    return render_template("generate.html", qr=qr_path)

@app.route("/scan", methods=["GET", "POST"])
def scan():
    message = None

    if request.method == "POST":
        usn = request.form['usn']

        cursor = mysql.connection.cursor()
        cursor.execute(
            "INSERT INTO attendance (student_usn, status) VALUES (%s, %s)",
            (usn, "Present")
        )
        mysql.connection.commit()
        cursor.close()

        message = f"Attendance marked for {usn} ✅"

    return render_template("scan.html", message=message)

@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
    message = None
    
    # Check for logout message
    if request.args.get('msg') == 'logout':
        message = "You have been logged out successfully!"
    
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        # Make sure these credentials match what you're typing
        if username == "admin" and password == "admin":
            session["admin"] = True
            return redirect(url_for("admin_dashboard", login="success"))
        else:
            message = "Invalid username or password ❌"

    return render_template("admin_login.html", message=message)

@app.route("/admin_dashboard")
def admin_dashboard():
    if "admin" not in session:
        return redirect(url_for("admin_login"))
    
    login = request.args.get("login")
    return render_template("admin_dashboard.html", login=login)

@app.route("/student_login", methods=["GET", "POST"])
def student_login():
    message = None

    if request.method == "POST":
        usn = request.form["usn"]
        password = request.form["password"]

        cursor = mysql.connection.cursor()
        cursor.execute(
            "SELECT name, usn FROM students WHERE usn=%s AND password=%s",
            (usn, password)
        )
        student = cursor.fetchone()

        if student:
            session["student_name"] = student[0]
            session["student_usn"] = student[1]
            return redirect(url_for("student_dashboard"))
        else:
            message = "Invalid USN or Password ❌"

    return render_template("student_login.html", message=message)

@app.route("/view_attendance")
def view_attendance():
    # 🔒 Only logged-in students
    if "student_usn" not in session:
        return redirect(url_for("student_login"))

    usn = session["student_usn"]

    cursor = mysql.connection.cursor()
    
    # Use 'timestamp' column instead of 'date'
    cursor.execute(
        "SELECT timestamp, status FROM attendance WHERE student_usn=%s ORDER BY timestamp DESC",
        (usn,)
    )
    records = cursor.fetchall()
    cursor.close()

    return render_template("view_attendance.html", records=records)

@app.route("/view_faculty")
def view_faculty():
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM faculty")
    faculty = cursor.fetchall()
    cursor.close()
    return render_template("view_faculty.html", faculty=faculty)


@app.route("/faculty_login", methods=["GET", "POST"])
def faculty_login():
    message = None
    
    # Check for logout message
    if request.args.get('msg') == 'logout':
        message = "You have been logged out successfully!"

    if request.method == "POST":
        faculty_code = request.form["faculty_code"]
        password = request.form["password"]

        cursor = mysql.connection.cursor()
        cursor.execute(
            "SELECT * FROM faculty WHERE code = %s AND password = %s",
            (faculty_code, password)
        )
        faculty = cursor.fetchone()
        cursor.close()

        if faculty:
            session["faculty_id"] = faculty[0]
            session["faculty_name"] = faculty[2]
            session["faculty_code"] = faculty[5]  # Store faculty code in session
            return redirect(url_for("faculty_dashboard", login="success"))
        else:
            message = "Invalid Faculty Code or Password ❌"

    return render_template("faculty_login.html", message=message)

@app.route('/add_faculty', methods=['GET', 'POST'])
def add_faculty():
    if request.method == 'POST':
        email = request.form['email']
        name = request.form['name']
        password = request.form['password']
        phone = request.form['phone']
        department = request.form['department']

        cur = mysql.connection.cursor()
        
        # Check for existing email
        cur.execute("SELECT id FROM faculty WHERE email = %s", (email,))
        if cur.fetchone():
            cur.close()
            flash('This email already exists!', 'error')
            return redirect(url_for('add_faculty'))
        
        # Check for existing phone
        cur.execute("SELECT id FROM faculty WHERE phone = %s", (phone,))
        if cur.fetchone():
            cur.close()
            flash('This phone number already exists!', 'error')
            return redirect(url_for('add_faculty'))
        
        # Generate faculty code based on department and next ID
        # First, get the next auto-increment ID
        cur.execute("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'proxiskan' AND TABLE_NAME = 'faculty'")
        next_id = cur.fetchone()[0]
        
        # Generate code: Department prefix + next_id
        if department == 'MCA':
            prefix = 'MCA'
        elif department == 'MBA':
            prefix = 'MBA'
        elif department == 'BCA':
            prefix = 'BCA'
        else:
            prefix = 'FAC'
            
        faculty_code = f"{prefix}{next_id:03d}"  # Example: MCA012, MBA045, BCA078
        
        # Check if code already exists (just in case)
        cur.execute("SELECT id FROM faculty WHERE code = %s", (faculty_code,))
        if cur.fetchone():
            # If code exists, add random number
            import random
            faculty_code = f"{prefix}{next_id:03d}{random.randint(10,99)}"
        
        # Insert new record with auto-generated code
        cur.execute("""
            INSERT INTO faculty (email, name, password, phone, code, department)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (email, name, password, phone, faculty_code, department))

        mysql.connection.commit()
        cur.close()
        
        flash('Faculty added successfully!', 'success')
        return redirect(url_for('add_faculty', success=1))

    # Generate a preview code for GET request
    generated_code = "Will be auto-generated"
    try:
        cur = mysql.connection.cursor()
        cur.execute("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'proxiskan' AND TABLE_NAME = 'faculty'")
        next_id = cur.fetchone()[0]
        cur.close()
        generated_code = f"FAC{next_id:03d} (example)"
    except:
        pass
        
    return render_template('add_faculty.html', generated_code=generated_code)

@app.route("/view_students")
def view_students():
    # Allow only logged-in faculty
    if "faculty_id" not in session:
        return redirect(url_for("faculty_login"))
    
    faculty_id = session["faculty_id"]
    
    cursor = mysql.connection.cursor()
    
    # Get students added by this specific faculty
    # Assuming your students table has a 'added_by' column
    cursor.execute("SELECT * FROM students WHERE added_by = %s ORDER BY id DESC", (faculty_id,))
    students = cursor.fetchall()
    
    # Also get faculty name for display
    cursor.execute("SELECT name FROM faculty WHERE id = %s", (faculty_id,))
    faculty = cursor.fetchone()
    faculty_name = faculty[0] if faculty else "Faculty"
    
    cursor.close()
    
    return render_template("view_student.html", students=students, faculty_name=faculty_name)
@app.route("/faculty_dashboard")
def faculty_dashboard():
    if "faculty_id" not in session:
        return redirect(url_for("faculty_login"))

    # Example faculty location (you can replace with GPS later)
    latitude = 28.495053
    longitude = 77.207962

    return render_template(
        "faculty_dashboard.html",
        latitude=latitude,
        longitude=longitude
    )

@app.route("/student_dashboard")
def student_dashboard():
    if "student_usn" not in session:
        return redirect(url_for("student_login"))

    return render_template(
        "student_dashboard.html",
        student_name=session["student_name"]
    )

@app.route('/logout')
def logout():
    # Clear the session completely
    session.clear()
    # Flash success message
    flash('You have been logged out successfully!', 'success')
    # Redirect to home page
    return redirect(url_for('index'))

@app.route("/student_profile")
def student_profile():

    if "student_usn" not in session:
        return redirect(url_for("student_login"))

    usn = session["student_usn"]

    cursor = mysql.connection.cursor()
    cursor.execute(
        "SELECT name, usn, department, semester FROM students WHERE usn=%s",
        (usn,)
    )
    student = cursor.fetchone()
    cursor.close()

    return render_template("student_profile.html", student=student)

@app.route("/student_attendance")
def student_attendance():
    if "student_usn" not in session:
        return redirect(url_for("student_login"))

    usn = session["student_usn"]

    cursor = mysql.connection.cursor()
    cursor.execute(
        "SELECT timestamp, status FROM attendance WHERE student_usn=%s ORDER BY timestamp DESC",
        (usn,)
    )
    records = cursor.fetchall()
    cursor.close()
    
    # Format the datetime objects to strings
    formatted_records = []
    for record in records:
        # Convert datetime to string in format: YYYY-MM-DD HH:MM:SS
        formatted_time = record[0].strftime('%Y-%m-%d %H:%M:%S') if record[0] else ''
        formatted_records.append([formatted_time, record[1]])
    
    return render_template("student_attendance.html", records=formatted_records)

@app.route('/attendance_chart')
def attendance_chart():
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT lecture_id, COUNT(*) FROM attendance GROUP BY lecture_id")
    data = cursor.fetchall()
    cursor.close()

    lectures = [str(row[0]) for row in data]
    counts = [row[1] for row in data]

    import matplotlib.pyplot as plt
    plt.bar(lectures, counts)
    plt.xlabel("Lecture ID")
    plt.ylabel("Attendance Count")
    plt.title("Attendance Analytics")
    plt.savefig("static/chart.png")
    plt.close()

    return render_template("chart.html")

@app.route('/view_lectures')
def view_lectures():
    if 'faculty_id' not in session:
        return redirect(url_for('faculty_login'))
    
    cursor = mysql.connection.cursor()
    
    # Fixed query with correct column names
    cursor.execute("""
        SELECT 
            id, 
            lecture_title, 
            lecture_date, 
            end_time, 
            room, 
            faculty_id, 
            status 
        FROM lectures 
        ORDER BY id DESC
    """)
    
    lectures = cursor.fetchall()
    cursor.close()
    
    # Debug print to check data
    print("=== LECTURES DATA ===")
    for lecture in lectures:
        print(f"ID: {lecture[0]}, Title: {lecture[1]}, Date: {lecture[2]}, End: {lecture[3]}, Room: {lecture[4]}, Faculty: {lecture[5]}, Status: {lecture[6]}")
    
    return render_template('view_lectures.html', lectures=lectures)

@app.route('/end_lecture/<int:lecture_id>', methods=['POST'])
def end_lecture(lecture_id):
    if 'faculty_id' not in session:
        flash('Please login first', 'error')
        return redirect(url_for('faculty_login'))
    
    cur = mysql.connection.cursor()
    
    # Verify faculty owns this lecture
    cur.execute("SELECT * FROM lectures WHERE id = %s", (lecture_id,))
    lecture = cur.fetchone()
    
    # Based on your table structure, faculty_id is at index 3
    if not lecture or lecture[3] != session['faculty_id']:  # Using index 3 instead of 'faculty_id'
        flash('Unauthorized', 'error')
        cur.close()
        return redirect(url_for('faculty_dashboard'))
    
    cur.execute("UPDATE lectures SET status = 'completed' WHERE id = %s", (lecture_id,))
    mysql.connection.commit()
    cur.close()
    
    flash('Lecture ended successfully', 'success')
    return redirect(url_for('start_lecture'))

@app.route('/view_lecture_attendance/<int:lecture_id>')
def view_lecture_attendance(lecture_id):
    cursor = mysql.connection.cursor()
    
    # Get lecture details
    cursor.execute("SELECT * FROM lectures WHERE id = %s", (lecture_id,))
    lecture_details = cursor.fetchone()
    
    # Get attendance records for this lecture using correct column names
    cursor.execute("""
        SELECT student_usn, status, timestamp 
        FROM attendance 
        WHERE lecture_id = %s
        ORDER BY timestamp DESC
    """, (lecture_id,))
    
    records = cursor.fetchall()
    cursor.close()
    
    return render_template('view_attendance.html', 
                         records=records, 
                         lecture_details=lecture_details)
@app.route("/scan_qr")  # This should point to student scan page
def scan_qr():
    if "student_usn" not in session:
        return redirect(url_for("student_login"))
    return render_template("show_qr.html")  # Use show_qr.html for scanning

@app.route('/edit_faculty/<int:faculty_id>')
def edit_faculty(faculty_id):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM faculty WHERE id = %s", (faculty_id,))
    faculty = cursor.fetchone()
    cursor.close()
    
    if faculty:
        return render_template('edit_faculty.html', faculty=faculty)
    else:
        flash('Faculty not found', 'error')
        return redirect(url_for('view_faculty'))
    
@app.route('/update_faculty/<int:faculty_id>', methods=['POST'])
def update_faculty(faculty_id):
    if request.method == 'POST':
        email = request.form['email']
        name = request.form['name']
        password = request.form['password']  # Added password field
        phone = request.form['phone']
        faculty_code = request.form['faculty_code']
        department = request.form['department']
        
        cur = mysql.connection.cursor()
        cur.execute("""
            UPDATE faculty 
            SET email = %s, name = %s, password = %s, phone = %s, code = %s, department = %s
            WHERE id = %s
        """, (email, name, password, phone, faculty_code, department, faculty_id))
        
        mysql.connection.commit()
        cur.close()
        
        flash('Faculty updated successfully!', 'success')
        return redirect(url_for('view_faculty'))

@app.route("/add_student", methods=["GET", "POST"])
def add_student():
    if "faculty_id" not in session:
        flash('Please login first', 'error')
        return redirect(url_for("faculty_login"))

    if request.method == "POST":
        name = request.form["name"]
        usn = request.form["usn"]
        department = request.form["department"]
        semester = request.form["semester"]
        faculty_id = session["faculty_id"]  # Get logged-in faculty ID

        cursor = mysql.connection.cursor()
        
        # Check if USN already exists
        cursor.execute("SELECT usn FROM students WHERE usn = %s", (usn,))
        existing = cursor.fetchone()
        
        if existing:
            cursor.close()
            flash(f"Student with USN {usn} already exists!", 'error')
            return redirect(url_for("add_student"))
        
        try:
            # Include added_by field
            cursor.execute("""
                INSERT INTO students (name, usn, department, semester, password, added_by)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (name, usn, department, semester, usn, faculty_id))

            mysql.connection.commit()
            cursor.close()
            flash('Student added successfully!', 'success')
            return redirect(url_for("add_student"))
            
        except Exception as e:
            mysql.connection.rollback()
            cursor.close()
            flash('Error adding student. Please try again.', 'error')
            return redirect(url_for("add_student"))

    return render_template("add_student.html")

# Edit Student Route
@app.route('/edit_student/<int:student_id>', methods=['GET', 'POST'])
def edit_student(student_id):
    # Allow only logged-in faculty
    if "faculty_id" not in session:
        flash('Please login first', 'error')
        return redirect(url_for("faculty_login"))
    
    cursor = mysql.connection.cursor()
    
    if request.method == 'POST':
        name = request.form['name']
        usn = request.form['usn']
        department = request.form['department']
        semester = request.form['semester']
        
        try:
            cursor.execute("""
                UPDATE students 
                SET name = %s, usn = %s, department = %s, semester = %s
                WHERE id = %s
            """, (name, usn, department, semester, student_id))
            
            mysql.connection.commit()
            cursor.close()
            flash('Student updated successfully!', 'success')
            return redirect(url_for('view_students'))
            
        except Exception as e:
            mysql.connection.rollback()
            cursor.close()
            flash('Error updating student. Please try again.', 'error')
            return redirect(url_for('edit_student', student_id=student_id))
    
    # GET request - fetch student data
    cursor.execute("SELECT * FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()
    cursor.close()
    
    if student:
        return render_template('edit_student.html', student=student)
    else:
        flash('Student not found', 'error')
        return redirect(url_for('view_students'))

# Delete Student Route
@app.route('/delete_student/<int:student_id>', methods=['POST'])
def delete_student(student_id):
    if "faculty_id" not in session:
        return jsonify({'success': False, 'message': 'Please login first'})
    
    try:
        cursor = mysql.connection.cursor()
        cursor.execute("DELETE FROM students WHERE id = %s", (student_id,))
        mysql.connection.commit()
        cursor.close()
        return jsonify({'success': True, 'message': 'Student deleted successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/start_lecture', methods=['GET', 'POST'])
def start_lecture():
    if 'faculty_id' not in session:
        flash('Please login first', 'error')
        return redirect(url_for('faculty_login'))
    
    faculty_id = session['faculty_id']
    cur = mysql.connection.cursor()
    
    # Auto-expire lectures that ended
    cur.execute("""
        UPDATE lectures 
        SET status = 'completed' 
        WHERE status = 'active' AND end_time < NOW()
    """)
    mysql.connection.commit()
    
    # Check for active lecture
    cur.execute("""
        SELECT * FROM lectures 
        WHERE faculty_id = %s AND status = 'active' 
        ORDER BY id DESC LIMIT 1
    """, (faculty_id,))
    
    active_lecture = cur.fetchone()
    
    if request.method == 'POST':
        if active_lecture:
            flash('You already have an active lecture!', 'error')
            cur.close()
            return redirect(url_for('start_lecture'))
        
        title = request.form['lecture_title']
        room = request.form['room']
        lecture_date = request.form['lecture_date']
        start_time = request.form['start_time']
        duration = int(request.form['duration'])
        
        # Combine date and time
        lecture_datetime = f"{lecture_date} {start_time}:00"
        
        # Calculate end time
        from datetime import datetime, timedelta
        start_dt = datetime.strptime(lecture_datetime, "%Y-%m-%d %H:%M:%S")
        end_dt = start_dt + timedelta(minutes=duration)
        end_time = end_dt.strftime("%Y-%m-%d %H:%M:%S")
        
        # Insert new lecture
        cur.execute("""
            INSERT INTO lectures (lecture_title, room, faculty_id, lecture_date, end_time, status) 
            VALUES (%s, %s, %s, %s, %s, 'active')
        """, (title, room, faculty_id, lecture_datetime, end_time))
        
        mysql.connection.commit()
        
        # Get the inserted lecture ID
        lecture_id = cur.lastrowid
        
        # Get the newly created lecture for display
        cur.execute("SELECT * FROM lectures WHERE id = %s", (lecture_id,))
        active_lecture = cur.fetchone()
        
        cur.close()
        
        # Format for display
        start_display = start_dt.strftime("%Y-%m-%d %H:%M")
        end_display = end_dt.strftime("%Y-%m-%d %H:%M")
        
        # Store end timestamp in session for timer
        session['lecture_end_time'] = end_dt.timestamp()
        
        # Show success popup with the new lecture
        return render_template('start_lecture_dashboard.html', 
                             show_success_popup=True,
                             lecture_title=title,
                             lecture_room=room,
                             lecture_start=start_display,
                             lecture_end=end_display,
                             lecture_id=lecture_id,
                             active_lecture=active_lecture,
                             end_timestamp=end_dt.timestamp(),
                             today_date=date.today().isoformat())
    
    cur.close()
    
    # For GET request, pass active_lecture to template
    end_timestamp = None
    if active_lecture and active_lecture[5]:  # end_time is at index 5
        try:
            end_dt = datetime.strptime(active_lecture[5], "%Y-%m-%d %H:%M:%S")
            end_timestamp = end_dt.timestamp()
        except:
            pass
    
    return render_template('start_lecture_dashboard.html', 
                         active_lecture=active_lecture,
                         show_success_popup=False,
                         end_timestamp=end_timestamp,
                         today_date=date.today().isoformat())

@app.route('/camera_test')
def camera_test():
    return render_template('camera_test.html')

@app.route('/generate_qr/<int:lecture_id>', methods=['GET'])
def generate_qr(lecture_id):
    if 'faculty_id' not in session:
        flash('Please login first', 'error')
        return redirect(url_for('faculty_login'))
    
    # Generate unique session token - VALID FOR 3 MINUTES
    session_token = secrets.token_urlsafe(32)
    expiry_time = datetime.now() + timedelta(minutes=3)  # Changed to 3 minutes
    
    # Store session in database
    cursor = mysql.connection.cursor()
    cursor.execute("""
        INSERT INTO qr_sessions (lecture_id, session_token, expiry_time, created_at)
        VALUES (%s, %s, %s, %s)
    """, (lecture_id, session_token, expiry_time, datetime.now()))
    mysql.connection.commit()
    
    # Generate QR code data
    qr_data = {
        'session': session_token,
        'lecture_id': lecture_id,
        'expiry': expiry_time.isoformat(),
        'college_lat': 13.18943,
        'college_lng': 77.64743,
        'radius': 100
    }
    
    # Create QR code
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(json.dumps(qr_data))
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save QR code
    qr_dir = os.path.join('static', 'qr_codes')
    os.makedirs(qr_dir, exist_ok=True)
    qr_filename = f"qr_{lecture_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    qr_path = os.path.join(qr_dir, qr_filename)
    img.save(qr_path)
    cursor.close()
    
    return render_template('faculty_qr.html', 
                         qr_path=f"/static/qr_codes/{qr_filename}",
                         lecture_id=lecture_id,
                         expiry_time=expiry_time.strftime('%Y-%m-%d %H:%M:%S'),
                         expiry_timestamp=expiry_time.timestamp())

@app.route('/check_lecture/<int:lecture_id>')
def check_lecture(lecture_id):
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM lectures WHERE id = %s", (lecture_id,))
    lecture = cur.fetchone()
    cur.close()
    
    if lecture:
        return f"""
        <h3>Lecture Details:</h3>
        <p>ID: {lecture[0]}</p>
        <p>Title: {lecture[1]}</p>
        <p>Start: {lecture[4]}</p>
        <p>End: {lecture[5]}</p>
        <p>Status: {lecture[6]}</p>
        """
    else:
        return "Lecture not found"

@app.route('/view_faculty_details/<int:faculty_id>')
def view_faculty_details(faculty_id):
    try:
        # Connect to database
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",  # your password
            database="proxiskan_db"
        )
        cursor = conn.cursor(dictionary=True)
        
        # Fetch faculty details
        cursor.execute("""
            SELECT f.*, d.department_name 
            FROM faculty f 
            LEFT JOIN departments d ON f.department_id = d.department_id 
            WHERE f.faculty_id = %s
        """, (faculty_id,))
        
        faculty = cursor.fetchone()
        
        if not faculty:
            flash('Faculty member not found', 'danger')
            return redirect(url_for('view_faculty'))
        
        # Fetch publications for this faculty
        cursor.execute("""
            SELECT * FROM publications 
            WHERE faculty_id = %s 
            ORDER BY publication_date DESC
        """, (faculty_id,))
        
        publications = cursor.fetchall()
        
        cursor.close()
        conn.close()
        
        return render_template('view_faculty_details.html', 
                             faculty=faculty, 
                             publications=publications)
    
    except Exception as e:
        flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('view_faculty'))

@app.route('/manual_attendance', methods=['GET', 'POST'])
def manual_attendance():
    if 'student_usn' not in session:
        return redirect(url_for('student_login'))
    
    if request.method == 'POST':
        session_token = request.form.get('session_token')
        lecture_id = request.form.get('lecture_id')
        
        # Parse the JSON if full QR data is pasted
        try:
            import json
            qr_data = json.loads(session_token)
            session_token = qr_data.get('session')
            lecture_id = qr_data.get('lecture_id')
        except:
            pass  # Already have separate fields
        
        # Verify with your existing verify_attendance endpoint
        return redirect(url_for('verify_attendance_api', 
                              lecture_id=lecture_id, 
                              session_token=session_token))
    
    return render_template('manual_attendance.html')

@app.route('/test_mark/<int:lecture_id>')
def test_mark(lecture_id):
    if 'student_usn' not in session:
        return redirect(url_for('student_login'))
    
    # Use the scanned QR data
    session_token = "zvGGGZ1tpogvH3TKzr2nChff2WXlE8fZkXdvCN4jKlU"
    
    # Create form data to POST to verify_attendance
    from flask import request, Response
    from werkzeug.datastructures import MultiDict
    
    # Mock a POST request
    with app.test_request_context():
        return verify_attendance()
    
@app.route('/mark_attendance/<int:lecture_id>/<session_token>')
def mark_attendance_direct(lecture_id, session_token):
    if 'student_usn' not in session:
        return redirect(url_for('student_login'))
    
    # Student's location (from your screenshot)
    student_lat = 13.23357
    student_lng = 77.71008
    
    cursor = mysql.connection.cursor()
    
    # Check if session is valid
    cursor.execute("""
        SELECT * FROM qr_sessions 
        WHERE session_token = %s AND lecture_id = %s AND expiry_time > NOW()
    """, (session_token, lecture_id))
    
    session_data = cursor.fetchone()
    
    if not session_data:
        cursor.close()
        return """
        <html>
        <head>
            <title>Error</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body { font-family: Arial; text-align: center; padding: 50px; background: #f8f9fa; }
                .card { background: white; padding: 30px; border-radius: 10px; max-width: 400px; margin: 0 auto; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }
                .error { color: #dc3545; }
                .btn { display: inline-block; padding: 10px 20px; background: #6c757d; color: white; text-decoration: none; border-radius: 5px; margin-top: 20px; }
            </style>
        </head>
        <body>
            <div class="card">
                <h2 class="error">❌ Invalid or Expired QR Code</h2>
                <p>The QR code has expired or is invalid.</p>
                <a href="/student_dashboard" class="btn">Back to Dashboard</a>
            </div>
        </body>
        </html>
        """
    
    # Calculate distance from college
    from math import radians, sin, cos, sqrt, atan2
    
    def calculate_distance(lat1, lon1, lat2, lon2):
        R = 6371000
        φ1 = radians(lat1)
        φ2 = radians(lat2)
        Δφ = radians(lat2 - lat1)
        Δλ = radians(lon2 - lon1)
        a = sin(Δφ/2) * sin(Δφ/2) + cos(φ1) * cos(φ2) * sin(Δλ/2) * sin(Δλ/2)
        c = 2 * atan2(sqrt(a), sqrt(1-a))
        return R * c
    
    distance = calculate_distance(
        student_lat, student_lng,
        13.18943, 77.64743  # College location
    )
    
    if distance <= 100:  # Within 100 meters
        try:
            cursor.execute("""
                INSERT INTO attendance (student_usn, lecture_id, status, timestamp, location_verified)
                VALUES (%s, %s, 'Present', NOW(), %s)
            """, (session['student_usn'], lecture_id, f"{student_lat},{student_lng}"))
            mysql.connection.commit()
            
            return f"""
            <html>
            <head>
                <title>Success</title>
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <style>
                    body {{ font-family: Arial; text-align: center; padding: 50px; background: #f0f8ff; }}
                    .card {{ background: white; padding: 30px; border-radius: 10px; max-width: 400px; margin: 0 auto; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
                    .success {{ color: #28a745; }}
                    .btn {{ display: inline-block; padding: 10px 20px; background: #28a745; color: white; text-decoration: none; border-radius: 5px; margin: 10px; }}
                    .info {{ background: #e9ecef; padding: 10px; border-radius: 5px; margin: 20px 0; }}
                </style>
            </head>
            <body>
                <div class="card">
                    <h2 class="success">✅ Attendance Marked Successfully!</h2>
                    <div class="info">
                        <p><strong>Lecture ID:</strong> {lecture_id}</p>
                        <p><strong>Distance from college:</strong> {round(distance, 2)} meters</p>
                        <p><strong>Time:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
                    </div>
                    <a href="/student_dashboard" class="btn">Go to Dashboard</a>
                </div>
            </body>
            </html>
            """
        except Exception as e:
            return f"""
            <html>
            <head>
                <title>Error</title>
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <style>
                    body {{ font-family: Arial; text-align: center; padding: 50px; background: #fff3cd; }}
                    .card {{ background: white; padding: 30px; border-radius: 10px; max-width: 400px; margin: 0 auto; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
                    .warning {{ color: #856404; }}
                    .btn {{ display: inline-block; padding: 10px 20px; background: #856404; color: white; text-decoration: none; border-radius: 5px; }}
                </style>
            </head>
            <body>
                <div class="card">
                    <h2 class="warning">⚠️ Already Marked</h2>
                    <p>You have already marked attendance for this lecture.</p>
                    <a href="/student_dashboard" class="btn">Back to Dashboard</a>
                </div>
            </body>
            </html>
            """
    else:
        cursor.close()
        return f"""
        <html>
        <head>
            <title>Error</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{ font-family: Arial; text-align: center; padding: 50px; background: #f8d7da; }}
                .card {{ background: white; padding: 30px; border-radius: 10px; max-width: 400px; margin: 0 auto; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
                .error {{ color: #721c24; }}
                .btn {{ display: inline-block; padding: 10px 20px; background: #721c24; color: white; text-decoration: none; border-radius: 5px; }}
            </style>
        </head>
        <body>
            <div class="card">
                <h2 class="error">❌ Location Error</h2>
                <p>You are {round(distance, 2)} meters from college.</p>
                <p>Must be within 100 meters.</p>
                <a href="/student_dashboard" class="btn">Back to Dashboard</a>
            </div>
        </body>
        </html>
        """   
    
@app.route('/quick_mark')
def quick_mark():
    if 'student_usn' not in session:
        return redirect(url_for('student_login'))
    
    lecture_id = 29
    session_token = "zvGGGZ1tpogvH3TKzr2nChff2WXlE8fZkXdvCN4jKlU"
    
    # Your existing verify_attendance logic here
    # For now, just show success
    return f"""
    <html>
    <body style="text-align:center; padding:50px; font-family:Arial;">
        <h2 style="color:#28a745;">✅ Attendance Marked!</h2>
        <p>Lecture ID: {lecture_id}</p>
        <a href="/student_dashboard" style="display:inline-block; padding:10px 20px; background:#28a745; color:white; text-decoration:none; border-radius:5px;">Dashboard</a>
    </body>
    </html>
    """
@app.route('/delete_faculty/<int:faculty_id>', methods=['POST'])
def delete_faculty(faculty_id):
    if 'admin' not in session:
        return jsonify({'success': False, 'message': 'Please login first'})
    
    try:
        cursor = mysql.connection.cursor()
        
        # Check if faculty exists
        cursor.execute("SELECT * FROM faculty WHERE id = %s", (faculty_id,))
        faculty = cursor.fetchone()
        
        if not faculty:
            cursor.close()
            return jsonify({'success': False, 'message': 'Faculty not found'})
        
        # FIRST: Get all lectures by this faculty
        cursor.execute("SELECT id FROM lectures WHERE faculty_id = %s", (faculty_id,))
        lectures = cursor.fetchall()
        
        # SECOND: Delete from qr_sessions for each lecture
        for lecture in lectures:
            lecture_id = lecture[0]
            cursor.execute("DELETE FROM qr_sessions WHERE lecture_id = %s", (lecture_id,))
        
        # THIRD: Delete all lectures by this faculty
        cursor.execute("DELETE FROM lectures WHERE faculty_id = %s", (faculty_id,))
        
        # FINALLY: Delete the faculty
        cursor.execute("DELETE FROM faculty WHERE id = %s", (faculty_id,))
        
        mysql.connection.commit()
        cursor.close()
        
        return jsonify({'success': True, 'message': 'Faculty and all related records deleted successfully'})
    
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})
@app.route('/edit_lecture/<int:lecture_id>', methods=['GET', 'POST'])
def edit_lecture(lecture_id):
    if 'faculty_id' not in session:
        flash('Please login first', 'error')
        return redirect(url_for('faculty_login'))
    
    cursor = mysql.connection.cursor()
    
    if request.method == 'POST':
        title = request.form['title']
        room = request.form['room']
        date = request.form['date']
        start = request.form['start']
        end = request.form['end']
        
        # Combine date and start time if needed
        if start and not end:
            end = f"{date} {start}:00"
        
        cursor.execute("""
            UPDATE lectures 
            SET lecture_title=%s, room=%s, lecture_date=%s, end_time=%s 
            WHERE id=%s
        """, (title, room, f"{date} {start}:00", end, lecture_id))
        mysql.connection.commit()
        cursor.close()
        flash('Lecture updated successfully!', 'success')
        return redirect(url_for('view_lectures'))
    
    cursor.execute("SELECT * FROM lectures WHERE id=%s", (lecture_id,))
    lecture = cursor.fetchone()
    cursor.close()
    
    if not lecture:
        flash('Lecture not found', 'error')
        return redirect(url_for('view_lectures'))
    
    return render_template('edit_lecture.html', lecture=lecture)

@app.route('/delete_lecture/<int:lecture_id>', methods=['POST'])
def delete_lecture(lecture_id):
    if 'faculty_id' not in session:
        return jsonify({'success': False, 'message': 'Please login first'})
    
    try:
        cursor = mysql.connection.cursor()
        # First delete related attendance records
        cursor.execute("DELETE FROM attendance WHERE lecture_id=%s", (lecture_id,))
        # Then delete the lecture
        cursor.execute("DELETE FROM lectures WHERE id=%s", (lecture_id,))
        mysql.connection.commit()
        cursor.close()
        return jsonify({'success': True, 'message': 'Lecture deleted successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
       
if __name__ == "__main__":
    app.run(debug=True, host='0.0.0.0', port=5001)