import os
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from database.db_setup import get_db_connection
from utils.email_sender import send_email
from utils.auth_utils import is_deliverable_email

def check_and_send_reminders():
    print("[SCHEDULER] Running hourly appointment reminder check...")
    conn = get_db_connection()
    try:
        query = """
            SELECT a.id, a.patient_name, a.doctor_name, a.appointment_date, a.appointment_time, u.email
            FROM appointments a
            JOIN patients p ON a.patient_id = p.id
            JOIN users u ON p.user_id = u.id
            WHERE a.status = 'Scheduled' 
            AND (a.reminder_sent = 0 OR a.reminder_sent IS NULL)
        """
        appointments = conn.execute(query).fetchall()
        
        now = datetime.now()
        twenty_four_hours_from_now = now + timedelta(hours=24)
        
        for appt in appointments:
            date_str = appt['appointment_date']
            time_str = appt['appointment_time']
            
            try:
                appt_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %I:%M %p")
            except ValueError as e:
                print(f"[SCHEDULER] Skipping appointment {appt['id']} due to time format error: {e}")
                continue
            
            if now < appt_dt <= twenty_four_hours_from_now:
                email_to = appt['email']
                if not email_to or not is_deliverable_email(email_to):
                    print(f"[SCHEDULER] Skipping appointment {appt['id']} - no valid user email found.")
                    continue
                    
                subject = "Appointment Reminder: MediCore AI Hospital"
                body = (f"Dear {appt['patient_name']},\n\n"
                        f"This is an automated reminder for your upcoming appointment with {appt['doctor_name']} "
                        f"on {date_str} at {time_str}.\n\n"
                        "Please arrive 15 minutes early.\n\n"
                        "Thank you,\nMediCore AI Hospital")
                
                result = send_email(email_to, subject, body)
                
                if result.get('success'):
                    conn.execute("UPDATE appointments SET reminder_sent = 1 WHERE id = ?", (appt['id'],))
                    conn.commit()
                    print(f"[SCHEDULER] Marked reminder sent for appointment {appt['id']}")
                else:
                    print(f"[SCHEDULER] Failed to send email for appointment {appt['id']}. Kept eligible for retry.")
                    
    except Exception as e:
        print(f"[SCHEDULER ERROR] {e}")
    finally:
        conn.close()

def init_scheduler(app):
    if not app.debug or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        scheduler = BackgroundScheduler()
        scheduler.add_job(func=check_and_send_reminders, trigger="interval", hours=1)
        scheduler.start()
        print("[SCHEDULER] Started background scheduler for reminders (Hourly intervals).")