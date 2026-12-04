from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from functools import wraps
from dotenv import load_dotenv
load_dotenv()  

from database.db_setup import initialize_database, seed_sample_data, get_db_connection
from agents.appointment_agent import *
from agents.inventory_agent import (
    predict_stock_needs, approve_restock, get_inventory_stats,
    add_inventory_item, update_stock_level, get_all_inventory
)
from agents.patient_flow_agent import (
    get_all_beds, get_patient_flow_stats, get_ward_summary,
    allocate_bed, discharge_patient, allocate_bed_ai
)
from agents.diagnostic_agent import *
from utils.email_sender import send_notification_email
from utils.gemini_chatbot import get_chatbot_response, get_simple_response
from agents.chat_agent import process_chat_message
from utils.scheduler import init_scheduler
from datetime import datetime, timedelta
import os
import re
import logging
from otp_service import create_and_store_otp, verify_otp
from utils.email_sender import send_email
from utils.groq_summarizer import generate_soap_draft


logging.basicConfig(level=logging.INFO)

app = Flask(__name__)
app.secret_key = 'hospital_secret_key_2024'

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user' not in session:
                return redirect(url_for('login'))
            if session.get('role') not in allowed_roles:
                return jsonify({'success': False, 'message': 'Access denied'}), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator

@app.before_request
def update_last_active():
    if 'user_id' in session:
        try:
            conn = get_db_connection()
            conn.execute('UPDATE users SET last_active = ? WHERE id = ?', 
                        (datetime.now(), session['user_id']))
            conn.commit()
            conn.close()
        except Exception:
            pass # Fail silently if DB not ready or other issue

@app.route('/')
def landing():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        data = request.get_json()
        username = data.get('username')
        role = data.get('role')
        otp = data.get('otp')
        
        if not username or not role or not otp:
             return jsonify({'success': False, 'message': 'Missing required fields'}), 400

        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ? AND role = ?', 
                          (username, role)).fetchone()
        conn.close()
        
        if not user:
            return jsonify({'success': False, 'message': 'Invalid username or role'}), 401
            
        # Verify the OTP
        is_valid, message = verify_otp(user['id'], otp)
        
        if is_valid:
            session['user'] = username
            session['role'] = user['role']
            session['user_id'] = user['id']
            session['full_name'] = user['full_name']
            
            if user['role'] == 'Administrator':
                redirect_url = '/admin-dashboard'
            elif user['role'] == 'Doctor':
                redirect_url = '/doctor-dashboard'
            elif user['role'] == 'Lab':
                redirect_url = '/lab-dashboard'
            else:
                redirect_url = '/dashboard'
            
            return jsonify({'success': True, 'message': 'Login successful', 'redirect': redirect_url})
        else:
            return jsonify({'success': False, 'message': message}), 401
    
    return render_template('login.html')

@app.route('/api/auth/send-otp', methods=['POST'])
def send_login_otp():
    data = request.get_json()
    username = data.get('username')
    role = data.get('role')

    if not username or not role:
        return jsonify({
            'success': False,
            'message': 'Username and role are required'
        }), 400

    conn = get_db_connection()
    user = conn.execute(
        'SELECT id, email, full_name FROM users WHERE username = ? AND role = ?',
        (username, role)
    ).fetchone()
    conn.close()

    if not user:
        return jsonify({
            'success': False,
            'message': 'User not found.'
        }), 404

    if not user['email']:
        return jsonify({
            'success': False,
            'message': 'No registered email found for this user.'
        }), 400

    otp_code = create_and_store_otp(
        user['id'],
        expiration_minutes=10
    )

    if not otp_code:
        return jsonify({
            'success': False,
            'message': 'Failed to generate OTP.'
        }), 500

    subject = "Your MediCore AI Login OTP"

    body = (
        f"Hello {user['full_name']},\n\n"
        f"Your One-Time Password (OTP) for secure login is:\n\n"
        f"    {otp_code}\n\n"
        f"This code is valid for 10 minutes. Please do not share it with anyone.\n\n"
        f"MediCore AI Security Team"
    )

    result = send_email(
        user['email'],
        subject,
        body
    )

    if result.get('success'):
        return jsonify({
            'success': True,
            'message': 'OTP sent successfully'
        })

    return jsonify({
        'success': False,
        'message': 'Failed to send email. Please try again.'
    }), 500

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        data = request.get_json()
        username = data.get('username')
        password = data.get('password')
        email = data.get('email')
        role = 'Patient'
        full_name = data.get('full_name')
        contact = data.get('contact')
        
        conn = get_db_connection()
        
        existing = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        if existing:
            conn.close()
            return jsonify({'success': False, 'message': 'Username already exists'}), 400
        
        cursor = conn.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                    (username, password, email, role, full_name, contact))
        user_id = cursor.lastrowid
        
        patient_id_str = f"p{user_id}"
        conn.execute('''INSERT INTO patients (name, contact, patient_id, user_id) 
                       VALUES (?, ?, ?, ?)''',
                    (full_name, contact, patient_id_str, user_id))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Registration successful'})
    
    return render_template('signup.html')

@app.route('/api/admin/create-doctor', methods=['POST'])
@login_required
@role_required('Administrator')
def create_doctor_account():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    email = data.get('email')
    full_name = data.get('full_name')
    department = data.get('department')
    license_number = data.get('license_number')
    specialization = data.get('specialization')
    
    conn = get_db_connection()
    try:
        cursor = conn.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                    (username, password, email, 'Doctor', full_name, 'Unknown'))
        user_id = cursor.lastrowid
        
        conn.execute('''INSERT INTO doctors (name, department, email, schedule, user_id, license_number, specialization) 
                       VALUES (?, ?, ?, ?, ?, ?, ?)''',
                    (full_name, department, email, 'Mon-Fri 09:00-17:00', user_id, license_number, specialization))
        
        conn.commit()
        return jsonify({'success': True, 'message': 'Doctor account created successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
@role_required('Patient')
def dashboard():
    return render_template('dashboard.html', 
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/doctor-dashboard')
@login_required
@role_required('Doctor')
def doctor_dashboard():
    return render_template('doctor.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/admin-dashboard')
@login_required
@role_required('Administrator')
def admin_dashboard():
    return render_template('admin.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/lab-dashboard')
@login_required
@role_required('Lab', 'Administrator')
def lab_dashboard():
    return render_template('lab.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/api/admin/create-lab', methods=['POST'])
@login_required
@role_required('Administrator')
def create_lab_account():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    email = data.get('email')
    full_name = data.get('full_name')
    
    conn = get_db_connection()
    try:
        cursor = conn.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                    (username, password, email, 'Lab', full_name, 'Unknown'))
        conn.commit()
        return jsonify({'success': True, 'message': 'Lab account created successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()

@app.route('/appointment')
@login_required
def appointment_page():
    return render_template('appointment.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/inventory')
@login_required
@role_required('Administrator', 'Doctor')
def inventory_page():
    return render_template('inventory.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/patient-flow')
@login_required
@role_required('Administrator', 'Doctor')
def patient_flow_page():
    return render_template('patient_flow.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/diagnostics')
@login_required
def diagnostics_page():
    return render_template('diagnostic.html',
                         user_name=session.get('full_name'),
                         role=session.get('role'))

@app.route('/api/appointments', methods=['GET'])
@login_required
def get_appointments():
    role = session.get('role')
    user_id = session.get('user_id')
    appointments = get_all_appointments(role=role, user_id=user_id)
    return jsonify([dict(a) for a in appointments])

@app.route('/api/appointments/stats', methods=['GET'])
@login_required
def appointment_stats():
    role = session.get('role')
    user_id = session.get('user_id')
    stats = get_appointment_stats(role=role, user_id=user_id)
    return jsonify(stats)

@app.route('/api/appointments/create', methods=['POST'])
@login_required
def create_appointment_api():
    data = request.get_json()
    
    if session.get('role') == 'Patient':
        conn = get_db_connection()
        patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (session.get('user_id'),)).fetchone()
        conn.close()
        if patient:
            data['patient_id'] = patient['id']
    
    result = create_appointment(
        data['patient_id'],
        data['doctor_id'],
        data['appointment_date'],
        data['appointment_time'],
        data.get('patient_name'),
        user_id=session.get('user_id')
    )
    
    if result.get('requires_email'):
        send_notification_email(result)
    
    return jsonify(result)

@app.route('/api/appointments/doctors', methods=['GET'])
@login_required
def get_doctors():
    doctors = get_doctors_list()
    return jsonify([dict(d) for d in doctors])

@app.route('/api/appointments/<int:appointment_id>', methods=['DELETE'])
@login_required
def delete_appointment(appointment_id):
    try:
        role = session.get('role')
        user_id = session.get('user_id')
        
        conn = get_db_connection()
        
        if role == 'Patient':
            patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
            if not patient:
                conn.close()
                return jsonify({'success': False, 'message': 'Patient not found'}), 403
            
            appointment = conn.execute('SELECT * FROM appointments WHERE id = ? AND patient_id = ?', 
                                      (appointment_id, patient['id'])).fetchone()
            if not appointment:
                conn.close()
                return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        
        conn.execute('DELETE FROM appointments WHERE id = ?', (appointment_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Appointment cancelled'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/appointments/<int:appointment_id>/status', methods=['PUT'])
@login_required
@role_required('Doctor', 'Administrator')
def update_appointment_status(appointment_id):
    data = request.get_json()
    new_status = data.get('status')
    if new_status not in ('Scheduled', 'Completed', 'Pending Confirmation', 'Cancelled'):
        return jsonify({'success': False, 'message': 'Invalid status'}), 400
    try:
        conn = get_db_connection()
        # Doctors can only update their own appointments
        if session.get('role') == 'Doctor':
            doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
            appt = conn.execute('SELECT * FROM appointments WHERE id = ? AND doctor_id = ?',
                                (appointment_id, doctor['id'])).fetchone()
            if not appt:
                conn.close()
                return jsonify({'success': False, 'message': 'Appointment not found or unauthorized'}), 403
        conn.execute('UPDATE appointments SET status = ? WHERE id = ?', (new_status, appointment_id))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': f'Status updated to {new_status}'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/appointments/<int:appointment_id>/summarize', methods=['POST'])
@login_required
@role_required('Doctor')
def summarize_appointment(appointment_id):
    data = request.get_json()
    raw_notes = data.get('raw_notes')
    
    if not raw_notes:
        return jsonify({'success': False, 'message': 'No raw notes provided'}), 400

    conn = get_db_connection()
    doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
    appt = conn.execute('SELECT * FROM appointments WHERE id = ? AND doctor_id = ?', (appointment_id, doctor['id'])).fetchone()
    conn.close()

    if not appt:
        return jsonify({'success': False, 'message': 'Appointment not found or unauthorized access'}), 403

    try:
        draft = generate_soap_draft(raw_notes)
        return jsonify({'success': True, 'draft': draft})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/appointments/<int:appointment_id>/soap/save', methods=['POST'])
@login_required
@role_required('Doctor')
def save_soap(appointment_id):
    data = request.get_json()
    conn = get_db_connection()
    doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
    appt = conn.execute('SELECT * FROM appointments WHERE id = ? AND doctor_id = ?', (appointment_id, doctor['id'])).fetchone()

    if not appt:
        conn.close()
        return jsonify({'success': False, 'message': 'Appointment not found or unauthorized'}), 403

    try:
        existing = conn.execute('SELECT id FROM soap_notes WHERE appointment_id = ?', (appointment_id,)).fetchone()
        if existing:
            conn.execute('''
                UPDATE soap_notes
                SET raw_notes=?, subjective=?, objective=?, assessment=?, plan=?, is_finalized=1
                WHERE appointment_id=?
            ''', (data.get('raw_notes'), data.get('subjective'), data.get('objective'), data.get('assessment'), data.get('plan'), appointment_id))
        else:
            conn.execute('''
                INSERT INTO soap_notes (appointment_id, patient_id, doctor_id, raw_notes, subjective, objective, assessment, plan, is_finalized)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            ''', (appointment_id, appt['patient_id'], doctor['id'], data.get('raw_notes'), data.get('subjective'), data.get('objective'), data.get('assessment'), data.get('plan')))

        conn.commit()
        return jsonify({'success': True, 'message': 'SOAP note saved and finalized'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/inventory', methods=['GET'])
@login_required
@role_required('Administrator', 'Doctor')
def get_inventory():
    inventory = get_all_inventory()
    return jsonify([dict(i) for i in inventory])

@app.route('/api/inventory/stats', methods=['GET'])
@login_required
@role_required('Administrator', 'Doctor')
def inventory_stats():
    stats = get_inventory_stats()
    return jsonify(stats)

@app.route('/api/inventory/add', methods=['POST'])
@login_required
@role_required('Administrator')
def add_inventory():
    data = request.get_json()
    result = add_inventory_item(
        data['item_name'],
        data['category'],
        data['stock_level'],
        data['unit'],
        data['supplier'],
        data['expiry_date']
    )
    return jsonify(result)

@app.route('/api/inventory/update', methods=['POST'])
@login_required
@role_required('Administrator')
def update_inventory():
    data = request.get_json()
    result = update_stock_level(data['item_id'], data['new_stock_level'])
    return jsonify(result)

@app.route('/api/inventory/predict', methods=['POST'])
@login_required
@role_required('Administrator')
def predict_inventory():
    updates = predict_stock_needs()
    return jsonify({'success': True, 'updates': updates})

@app.route('/api/inventory/approve', methods=['POST'])
@login_required
@role_required('Administrator')
def approve_inventory():
    data = request.get_json()
    result = approve_restock(data['item_id'])
    return jsonify(result)

@app.route('/api/inventory/create', methods=['POST'])
@login_required
@role_required('Administrator')
def create_inventory_item():
    data = request.get_json()
    try:
        conn = get_db_connection()
        conn.execute('''
            INSERT INTO inventory (item_name, category, stock_level, unit, supplier, expiry_date, status, ai_prediction, last_updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            data['item_name'],
            data['category'],
            int(data['stock_level']),
            data['unit'],
            data['supplier'],
            data.get('expiry_date'),
            'In Stock' if int(data['stock_level']) > 100 else 'Low Stock' if int(data['stock_level']) > 50 else 'Critical',
            'Urgent reorder recommended' if int(data['stock_level']) < 50 else '-',
            datetime.now().strftime('%Y-%m-%d')
        ))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Item added successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/inventory/<int:item_id>', methods=['DELETE'])
@login_required
@role_required('Administrator')
def delete_inventory_item(item_id):
    try:
        conn = get_db_connection()
        conn.execute('DELETE FROM inventory WHERE id = ?', (item_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Item deleted'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/inventory/<int:item_id>/update', methods=['PUT'])
@login_required
@role_required('Administrator')
def update_inventory_stock(item_id):
    data = request.get_json()
    try:
        conn = get_db_connection()
        new_stock = int(data['stock_level'])
        status = 'In Stock' if new_stock > 100 else 'Low Stock' if new_stock > 50 else 'Critical'
        conn.execute('UPDATE inventory SET stock_level = ?, status = ? WHERE id = ?', (new_stock, status, item_id))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Stock updated'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/patient-flow/beds', methods=['GET'])
@login_required
@role_required('Administrator', 'Doctor')
def get_beds():
    beds = get_all_beds()
    return jsonify([dict(b) for b in beds])

@app.route('/api/patient-flow/stats', methods=['GET'])
@login_required
@role_required('Administrator', 'Doctor')
def patient_flow_stats():
    stats = get_patient_flow_stats()
    return jsonify(stats)

@app.route('/api/patient-flow/ward-summary', methods=['GET'])
@login_required
@role_required('Administrator', 'Doctor')
def ward_summary():
    summary = get_ward_summary()
    return jsonify(summary)

@app.route('/api/patient-flow/allocate', methods=['POST'])
@login_required
@role_required('Administrator', 'Doctor')
def allocate_bed_api():
    data = request.get_json()
    result = allocate_bed(
        data['bed_id'],
        data.get('patient_id'),
        data.get('estimated_discharge'),
        ai_triggered=True
    )
    return jsonify(result)

@app.route('/api/patient-flow/<int:bed_id>/discharge', methods=['POST'])
@login_required
@role_required('Administrator', 'Doctor')
def discharge_patient_api(bed_id):
    try:
        conn = get_db_connection()
        conn.execute('''
            UPDATE beds 
            SET status = 'Available', patient_name = NULL, admitted_date = NULL, estimated_discharge = NULL, ai_insight = NULL, patient_id = NULL
            WHERE id = ?
        ''', (bed_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Patient discharged'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/admin/add-bed', methods=['POST'])
@login_required
@role_required('Administrator')
def add_bed_api():
    data = request.get_json()
    try:
        conn = get_db_connection()
        conn.execute('INSERT INTO beds (ward_name, bed_number, status) VALUES (?, ?, ?)',
                    (data['ward_name'], data['bed_number'], 'Available'))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Bed added successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/admin/online-doctors', methods=['GET'])
@login_required
@role_required('Administrator')
def get_online_doctors():
    try:
        conn = get_db_connection()
        cutoff = datetime.now() - timedelta(minutes=5)
        online_users = conn.execute('SELECT id, full_name, role FROM users WHERE role = "Doctor" AND last_active > ?', 
                                  (cutoff,)).fetchall()
        online_data = []
        for u in online_users:
            doc = conn.execute('SELECT department FROM doctors WHERE user_id = ?', (u['id'],)).fetchone()
            dept = doc['department'] if doc else 'General'
            online_data.append({
                'name': u['full_name'],
                'department': dept,
                'status': 'Online'
            })
        conn.close()
        return jsonify(online_data)
    except Exception as e:
        print(f"Error fetching online doctors: {e}")
        return jsonify([])

@app.route('/api/diagnostics/tests', methods=['GET'])
@login_required
def get_tests():
    role = session.get('role')
    user_id = session.get('user_id')
    tests = get_all_lab_tests(role=role, user_id=user_id)
    return jsonify([dict(t) for t in tests])

@app.route('/api/diagnostics/stats', methods=['GET'])
@login_required
def diagnostic_stats():
    role = session.get('role')
    user_id = session.get('user_id')
    stats = get_diagnostic_stats(role=role, user_id=user_id)
    return jsonify(stats)

@app.route('/api/diagnostics/add', methods=['POST'])
@login_required
@role_required('Doctor', 'Administrator')
def add_test():
    data = request.get_json()
    doctor_id = None
    if session.get('role') == 'Doctor':
        conn = get_db_connection()
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session.get('user_id'),)).fetchone()
        conn.close()
        if doctor:
            doctor_id = doctor['id']
    
    result = add_lab_test(data['patient_id'], data['test_type'], doctor_id=doctor_id)
    return jsonify(result)

@app.route('/api/diagnostics/update', methods=['POST'])
@login_required
@role_required('Doctor', 'Administrator')
def update_test():
    data = request.get_json()
    result = update_test_status(
        data['test_id'],
        data['status'],
        data['flags'],
        data['ai_analysis'],
        data['confidence']
    )
    return jsonify(result)

@app.route('/api/diagnostics/upload', methods=['POST'])
@login_required
def upload_report_api():
    data = request.get_json()
    result = upload_test_report(
        data['test_id'],
        data['report_content'],
        data.get('is_critical', False)
    )
    return jsonify(result)

@app.route('/api/diagnostics/create', methods=['POST'])
@login_required
@role_required('Doctor', 'Administrator')
def create_lab_test():
    data = request.get_json()
    try:
        conn = get_db_connection()
        
        patient = conn.execute('SELECT name FROM patients WHERE id = ?', (data['patient_id'],)).fetchone()
        patient_name = patient['name'] if patient else data.get('patient_name', 'Unknown')
        
        doctor_id = None
        if session.get('role') == 'Doctor':
            doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session.get('user_id'),)).fetchone()
            if doctor:
                doctor_id = doctor['id']
        
        conn.execute('''
            INSERT INTO lab_tests (patient_id, patient_name, test_type, test_date, status, flags, ai_analysis, confidence, doctor_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            data['patient_id'],
            patient_name,
            data['test_type'],
            data['test_date'],
            'Processing',
            'Normal',
            'Test in progress',
            85,
            doctor_id
        ))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Test added successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/diagnostics/<int:test_id>/update', methods=['PUT'])
@login_required
@role_required('Doctor', 'Administrator')
def update_lab_test_status(test_id):
    data = request.get_json()
    try:
        conn = get_db_connection()
        conn.execute('''
            UPDATE lab_tests 
            SET status = ?, flags = ?, ai_analysis = ?, confidence = ?
            WHERE id = ?
        ''', (data['status'], data.get('flags', 'Normal'), data.get('ai_analysis', ''), data.get('confidence', 90), test_id))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Test updated'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/diagnostics/report/<int:test_id>', methods=['GET'])
@login_required
def get_report(test_id):
    report = generate_report(test_id)
    if report:
        return jsonify(report)
    return jsonify({'error': 'Report not found'}), 404

@app.route('/api/user-role')
@login_required
def get_user_role():
    return jsonify({'role': session.get('role')})

@app.route('/medical-history')
@login_required
def medical_history_page():
    conn = get_db_connection()
    target_patient_id = request.args.get('patient_id')
    role = session.get('role')
    
    if role == 'Patient':
        patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (session['user_id'],)).fetchone()
        if patient:
            target_patient_id = patient['id']
            
    conn.close()
    return render_template('medical_history.html', 
                           user_name=session.get('full_name'),
                           role=session.get('role'),
                           patient_id=target_patient_id or '')

@app.route('/api/patients/<int:patient_id>/history', methods=['GET'])
@login_required
def get_patient_history(patient_id):
    role = session.get('role')
    user_id = session.get('user_id')
    conn = get_db_connection()
    
    if role == 'Patient':
        patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
        if not patient or patient['id'] != patient_id:
            conn.close()
            return jsonify({'success': False, 'message': 'Unauthorized access to medical records'}), 403
    elif role not in ('Doctor', 'Administrator'):
        conn.close()
        return jsonify({'success': False, 'message': 'Unauthorized role'}), 403

    appointments = conn.execute('SELECT * FROM appointments WHERE patient_id = ?', (patient_id,)).fetchall()
    lab_tests = conn.execute('SELECT * FROM lab_tests WHERE patient_id = ?', (patient_id,)).fetchall()
    prescriptions = conn.execute('''
        SELECT p.*, d.name as doctor_name 
        FROM prescriptions p 
        LEFT JOIN doctors d ON p.doctor_id = d.id 
        WHERE p.patient_id = ?
    ''', (patient_id,)).fetchall()
    clinical_notes = conn.execute('''
        SELECT c.*, d.name as doctor_name 
        FROM clinical_notes c 
        LEFT JOIN doctors d ON c.doctor_id = d.id 
        WHERE c.patient_id = ?
    ''', (patient_id,)).fetchall()
    soap_notes = conn.execute('''
        SELECT s.*, d.name as doctor_name
        FROM soap_notes s
        LEFT JOIN doctors d ON s.doctor_id = d.id
        WHERE s.patient_id = ? AND s.is_finalized = 1
    ''', (patient_id,)).fetchall()
    
    conn.close()
    history = []
    
    def parse_dt(d_str, t_str=None):
        if not t_str: t_str = "12:00 AM"
        try: return datetime.strptime(f"{d_str} {t_str}", "%Y-%m-%d %I:%M %p")
        except ValueError:
            try: return datetime.strptime(f"{d_str} {t_str}", "%Y-%m-%d %H:%M")
            except ValueError:
                try: return datetime.strptime(d_str, "%Y-%m-%d")
                except ValueError: return datetime.min

    for a in appointments:
        history.append({
            'type': 'appointment',
            'date': a['appointment_date'],
            '_dt': parse_dt(a['appointment_date'], a['appointment_time']),
            'doctor': a['doctor_name'],
            'details': f"Department: {a['department']}",
            'status': a['status'],
            'raw_data': dict(a)
        })
        
    for lt in lab_tests:
        history.append({
            'type': 'lab_test',
            'date': lt['test_date'],
            '_dt': parse_dt(lt['test_date']),
            'doctor': 'Lab Technician',
            'details': f"Test: {lt['test_type']}",
            'status': lt['status'],
            'raw_data': dict(lt)
        })
        
    for p in prescriptions:
        history.append({
            'type': 'prescription',
            'date': p['date'],
            '_dt': parse_dt(p['date']),
            'doctor': p['doctor_name'],
            'details': f"Medication: {p['medication']}\nDosage: {p['dosage']}\nInstructions: {p['instructions']}",
            'status': 'Prescribed',
            'raw_data': dict(p)
        })
        
    for cn in clinical_notes:
        history.append({
            'type': 'clinical_note',
            'date': cn['date'],
            '_dt': parse_dt(cn['date']),
            'doctor': cn['doctor_name'],
            'details': cn['notes'],
            'status': 'Recorded',
            'raw_data': dict(cn)
        })

    for sn in soap_notes:
        history.append({
            'type': 'soap_note',
            'date': sn['created_at'][:10] if sn['created_at'] else datetime.now().strftime('%Y-%m-%d'),
            '_dt': parse_dt(
                sn['created_at'][:10]
                if sn['created_at']
                else datetime.now().strftime('%Y-%m-%d')
            ),
            'doctor': sn['doctor_name'],
            'details': (
                f"Subjective: {sn['subjective'] or '—'}\n"
                f"Objective: {sn['objective'] or '—'}\n"
                f"Assessment: {sn['assessment'] or '—'}\n"
                f"Plan: {sn['plan'] or '—'}"
            ),
            'status': 'Finalized',
            'raw_data': dict(sn)
        })

    history.sort(key=lambda x: x['_dt'], reverse=True)    
    for h in history:
        del h['_dt']
        
    return jsonify({'success': True, 'history': history})

@app.route('/api/prescriptions/create', methods=['POST'])
@login_required
@role_required('Doctor', 'Administrator')
def create_prescription():
    data = request.get_json()
    conn = get_db_connection()
    try:
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
        doc_id = doctor['id'] if doctor else data.get('doctor_id')
        
        conn.execute('''
            INSERT INTO prescriptions (patient_id, doctor_id, appointment_id, medication, dosage, instructions, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (data['patient_id'], doc_id, data.get('appointment_id'), data['medication'], data['dosage'], data['instructions'], datetime.now().strftime('%Y-%m-%d')))
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/clinical-notes/create', methods=['POST'])
@login_required
@role_required('Doctor', 'Administrator')
def create_clinical_note():
    data = request.get_json()
    conn = get_db_connection()
    try:
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
        doc_id = doctor['id'] if doctor else data.get('doctor_id')
        
        conn.execute('''
            INSERT INTO clinical_notes (patient_id, doctor_id, appointment_id, notes, date)
            VALUES (?, ?, ?, ?, ?)
        ''', (data['patient_id'], doc_id, data.get('appointment_id'), data['notes'], datetime.now().strftime('%Y-%m-%d')))
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/chatbot', methods=['POST'])
@login_required
def chatbot():
    data = request.get_json()
    query = data.get('query')
    agent_type = data.get('agent_type')
    
    role = session.get('role')
    user_id = session.get('user_id')
    
    context = {}
    conn = get_db_connection()
    
    if agent_type == 'appointment':
        if role == 'Patient':
            patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
            if patient:
                appointments = conn.execute('SELECT * FROM appointments WHERE patient_id = ? ORDER BY appointment_date, appointment_time', 
                                          (patient['id'],)).fetchall()
            else:
                appointments = []
        elif role == 'Doctor':
            doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
            if doctor:
                appointments = conn.execute('SELECT * FROM appointments WHERE doctor_id = ? ORDER BY appointment_date, appointment_time', 
                                          (doctor['id'],)).fetchall()
            else:
                appointments = []
        else:
            appointments = conn.execute('SELECT * FROM appointments ORDER BY appointment_date, appointment_time').fetchall()
        
        doctors = conn.execute('SELECT * FROM doctors').fetchall()
        context = {
            'appointments': [dict(apt) for apt in appointments],
            'doctors': [dict(doc) for doc in doctors],
            'total_appointments': len(appointments),
            'available_doctors': len(doctors)
        }
    
    elif agent_type == 'inventory':
        inventory = conn.execute('SELECT * FROM inventory').fetchall()
        context = {
            'inventory': [dict(item) for item in inventory],
            'total_items': len(inventory),
            'low_stock': len([i for i in inventory if i['status'] in ['Low Stock', 'Critical']]),
            'critical': len([i for i in inventory if i['status'] == 'Critical'])
        }
    
    elif agent_type == 'patient_flow':
        beds = conn.execute('SELECT * FROM beds').fetchall()
        context = {
            'beds': [dict(bed) for bed in beds],
            'total_beds': len(beds),
            'available': len([b for b in beds if b['status'] == 'Available']),
            'occupied': len([b for b in beds if b['status'] == 'Occupied'])
        }
    
    elif agent_type == 'diagnostic':
        if role == 'Patient':
            patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
            if patient:
                tests = conn.execute('SELECT * FROM lab_tests WHERE patient_id = ?', (patient['id'],)).fetchall()
            else:
                tests = []
        elif role == 'Doctor':
            doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
            if doctor:
                tests = conn.execute('SELECT * FROM lab_tests WHERE doctor_id = ?', (doctor['id'],)).fetchall()
            else:
                tests = []
        else:
            tests = conn.execute('SELECT * FROM lab_tests').fetchall()
        
        context = {
            'tests': [dict(test) for test in tests],
            'total_tests': len(tests),
            'completed': len([t for t in tests if t['status'] == 'Completed']),
            'critical': len([t for t in tests if t['flags'] == 'Abnormal'])
        }
    
    conn.close()
    
    result = get_chatbot_response(query, context, agent_type)
    return jsonify(result)


# ── /api/chat — UPDATED with improved doctor name matching ───────────────────

@app.route('/api/chat', methods=['POST'])
@login_required
def chat():
    data = request.get_json() or {}
    message = (data.get('message') or '').strip()

    if not message:
        return jsonify({
            'success': False,
            'response': 'Please enter a message.'
        }), 400

    role = session.get('role')
    user_id = session.get('user_id')

    # ── Helpers ───────────────────────────────────────────────────────────────

    def normalize_name(text):
        """Lowercase, strip 'dr'/'dr.', punctuation, extra spaces."""
        text = text.lower()
        text = re.sub(r'\bdr\.?\b', '', text)       # remove 'dr' or 'dr.'
        text = re.sub(r'[^\w\s]', '', text)          # remove punctuation
        text = re.sub(r'\s+', ' ', text).strip()     # collapse spaces
        return text

    def name_tokens(text):
        """Return set of meaningful word tokens from a normalized name."""
        return set(w for w in normalize_name(text).split() if len(w) > 1)

    def find_doctor_by_name(requested_raw, conn):
        """
        Match requested name against DB doctor names using token overlap.
        ALL tokens in the request must appear in the doctor's name tokens.
        Returns the best doctor row or None.
        """
        req_tokens = name_tokens(requested_raw)
        if not req_tokens:
            return None

        all_doctors = conn.execute(
            'SELECT id, name, department, schedule FROM doctors'
        ).fetchall()

        best = None
        best_score = 0

        for d in all_doctors:
            db_tokens = name_tokens(d['name'])
            # Every requested token must be present in the db doctor's tokens
            if req_tokens.issubset(db_tokens):
                score = len(req_tokens)
                if score > best_score:
                    best = d
                    best_score = score

        return best

    def extract_date(text):
        """Return 'YYYY-MM-DD' string or None."""
        # ISO: 2026-08-24
        m = re.search(r'(\d{4}-\d{2}-\d{2})', text)
        if m:
            return m.group(1)
        # DD-MM-YYYY or DD/MM/YYYY
        m = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', text)
        if m:
            try:
                return datetime.strptime(
                    f"{m.group(1)}-{m.group(2)}-{m.group(3)}", '%d-%m-%Y'
                ).strftime('%Y-%m-%d')
            except ValueError:
                pass
        # "24 August 2026" or "24 Aug 2026"
        for fmt in ('%d %B %Y', '%d %b %Y'):
            m = re.search(
                r'(\d{1,2}\s+(?:January|February|March|April|May|June|July|'
                r'August|September|October|November|December|'
                r'Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4})',
                text, re.IGNORECASE
            )
            if m:
                try:
                    return datetime.strptime(m.group(1), fmt).strftime('%Y-%m-%d')
                except ValueError:
                    continue
        return None

    def extract_time(text):
        """Return 'HH:MM AM/PM' string or None."""
        # 11 AM, 11:30 AM, 11am, 2:30pm
        m = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(am|pm)', text, re.IGNORECASE)
        if m:
            hour   = int(m.group(1))
            minute = int(m.group(2) or 0)
            ampm   = m.group(3).upper()
            return f"{hour:02d}:{minute:02d} {ampm}"
        # 24-hour: 14:30
        m = re.search(r'\b(\d{2}):(\d{2})\b', text)
        if m:
            hour, minute = int(m.group(1)), int(m.group(2))
            ampm   = 'AM' if hour < 12 else 'PM'
            hour12 = hour if hour <= 12 else hour - 12
            hour12 = 12 if hour12 == 0 else hour12
            return f"{hour12:02d}:{minute:02d} {ampm}"
        return None

    def is_booking_intent(msg):
        """True if the message contains an appointment-booking keyword."""
        low = msg.lower()
        return (
            'book an appointment with' in low
            or 'book appointment with'  in low
            or 'appointment with'       in low
        )

    def extract_name_fragment(msg):
        """Strip booking keywords to isolate the doctor-name portion."""
        fragment = re.sub(
            r'(?i)(book\s+an?\s+appointment\s+with|appointment\s+with)',
            '', msg
        ).strip()
        return fragment

    # ── STEP 1 — Patient names a doctor ──────────────────────────────────────
    if role == 'Patient' and is_booking_intent(message):
        name_fragment = extract_name_fragment(message)

        conn = get_db_connection()
        patient = conn.execute(
            'SELECT id, name FROM patients WHERE user_id = ?', (user_id,)
        ).fetchone()

        if not patient:
            conn.close()
            return jsonify({'success': False, 'response': 'Patient profile not found.'})

        doctor = find_doctor_by_name(name_fragment, conn)
        conn.close()

        if not doctor:
            display = normalize_name(name_fragment).title() or name_fragment
            return jsonify({
                'success': True,
                'response': (
                    f"I could not find a doctor named **Dr. {display}**. "
                    "Please check the doctor's name and try again, or visit the "
                    "appointments page to choose from the full list."
                )
            })

        # If a booking is already in progress for the SAME doctor, don't reset it
        existing = session.get('appointment_booking')
        if existing and existing.get('doctor_id') == doctor['id']:
            return jsonify({
                'success': True,
                'response': (
                    f"I already have **{doctor['name']}** noted. "
                    "Please provide the **date and time**.\n"
                    "Example: 2026-09-15 11 AM"
                )
            })

        # New or different doctor — start/reset booking state
        session['appointment_booking'] = {
            'doctor_id':        doctor['id'],
            'doctor_name':      doctor['name'],
            'patient_id':       patient['id'],
            'patient_name':     patient['name'],
            'appointment_date': None,
        }

        return jsonify({
            'success': True,
            'response': (
                f"Sure! I can book an appointment with **{doctor['name']}** "
                f"({doctor['department']}).\n\n"
                f"Please provide your preferred **date and time** in one message.\n"
                f"Example: 2026-09-15 11 AM\n\n"
                f"Available schedule: {doctor['schedule']}"
            )
        })

    # ── STEPS 2 & 3 — Collect date then time (or both together) ──────────────
    booking = session.get('appointment_booking')

    if role == 'Patient' and booking:
        appointment_date = extract_date(message)
        appointment_time = extract_time(message)

        # Save date into session as soon as it arrives
        if appointment_date:
            booking['appointment_date'] = appointment_date
            session['appointment_booking'] = booking
            session.modified = True

        saved_date = booking.get('appointment_date')

        # Neither piece yet
        if not saved_date and not appointment_time:
            return jsonify({
                'success': True,
                'response': (
                    f"I have **{booking['doctor_name']}** noted. "
                    "Please provide the **date and time**.\n"
                    "Example: 2026-09-15 11 AM"
                )
            })

        # Date but no time
        if saved_date and not appointment_time:
            return jsonify({
                'success': True,
                'response': (
                    f"Got the date: **{saved_date}**. "
                    "Now please provide the **time**.\n"
                    "Example: 11 AM or 2:30 PM"
                )
            })

        # Time but no date
        if not saved_date and appointment_time:
            return jsonify({
                'success': True,
                'response': (
                    f"Got the time: **{appointment_time}**. "
                    "Now please provide the **date**.\n"
                    "Example: 2026-09-15 or 24 August 2026"
                )
            })

        # Both available — create the appointment
        result = create_appointment(
            booking['patient_id'],
            booking['doctor_id'],
            saved_date,
            appointment_time,
            booking['patient_name'],
            user_id=user_id
        )

        if result.get('requires_email'):
            send_notification_email(result)

        if result.get('success'):
            session.pop('appointment_booking', None)
            return jsonify({
                'success': True,
                'response': (
                    f"✅ Appointment confirmed!\n\n"
                    f"Doctor: {booking['doctor_name']}\n"
                    f"Patient: {booking['patient_name']}\n"
                    f"Date: {saved_date}\n"
                    f"Time: {appointment_time}\n\n"
                    "Your appointment has been saved successfully."
                )
            })

        return jsonify({
            'success': False,
            'response': result.get(
                'message',
                'Unable to book the appointment. Please try a different date or time.'
            )
        })

    # ── Normal AI chat ────────────────────────────────────────────────────────
    try:
        result = process_chat_message(role, user_id, message)

        if isinstance(result, dict):
            return jsonify(result)

        return jsonify({'success': True, 'response': str(result)})

    except Exception as e:
        logging.exception("Chat error")
        return jsonify({
            'success': False,
            'response': 'Sorry, something went wrong. Please try again.'
        }), 500


@app.route('/api/doctor/leave/apply', methods=['POST'])
@login_required
@role_required('Doctor')
def apply_leave():
    data = request.get_json()
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    reason = data.get('reason')
    
    if start_date > end_date:
        return jsonify({'success': False, 'message': 'End date cannot be before start date'}), 400
        
    conn = get_db_connection()
    try:
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
        if not doctor:
            return jsonify({'success': False, 'message': 'Doctor profile not found'}), 404
            
        conn.execute('''
            INSERT INTO doctor_leaves (doctor_id, start_date, end_date, reason, status)
            VALUES (?, ?, ?, ?, 'Pending')
        ''', (doctor['id'], start_date, end_date, reason))
        conn.commit()
        return jsonify({'success': True, 'message': 'Leave application submitted successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/doctor/leaves', methods=['GET'])
@login_required
@role_required('Doctor')
def get_doctor_leaves():
    conn = get_db_connection()
    try:
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (session['user_id'],)).fetchone()
        leaves = conn.execute('SELECT * FROM doctor_leaves WHERE doctor_id = ? ORDER BY created_at DESC', (doctor['id'],)).fetchall()
        return jsonify([dict(l) for l in leaves])
    finally:
        conn.close()

@app.route('/api/admin/leaves', methods=['GET'])
@login_required
@role_required('Administrator')
def get_all_leaves():
    conn = get_db_connection()
    try:
        leaves = conn.execute('''
            SELECT l.*, d.name as doctor_name 
            FROM doctor_leaves l
            JOIN doctors d ON l.doctor_id = d.id
            ORDER BY l.created_at DESC
        ''').fetchall()
        return jsonify([dict(l) for l in leaves])
    finally:
        conn.close()

@app.route('/api/admin/leave/approve', methods=['POST'])
@login_required
@role_required('Administrator')
def approve_leave():
    data = request.get_json()
    leave_id = data.get('leave_id')
    status = data.get('status') 
    
    if status not in ['Approved', 'Rejected']:
        return jsonify({'success': False, 'message': 'Invalid status'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute('''
            UPDATE doctor_leaves 
            SET status = ?, approved_by = ? 
            WHERE id = ?
        ''', (status, session['user_id'], leave_id))
        conn.commit()
        return jsonify({'success': True, 'message': f'Leave {status.lower()} successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


if __name__ == '__main__':
    if not os.path.exists('database/hospital.db'):
        initialize_database()
        seed_sample_data()
        print("Database initialized with sample data")

    init_scheduler(app)
    app.run(debug=True, port=5000)