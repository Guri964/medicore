from database.db_setup import get_db_connection
from datetime import datetime, timedelta

def get_all_appointments(role=None, user_id=None):
    conn = get_db_connection()
    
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
    
    conn.close()
    return appointments

def get_appointment_stats(role=None, user_id=None):
    conn = get_db_connection()
    
    if role == 'Patient':
        patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
        if not patient:
            conn.close()
            return {'today_appointments': 0, 'pending_confirmation': 0, 'doctors_available': 0, 'cancellations': 0}
        
        patient_id = patient['id']
        
        today_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = date('now') AND patient_id = ?
        ''', (patient_id,)).fetchone()[0]
        
        pending_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE status = "Pending Confirmation" AND patient_id = ?
        ''', (patient_id,)).fetchone()[0]
        
        cancelled_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE status = "Cancelled" AND patient_id = ?
        ''', (patient_id,)).fetchone()[0]
        
    elif role == 'Doctor':
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
        if not doctor:
            conn.close()
            return {'today_appointments': 0, 'pending_confirmation': 0, 'doctors_available': 0, 'cancellations': 0}
        
        doctor_id = doctor['id']
        
        today_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = date('now') AND doctor_id = ?
        ''', (doctor_id,)).fetchone()[0]
        
        pending_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE status = "Pending Confirmation" AND doctor_id = ?
        ''', (doctor_id,)).fetchone()[0]
        
        cancelled_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE status = "Cancelled" AND doctor_id = ?
        ''', (doctor_id,)).fetchone()[0]
    else:
        today_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = date('now')
        ''').fetchone()[0]
        
        pending_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE status = "Pending Confirmation"
        ''').fetchone()[0]
        
        cancelled_count = conn.execute('''
            SELECT COUNT(*) FROM appointments 
            WHERE status = "Cancelled"
        ''').fetchone()[0]
    
    available_doctors = conn.execute('SELECT COUNT(*) FROM doctors').fetchone()[0]
    
    conn.close()
    
    return {
        'today_appointments': today_count,
        'pending_confirmation': pending_count,
        'doctors_available': available_doctors,
        'cancellations': cancelled_count
    }

def find_available_slots(doctor_id, date):
    conn = get_db_connection()
    leave = conn.execute('''
        SELECT * FROM doctor_leaves
        WHERE doctor_id = ? AND status = 'Approved'
        AND ? BETWEEN start_date AND end_date
    ''', (doctor_id, date)).fetchone()

    if leave:
        conn.close()
        return []
    
    doctor = conn.execute('SELECT * FROM doctors WHERE id = ?', (doctor_id,)).fetchone()
    
    booked_slots = conn.execute('''
        SELECT appointment_time FROM appointments 
        WHERE doctor_id = ? AND appointment_date = ?
    ''', (doctor_id, date)).fetchall()
    
    conn.close()
    
    booked_times = [slot['appointment_time'] for slot in booked_slots]
    
    all_slots = ['09:00 AM', '09:45 AM', '10:30 AM', '11:15 AM', '12:00 PM', 
                 '02:00 PM', '02:45 PM', '03:30 PM', '04:15 PM']
    
    available_slots = [slot for slot in all_slots if slot not in booked_times]
    
    return available_slots[:3]

def create_appointment(patient_id, doctor_id, appointment_date, appointment_time, patient_name=None, user_id=None):
    conn = get_db_connection()
    leave = conn.execute('''
        SELECT * FROM doctor_leaves
        WHERE doctor_id = ? AND status = 'Approved'
        AND ? BETWEEN start_date AND end_date
    ''', (doctor_id, appointment_date)).fetchone()

    if leave:
        conn.close()
        return {
            'success': False,
            'message': 'Doctor is on approved leave during this period'
        }
    
    patient = conn.execute('''
        SELECT p.*, u.email AS user_email
        FROM patients p
        LEFT JOIN users u ON p.user_id = u.id
        WHERE p.id = ?
    ''', (patient_id,)).fetchone()

    if patient:
        patient_name = patient['name']
        patient_contact = patient['user_email'] if patient['user_email'] else 'patient@hospital.com'
    else:
        if not patient_name:
            patient_name = f"Patient {patient_id}"
        patient_contact = 'patient@hospital.com'
    
    doctor = conn.execute('SELECT * FROM doctors WHERE id = ?', (doctor_id,)).fetchone()
    
    if not doctor:
        conn.close()
        return {
            'success': False,
            'message': 'Doctor not found'
        }
    
    conflict = conn.execute('''
        SELECT * FROM appointments 
        WHERE doctor_id = ? AND appointment_date = ? AND appointment_time = ?
    ''', (doctor_id, appointment_date, appointment_time)).fetchone()
    
    ai_insight = 'Optimized Slot' if not conflict else 'Conflict Detected'
    status = 'Scheduled' if not conflict else 'Pending Confirmation'
    
    conn.execute('''
        INSERT INTO appointments (patient_id, patient_name, doctor_id, doctor_name, department, 
                                 appointment_date, appointment_time, status, ai_insight)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (patient_id, patient_name, doctor_id, doctor['name'], doctor['department'],
          appointment_date, appointment_time, status, ai_insight))
    
    conn.commit()
    conn.close()
    
    plain_body = (
        f"Hello {patient_name},\n\n"
        f"Your appointment has been successfully scheduled.\n\n"
        f"APPOINTMENT DETAILS\n"
        f"Doctor     : {doctor['name']}\n"
        f"Department : {doctor['department']}\n"
        f"Date       : {appointment_date}\n"
        f"Time       : {appointment_time}\n"
        f"Status     : {status}\n\n"
        f"Please arrive 10–15 minutes before your scheduled appointment time.\n\n"
        f"If you need to reschedule or cancel, please use the MediCore AI dashboard.\n\n"
        f"Thank you,\n"
        f"MediCore AI — Smart Hospital Management System"
    )

    # ── HTML email body ───────────────────────────────────────────────────
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>Appointment Confirmation</title>
</head>
<body style="margin:0;padding:0;background:#f4f6f9;font-family:Arial,Helvetica,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f6f9;padding:32px 0;">
    <tr>
      <td align="center">
        <table width="560" cellpadding="0" cellspacing="0"
               style="background:#ffffff;border-radius:10px;
                      box-shadow:0 2px 8px rgba(0,0,0,0.08);overflow:hidden;max-width:560px;">

          <!-- Header -->
          <tr>
            <td style="background:#1a73e8;padding:28px 36px;text-align:center;">
              <div style="font-size:22px;font-weight:700;color:#ffffff;
                          letter-spacing:1px;">MediCore AI</div>
              <div style="font-size:13px;color:#d0e4ff;margin-top:4px;">
                Smart Hospital Management System
              </div>
            </td>
          </tr>

          <!-- Title bar -->
          <tr>
            <td style="background:#e8f0fe;padding:14px 36px;text-align:center;">
              <span style="font-size:15px;font-weight:600;color:#1a73e8;">
                ✔ Appointment Confirmed
              </span>
            </td>
          </tr>

          <!-- Greeting -->
          <tr>
            <td style="padding:28px 36px 8px;">
              <p style="margin:0;font-size:15px;color:#333333;">
                Hello <strong>{patient_name}</strong>,
              </p>
              <p style="margin:12px 0 0;font-size:14px;color:#555555;line-height:1.6;">
                Your appointment has been successfully scheduled. 
                Please find the details below.
              </p>
            </td>
          </tr>

          <!-- Appointment details card -->
          <tr>
            <td style="padding:20px 36px;">
              <table width="100%" cellpadding="0" cellspacing="0"
                     style="background:#f8faff;border:1px solid #d0e4ff;
                            border-radius:8px;overflow:hidden;">
                <tr>
                  <td colspan="2"
                      style="background:#1a73e8;padding:10px 20px;">
                    <span style="font-size:12px;font-weight:700;
                                 color:#ffffff;letter-spacing:1px;
                                 text-transform:uppercase;">
                      Appointment Details
                    </span>
                  </td>
                </tr>
                <tr>
                  <td style="padding:12px 20px 4px;font-size:13px;
                             color:#888;width:38%;font-weight:600;">Doctor</td>
                  <td style="padding:12px 20px 4px;font-size:13px;
                             color:#222;font-weight:600;">{doctor['name']}</td>
                </tr>
                <tr>
                  <td style="padding:4px 20px;font-size:13px;color:#888;font-weight:600;">
                    Department</td>
                  <td style="padding:4px 20px;font-size:13px;color:#222;">
                    {doctor['department']}</td>
                </tr>
                <tr>
                  <td style="padding:4px 20px;font-size:13px;color:#888;font-weight:600;">
                    Date</td>
                  <td style="padding:4px 20px;font-size:13px;color:#222;">
                    {appointment_date}</td>
                </tr>
                <tr>
                  <td style="padding:4px 20px;font-size:13px;color:#888;font-weight:600;">
                    Time</td>
                  <td style="padding:4px 20px;font-size:13px;color:#222;">
                    {appointment_time}</td>
                </tr>
                <tr>
                  <td style="padding:4px 20px 14px;font-size:13px;
                             color:#888;font-weight:600;">Status</td>
                  <td style="padding:4px 20px 14px;font-size:13px;">
                    <span style="background:#e6f4ea;color:#2e7d32;
                                 padding:2px 10px;border-radius:12px;
                                 font-size:12px;font-weight:600;">
                      {status}
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Arrival note -->
          <tr>
            <td style="padding:0 36px 24px;">
              <table width="100%" cellpadding="12" cellspacing="0"
                     style="background:#fff8e1;border-left:4px solid #f9a825;
                            border-radius:4px;">
                <tr>
                  <td style="font-size:13px;color:#555;line-height:1.6;">
                    🕐 <strong>Please arrive 10–15 minutes</strong> before your 
                    scheduled appointment time to complete any required paperwork.
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Reschedule note -->
          <tr>
            <td style="padding:0 36px 28px;">
              <p style="margin:0;font-size:13px;color:#555555;line-height:1.6;">
                If you need to reschedule or cancel your appointment, 
                please use the <strong>MediCore AI dashboard</strong>.
              </p>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="background:#f4f6f9;border-top:1px solid #e0e0e0;
                       padding:18px 36px;text-align:center;">
              <p style="margin:0;font-size:12px;color:#999999;">
                Thank you for choosing <strong style="color:#1a73e8;">MediCore AI</strong><br/>
                Smart Hospital Management System
              </p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return {
        'success': True,
        'message': 'Appointment created successfully',
        'requires_email': True,
        'email_to': patient_contact,
        'email_subject': 'Appointment Confirmed — MediCore AI',
        'email_body': plain_body,
        'email_html_body': html_body,
    }

def reschedule_appointment(appointment_id, new_date, new_time):
    conn = get_db_connection()
    
    appointment = conn.execute('''
        SELECT a.*, u.email AS user_email
        FROM appointments a
        LEFT JOIN patients p ON a.patient_id = p.id
        LEFT JOIN users u ON p.user_id = u.id
        WHERE a.id = ?
    ''', (appointment_id,)).fetchone()
    
    patient_email = appointment['user_email'] if appointment and appointment['user_email'] else 'patient@hospital.com'
    
    conn.execute('''
        UPDATE appointments 
        SET appointment_date = ?, appointment_time = ?, status = 'Scheduled'
        WHERE id = ?
    ''', (new_date, new_time, appointment_id))
    
    conn.commit()
    conn.close()
    
    return {
        'success': True,
        'message': 'Appointment rescheduled',
        'requires_email': True,
        'email_to': patient_email,
        'email_subject': 'Appointment Rescheduled',
        'email_body': f"Your appointment has been rescheduled to {new_date} at {new_time}"
    }

def get_doctors_list():
    conn = get_db_connection()
    doctors = conn.execute('SELECT * FROM doctors').fetchall()
    conn.close()
    return doctors