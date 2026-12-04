from datetime import datetime
from database.db_setup import get_db_connection
from agents.patient_flow_agent import allocate_bed_ai, allocate_bed

def process_chat_message(role, user_id, message):
    msg = message.lower()
    response = "I didn't understand that command."
    action_data = None
    
    conn = get_db_connection()
    
    if role == 'Doctor':
        # Intent: Allocate Bed
        if 'allocate bed' in msg or 'book bed' in msg:
            # Extract patient name (simple logic: assume name is after 'for')
            try:
                parts = msg.split('for')
                if len(parts) > 1:
                    patient_name = parts[1].strip()
                    # Find patient
                    patient = conn.execute("SELECT * FROM patients WHERE name LIKE ?", (f"%{patient_name}%",)).fetchone()
                    if patient:
                        # Auto-allocate (AI)
                        suggestion = allocate_bed_ai(patient['id'], 'Critical' if 'critical' in msg else 'Normal')
                        if suggestion['success']:
                            # Auto-confirm for Doctor chat for speed, or return suggestion
                            # Let's auto-confirm if doctor asks
                            real_alloc = allocate_bed(suggestion['bed_id'], patient['id'], '2024-12-31', ai_triggered=True)
                            response = f"Bed {suggestion['bed_number']} ({suggestion['ward_name']}) has been allocated to {patient['name']}."
                        else:
                            response = "No beds available matching criteria."
                    else:
                        response = f"Patient '{patient_name}' not found."
                else:
                    response = "Please specify patient name. e.g. 'Book bed for Aarav Patel'"
            except Exception as e:
                response = f"Error processing request: {str(e)}"
        
        # Intent: Show Critical
        elif 'critical' in msg or 'alerts' in msg:
             tests = conn.execute("SELECT * FROM lab_tests WHERE status = 'Critical'").fetchall()
             inv = conn.execute("SELECT * FROM inventory WHERE status = 'Critical'").fetchall()
             
             if not tests and not inv:
                 response = "No critical alerts at the moment."
             else:
                 response = "Critical Alerts:\n"
                 for t in tests: response += f"- Lab: {t['patient_name']} ({t['test_type']})\n"
                 for i in inv: response += f"- Stock: {i['item_name']} (Low)\n"

        # Intent: My Appointments
        elif 'appointment' in msg:
             # fetch doctor id
             doc = conn.execute("SELECT id FROM doctors WHERE user_id = ?", (user_id,)).fetchone()
             if doc:
                 appts = conn.execute("SELECT * FROM appointments WHERE doctor_id = ? AND status='Scheduled'", (doc['id'],)).fetchall()
                 response = f"You have {len(appts)} scheduled appointments:\n" + "\n".join([f"- {a['patient_name']} at {a['appointment_time']}" for a in appts])
             else:
                 response = "Doctor profile not found."
        
        else:
            response = "I can help you with:\n1. Allocating beds ('Book bed for [Name]')\n2. Checking critical alerts ('Show critical')\n3. Viewing appointments ('My appointments')"

    elif role == 'Patient':
        # Intent: Cancel Appointment
        if 'cancel appointment' in msg or 'cancel my appointment' in msg:
             conn.execute("DELETE FROM appointments WHERE id = (SELECT id FROM appointments WHERE patient_name = (SELECT full_name FROM users WHERE id=?) AND status='Scheduled' ORDER BY id DESC LIMIT 1)", (user_id,))
             conn.commit()
             response = "Your upcoming appointment has been successfully cancelled."

        # Intent: Reschedule Appointment
        elif 'reschedule' in msg:
             # Simple logic: Just update the date of the last appointment
            try:
                conn.execute("UPDATE appointments SET appointment_date = ?, status='Rescheduled' WHERE id = (SELECT id FROM appointments WHERE patient_name = (SELECT full_name FROM users WHERE id=?) AND status='Scheduled' ORDER BY id DESC LIMIT 1)", (datetime.now().strftime('%Y-%m-%d'), user_id))
                conn.commit()
                response = f"Your appointment has been rescheduled to today ({datetime.now().strftime('%Y-%m-%d')}). To pick a specific date, please contact the clinic directly (AI Date parsing limited in this demo)."
            except:
                response = "Could not reschedule. You may not have an active appointment."

        # Intent: Book Appointment
        elif 'book' in msg or 'appointment' in msg:
            response = "To book an appointment, please use the 'Book Appointment' button on the dashboard for a full form, or type: 'Book with Dr. [Name]'"
            if 'with dr' in msg:
                 # Simple parsing
                 try:
                     parts = msg.split('dr.')
                     doc_name = parts[1].strip().split()[0] # First name match
                     doc = conn.execute("SELECT * FROM doctors WHERE name LIKE ?", (f"%{doc_name}%",)).fetchone()
                     if doc:
                         # Create mock appointment
                         patient = conn.execute("SELECT id, name FROM patients WHERE user_id = ?", (user_id,)).fetchone()
                         if patient:
                             conn.execute("INSERT INTO appointments (patient_id, patient_name, doctor_id, doctor_name, department, appointment_date, appointment_time, status, ai_insight) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                          (patient['id'], patient['name'], doc['id'], doc['name'], doc['department'], datetime.now().strftime('%Y-%m-%d'), '09:00 AM', 'Scheduled', 'Booked via Chat'))
                             conn.commit()
                             response = f"Appointment confirmed with Dr. {doc['name']} for today at 9:00 AM."
                         else:
                             response = "Patient profile error."
                     else:
                         response = "Doctor not found."
                 except: catch_all = True
        
        # Intent: My Status
        elif 'status' in msg or 'report' in msg:
            patient = conn.execute("SELECT id FROM patients WHERE user_id = ?", (user_id,)).fetchone()
            if patient:
                tests = conn.execute("SELECT * FROM lab_tests WHERE patient_id = ?", (patient['id'],)).fetchall()
                bed = conn.execute("SELECT * FROM beds WHERE patient_id = ?", (patient['id'],)).fetchone()
                
                response = ""
                if bed: response += f"You are admitted to Bed {bed['bed_number']} ({bed['ward_name']}).\n"
                if tests: response += f"Lab Reports: {len(tests)} found. Latest: {tests[0]['status']}."
                if not response: response = "No active reports or admissions."
            else:
                response = "Profile not found."
                
        else:
             response = "I can help you with:\n1. Booking appointments ('Book with Dr. [Name]')\n2. Cancelling ('Cancel appointment')\n3. Rescheduling ('Reschedule')\n4. Checking status ('My status')"

    conn.close()
    return {'response': response, 'action_data': action_data}
