from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from app import firebase_service
from datetime import datetime

bp = Blueprint('main', __name__)

# ==========================================
# AUTHENTICATION ROUTES
# ==========================================

@bp.route('/')
def index():
    return redirect(url_for('main.login'))

@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        id_token = request.form.get('id_token')
        
        if not id_token:
            return "Missing id_token from client. Login failed.", 400

        # 1. Verify Token (return real error if it fails)
        decoded_token, verify_error = firebase_service.verify_token(id_token)

        if decoded_token:
            uid = decoded_token['uid']
            
            # 2. Role Fail-safe: Check Token -> Then Database -> Then Default
            role = decoded_token.get('role')
            if not role:
                user_doc = firebase_service.db.collection('users').document(uid).get()
                if user_doc.exists:
                    role = user_doc.to_dict().get('role', 'student')
                else:
                    role = 'student'
            
            # Normalize role for internal logic (remove spaces)
            role = str(role).replace(" ", "").lower()

            # 3. Create Session
            session['user'] = {
                'uid': uid,
                'email': decoded_token.get('email'),
                'role': role
            }
            return redirect(url_for('main.dashboard'))
        
        # Return the actual verification error so we can fix the real cause.
        return f"Authentication Failed: {verify_error}", 401

    return render_template('auth.html', mode='login')

@bp.route('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('main.login'))

@bp.route('/debug/firebase')
def debug_firebase():
    """Debug endpoint to confirm which service account key is loaded."""
    info = getattr(firebase_service, "cred_info", None) or {}
    return jsonify({
        "server_utc": datetime.utcnow().isoformat() + "Z",
        "cred_path": getattr(firebase_service, "cred_path", None),
        "project_id": info.get("project_id"),
        "client_email": info.get("client_email"),
        "private_key_id": info.get("private_key_id"),
    })


# ==========================================
# CORE DASHBOARD LOGIC
# ==========================================

@bp.route('/dashboard')
def dashboard():
    if 'user' not in session:
        return redirect(url_for('main.login'))
    
    role = session['user'].get('role', 'student')
    email = session['user'].get('email')
    
    try:
        # --- TEACHER VIEW ---
        if role == 'teacher':
            students_data = firebase_service.get_all_students_data()
            total_students = len(students_data)
            
            # Risk Logic: Marks < 50 OR Attendance < 75%
            at_risk = 0
            for s in students_data:
                try:
                    marks = int(s.get('internal_marks', 0) or 0)
                    attn = int(s.get('attendance_pct', 0) or 0)
                    if marks < 50 or attn < 75:
                        at_risk += 1
                except (ValueError, TypeError):
                    continue
            
            stats = {'total_students': total_students, 'at_risk': at_risk}
            return render_template('teacher_dashboard.html', user=session['user'], stats=stats)
            
        # --- ADMIN VIEW ---
        elif role == 'admin':
            users = firebase_service.get_all_users()
            total_users = len(users)
            return render_template('admin_dashboard.html', user=session['user'], total_users=total_users)
            
        # --- DEPT STAFF VIEW ---
        elif role == 'deptstaff':
            dept = session['user'].get('department')
            users = firebase_service.get_users_by_dept(dept)
            return render_template('dept_staff/dashboard.html', user=session['user'], total_users=len(users), department=dept)
            
        # --- STUDENT VIEW ---
        else:
            history = firebase_service.get_student_history(email)
            
            if not history:
                student_data = {
                    'attendance_pct': 0, 'internal_marks': 0, 
                    'study_hours': 0, 'predicted_grade': 'N/A'
                }
            else:
                # Calculate Averages for display
                total_marks = sum(float(h.get('internal_marks', 0) or 0) for h in history)
                total_attn = sum(float(h.get('attendance_pct', 0) or 0) for h in history)
                count = len(history)
                
                avg_marks = round(total_marks / count, 1)
                avg_attn = round(total_attn / count, 1)
                latest = history[-1] # Assuming sorted by date in Service
                
                # Simple Prediction Algorithm (Phase 1)
                score = (avg_marks * 0.7) + (avg_attn * 0.3)
                if score >= 90: grade = 'A+'
                elif score >= 80: grade = 'A'
                elif score >= 70: grade = 'B'
                elif score >= 60: grade = 'C'
                elif score >= 50: grade = 'D'
                else: grade = 'F'
                
                student_data = {
                    'attendance_pct': avg_attn,
                    'internal_marks': avg_marks,
                    'study_hours': latest.get('study_hours', 0),
                    'predicted_grade': grade,
                    'assessment_date': latest.get('assessment_date')
                }
                
            return render_template('student_dashboard.html', 
                                 user=session['user'], 
                                 student=student_data, 
                                 history=history)

    except Exception as e:
        print(f"DASHBOARD ERROR: {e}")
        return f"System Error: {e}", 500


# ==========================================
# TEACHER ROUTES (DATA ENTRY)
# ==========================================

@bp.route('/teacher/add-student', methods=['GET'])
def teacher_add_student_view():
    if session.get('user', {}).get('role') != 'teacher':
         return redirect(url_for('main.login'))
         
    # Autocomplete helper
    all_users = firebase_service.get_all_users()
    student_emails = [u.get('email') for u in all_users if u.get('role') == 'student']
    
    return render_template('teacher/add_student.html', student_emails=student_emails)

@bp.route('/add-student', methods=['POST'])
def add_student():
    if session.get('user', {}).get('role') not in ['teacher', 'admin']:
         return redirect(url_for('main.login'))
         
    try:
        # Explicitly extract fields to ensure clean data types
        data = {
            'name': request.form.get('name'),
            'email': request.form.get('email'), # Important for linking to student account
            'attendance_pct': int(request.form.get('attendance_pct')),
            'internal_marks': int(request.form.get('internal_marks')),
            'study_hours': int(request.form.get('study_hours')),
            'assessment_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'added_by': session['user']['uid']
        }
        
        result = firebase_service.add_student_data(data)
        
        if result:
            flash('Student performance recorded successfully!', 'success')
        else:
            flash('Database Connection Error.', 'danger')

    except ValueError:
        flash('Invalid Input: Please ensure numeric fields are numbers.', 'danger')

    return redirect(url_for('main.teacher_add_student_view'))

@bp.route('/teacher/view-students')
def teacher_view_students():
    if session.get('user', {}).get('role') != 'teacher':
         return redirect(url_for('main.login'))
    
    students = firebase_service.get_all_students_data()
    return render_template('teacher/view_students.html', students=students)

@bp.route('/teacher/student/<doc_id>/delete', methods=['POST'])
def teacher_delete_student(doc_id):
    if session.get('user', {}).get('role') != 'teacher':
         return jsonify({'success': False, 'message': 'Unauthorized'}), 403
         
    if firebase_service.delete_student_data(doc_id):
         return jsonify({'success': True, 'message': 'Record deleted.'})
    else:
         return jsonify({'success': False, 'message': 'Delete failed.'}), 500


# ==========================================
# ADMIN ROUTES (USER MANAGEMENT)
# ==========================================

@bp.route('/admin/add-user', methods=['GET', 'POST'])
def admin_add_user():
    if session.get('user', {}).get('role') != 'admin':
         return redirect(url_for('main.login'))
         
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        role = request.form.get('role')
        department = request.form.get('department')
        
        if firebase_service.create_user(email, password, role, department):
            flash(f'User {email} created successfully as {role} in {department}.', 'success')
        else:
            flash('Failed to create user. Email might be duplicate.', 'danger')
            
    return render_template('admin/add_user.html')

@bp.route('/admin/users')
def admin_users():
    if session.get('user', {}).get('role') != 'admin':
         return redirect(url_for('main.login'))
    
    users = firebase_service.get_all_users()
    return render_template('admin/users.html', users=users)

@bp.route('/admin/stats')
def admin_stats():
    if session.get('user', {}).get('role') != 'admin':
         return redirect(url_for('main.login'))
    
    # User Stats
    users = firebase_service.get_all_users()
    total_users = len(users)
    total_students_users = len([u for u in users if u.get('role') == 'student'])
    total_teachers = len([u for u in users if u.get('role') == 'teacher'])
    
    # Performance Stats
    students_data = firebase_service.get_all_students_data()
    if students_data:
        avg_attendance = sum(int(s.get('attendance_pct', 0)) for s in students_data) / len(students_data)
        # Dummy pass rate calculation for now based on internal marks > 40
        pass_count = len([s for s in students_data if int(s.get('internal_marks', 0)) >= 40])
        pass_rate = (pass_count / len(students_data)) * 100
    else:
        avg_attendance = 0
        pass_rate = 0
    
    stats = {
        'total_users': total_users,
        'total_students': total_students_users,
        'total_teachers': total_teachers,
        'avg_attendance': round(avg_attendance, 1),
        'pass_rate': round(pass_rate, 1)
    }
    
    return render_template('admin/stats.html', stats=stats)

@bp.route('/admin/user/<uid>/edit', methods=['GET', 'POST'])
def admin_edit_user(uid):
    if session.get('user', {}).get('role') != 'admin':
         return redirect(url_for('main.login'))
         
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        if firebase_service.update_user(uid, email, password):
            flash('User updated successfully.', 'success')
            return redirect(url_for('main.admin_users'))
        else:
            flash('Error updating user.', 'danger')
            
    # For GET, we'd ideally fetch the single user, but we can filter from all for now
    users = firebase_service.get_all_users()
    user_to_edit = next((u for u in users if u['uid'] == uid), None)
    return render_template('admin/edit_user.html', user=user_to_edit)

@bp.route('/admin/user/<uid>/delete', methods=['POST'])
def admin_delete_user(uid):
    if session.get('user', {}).get('role') != 'admin':
         return jsonify({'success': False, 'message': 'Unauthorized'}), 403
         
    if firebase_service.delete_user(uid):
        return jsonify({'success': True, 'message': 'User deleted successfully.'})
    else:
        return jsonify({'success': False, 'message': 'Error deleting user.'}), 500

@bp.route('/teacher/student/<doc_id>/edit', methods=['GET', 'POST'])
def teacher_edit_student(doc_id):
    if session.get('user', {}).get('role') != 'teacher':
         return redirect(url_for('main.login'))
         
    # Handle POST update
    if request.method == 'POST':
        data = {
            'email': request.form.get('email'),
            'name': request.form.get('name'),
            'attendance_pct': request.form.get('attendance_pct'),
            'internal_marks': request.form.get('internal_marks'),
            'study_hours': request.form.get('study_hours'),
            'assessment_date': request.form.get('assessment_date')
        }
        if firebase_service.update_student_data(doc_id, data):
            flash('Record updated successfully.', 'success')
            return redirect(url_for('main.teacher_view_students'))
        else:
            flash('Error updating record.', 'danger')
            
    # Handle GET view
    all_students = firebase_service.get_all_students_data()
    student = next((s for s in all_students if s['id'] == doc_id), None)
    
    return render_template('teacher/edit_student.html', student=student)

# ==========================================
# DEPT STAFF ROUTES
# ==========================================

@bp.route('/deptstaff/manage-users')
def dept_staff_users():
    if session.get('user', {}).get('role') != 'deptstaff':
         return redirect(url_for('main.login'))
    
    dept = session['user'].get('department')
    users = firebase_service.get_users_by_dept(dept)
    return render_template('dept_staff/users.html', users=users, department=dept)

@bp.route('/deptstaff/add-user', methods=['GET', 'POST'])
def dept_staff_add_user():
    user_role = session.get('user', {}).get('role')
    if user_role != 'deptstaff':
         return redirect(url_for('main.login'))
         
    dept = session['user'].get('department')
    
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        role = request.form.get('role') # Should restricted to teacher/student?
        
        # Staff can only create users for their department
        if firebase_service.create_user(email, password, role, dept):
            flash(f'User {email} created successfully for {dept}.', 'success')
        else:
            flash('Failed to create user.', 'danger')
            
    return render_template('dept_staff/add_user.html', department=dept)

@bp.route('/deptstaff/stats')
def dept_staff_stats():
    if session.get('user', {}).get('role') != 'deptstaff':
         return redirect(url_for('main.login'))
         
    dept = session['user'].get('department')
    users = firebase_service.get_users_by_dept(dept)
    students_data = firebase_service.get_students_data_by_dept(dept)
    
    stats = {
        'total_users': len(users),
        'total_students': len([u for u in users if u.get('role') == 'student']),
        'total_teachers': len([u for u in users if u.get('role') == 'teacher']),
        'department': dept
    }
    
    return render_template('dept_staff/stats.html', stats=stats)