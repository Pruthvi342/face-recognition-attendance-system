from flask import Flask, render_template, request, redirect, url_for, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, UserMixin, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from deepface import DeepFace
import os, base64, datetime, pyttsx3

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///attendance.db'
app.config['SECRET_KEY'] = 'abc123'
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'


# ---------------- MODELS ----------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(10))  # teacher/student
    name = db.Column(db.String(50))
    usn = db.Column(db.String(20))
    password = db.Column(db.String(100))


class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    timestamp = db.Column(db.DateTime, default=datetime.datetime.utcnow)


# ---------------- LOGIN MANAGER ----------------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ---------------- ROUTES ----------------
@app.route('/', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        role = request.form['role']
        usn = request.form['usn']
        password = request.form['password']

        user = User.query.filter_by(usn=usn, role=role).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            if role == 'teacher':
                return redirect(url_for('teacher_dashboard'))
            else:
                return redirect(url_for('student_dashboard'))
        else:
            error = "Invalid credentials"
    return render_template('login.html', error=error)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        role = request.form['role']
        name = request.form['name']
        usn = request.form['usn']
        password = request.form['password']

        hashed_pw = generate_password_hash(password)
        new_user = User(role=role, name=name, usn=usn, password=hashed_pw)
        db.session.add(new_user)
        db.session.commit()

        os.makedirs('faces', exist_ok=True)
        return redirect(url_for('login'))
    return render_template('register.html')


# ---------- STUDENT DASHBOARD ----------
@app.route('/student_dashboard')
@login_required
def student_dashboard():
    if current_user.role != 'student':
        return redirect(url_for('login'))

    records = Attendance.query.filter_by(student_id=current_user.id).order_by(Attendance.timestamp.desc()).all()
    return render_template('student_dashboard.html', name=current_user.name, records=records)


# ---------- TEACHER DASHBOARD ----------
@app.route('/teacher_dashboard')
@login_required
def teacher_dashboard():
    if current_user.role != 'teacher':
        return redirect(url_for('login'))

    records = db.session.query(User.name, Attendance.timestamp).join(
        Attendance, User.id == Attendance.student_id
    ).order_by(Attendance.timestamp.desc()).all()

    return render_template('teacher_dashboard.html', records=records)


# ---------- MARK ATTENDANCE ----------
@app.route('/mark_attendance', methods=['POST'])
@login_required
def mark_attendance():
    if current_user.role != 'student':
        return jsonify({'status': 'error', 'message': 'Only students can mark attendance'}), 403

    data = request.get_json()
    if not data or 'image' not in data:
        return jsonify({'status': 'error', 'message': 'Missing image'}), 400

    today = datetime.datetime.utcnow().date()
    existing = Attendance.query.filter(
        Attendance.student_id == current_user.id,
        db.func.date(Attendance.timestamp) == today
    ).first()

    if existing:
        return jsonify({'status': 'exists', 'message': '✅ Already marked attendance today.'})

    img_b64 = data['image'].split(',', 1)[1]
    img_bytes = base64.b64decode(img_b64)
    temp_path = 'temp_capture.jpg'
    with open(temp_path, 'wb') as f:
        f.write(img_bytes)

    os.makedirs('faces', exist_ok=True)
    ref_path = os.path.join('faces', f"{current_user.name}.jpg")

    if not os.path.exists(ref_path):
        os.replace(temp_path, ref_path)
        return jsonify({'status': 'registered', 'message': 'Face registered successfully. Please login again.'})

    try:
        result = DeepFace.verify(temp_path, ref_path, model_name='Facenet', enforce_detection=False)
        if result['verified']:
            new_record = Attendance(student_id=current_user.id, timestamp=datetime.datetime.utcnow())
            db.session.add(new_record)
            db.session.commit()

            try:
                engine = pyttsx3.init()
                engine.say(f"Present {current_user.name}")
                engine.runAndWait()
            except:
                pass

            return jsonify({'status': 'success', 'message': '✅ Attendance marked successfully!'})
        else:
            return jsonify({'status': 'fail', 'message': '❌ Face not matched!'})
    except Exception as e:
        print("Error:", e)
        return jsonify({'status': 'error', 'message': str(e)})
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))
        
        


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
