from database.db_setup import get_db_connection
from datetime import datetime, timedelta

def get_all_beds():
    conn = get_db_connection()
    beds = conn.execute('SELECT * FROM beds ORDER BY ward_name, bed_number').fetchall()
    conn.close()
    return beds

def get_beds_by_ward(ward_name):
    conn = get_db_connection()
    beds = conn.execute('SELECT * FROM beds WHERE ward_name = ? ORDER BY bed_number', 
                       (ward_name,)).fetchall()
    conn.close()
    return beds

def get_patient_flow_stats():
    conn = get_db_connection()
    
    total_beds = conn.execute('SELECT COUNT(*) FROM beds').fetchone()[0]
    
    occupied = conn.execute('''
        SELECT COUNT(*) FROM beds WHERE status = "Occupied"
    ''').fetchone()[0]
    
    available = conn.execute('''
        SELECT COUNT(*) FROM beds WHERE status = "Available"
    ''').fetchone()[0]
    
    maintenance = conn.execute('''
        SELECT COUNT(*) FROM beds WHERE status = "Maintenance"
    ''').fetchone()[0]
    
    wards = conn.execute('''
        SELECT DISTINCT ward_name FROM beds
    ''').fetchall()
    
    conn.close()
    
    return {
        'total_beds': total_beds,
        'occupied': occupied,
        'available': available,
        'maintenance': maintenance,
        'wards': [w['ward_name'] for w in wards]
    }

def get_ward_summary():
    conn = get_db_connection()
    
    wards = conn.execute('SELECT DISTINCT ward_name FROM beds').fetchall()
    
    summary = []
    for ward in wards:
        ward_name = ward['ward_name']
        
        total = conn.execute('''
            SELECT COUNT(*) FROM beds WHERE ward_name = ?
        ''', (ward_name,)).fetchone()[0]
        
        available = conn.execute('''
            SELECT COUNT(*) FROM beds WHERE ward_name = ? AND status = "Available"
        ''', (ward_name,)).fetchone()[0]
        
        summary.append({
            'ward_name': ward_name,
            'total_beds': total,
            'available_beds': available
        })
    
    conn.close()
    return summary

from utils.gemini_chatbot import suggest_bed_allocation_ai

def allocate_bed_ai(patient_id, condition):
    """
    AI automatically selects the best available bed using Gemini.
    """
    conn = get_db_connection()
    
    # Get all available beds
    available_beds = conn.execute('SELECT * FROM beds WHERE status = "Available"').fetchall()
    
    if not available_beds:
        conn.close()
        return {'success': False, 'message': 'No beds available'}
        
    # Get AI Suggestion
    ai_response = suggest_bed_allocation_ai(condition, available_beds)
    
    # Parse the bed ID from the response (Expect "SELECTED_BED_ID: <id>")
    selected_bed_id = None
    ai_message = ai_response
    
    import re
    match = re.search(r"SELECTED_BED_ID:\s*(\d+)", ai_response)
    if match:
        selected_bed_id = int(match.group(1))
        # Remove the technical ID line from the user-facing message
        ai_message = ai_response.replace(match.group(0), "").strip()
    else:
        # Fallback: Pick first available if AI fails to format correctly (Safety net)
        selected_bed_id = available_beds[0]['id']
        ai_message = "AI could not structure selection, defaulting to first available. Analysis: " + ai_response[:100]
        
    # Verify the selected bed exists and is available (AI might hallucinate an ID)
    bed = conn.execute('SELECT * FROM beds WHERE id = ? AND status = "Available"', (selected_bed_id,)).fetchone()
    
    if not bed:
        # Fallback if AI hallucinated an invalid ID
        bed = available_beds[0]
        selected_bed_id = bed['id']
        ai_message += " [System Note: AI selected ID invalid, fell back to next available]"
        
    conn.close()
    return {
        'success': True,
        'bed_id': bed['id'],
        'bed_number': bed['bed_number'],
        'ward_name': bed['ward_name'],
        'message': f"AI Recommendation: {bed['ward_name']} {bed['bed_number']}. Reason: {ai_message[:200]}..."
    }

def allocate_bed(bed_id, patient_id, estimated_discharge, ai_triggered=False):
    conn = get_db_connection()
    
    patient = conn.execute('SELECT * FROM patients WHERE id = ?', (patient_id,)).fetchone()
    bed = conn.execute('SELECT * FROM beds WHERE id = ?', (bed_id,)).fetchone()
    
    if not bed or bed['status'] != 'Available':
        conn.close()
        return {'success': False, 'message': 'Bed not available'}

    ai_insight = 'Monitor vitals closely' if 'ICU' in bed['ward_name'] else 'Routine monitoring'
    
    conn.execute('''
        UPDATE beds 
        SET status = "Occupied", patient_id = ?, patient_name = ?, 
            admitted_date = ?, estimated_discharge = ?, ai_insight = ?
        WHERE id = ?
    ''', (patient_id, patient['name'], datetime.now().strftime('%Y-%m-%d'), 
          estimated_discharge, ai_insight, bed_id))
    
    conn.commit()
    conn.close()
    
    return {
        'success': True,
        'message': f'Bed {bed["bed_number"]} allocated to {patient["name"]}',
        'notification': {
             'to_role': 'Doctor',
             'message': f"Bed {bed['bed_number']} allocated for {patient['name']}. Please review."
        }
    }

def discharge_patient(bed_id):
    conn = get_db_connection()
    
    bed = conn.execute('SELECT * FROM beds WHERE id = ?', (bed_id,)).fetchone()
    
    conn.execute('''
        UPDATE beds 
        SET status = "Available", patient_id = NULL, patient_name = NULL, 
            admitted_date = NULL, estimated_discharge = NULL, ai_insight = NULL
        WHERE id = ?
    ''', (bed_id,))
    
    conn.commit()
    conn.close()
    
    return {
        'success': True,
        'message': 'Patient discharged, bed now available'
    }

def get_available_beds():
    conn = get_db_connection()
    available = conn.execute('''
        SELECT * FROM beds WHERE status = "Available" ORDER BY ward_name, bed_number
    ''').fetchall()
    conn.close()
    return available

def suggest_bed_allocation(patient_condition):
    conn = get_db_connection()
    
    if patient_condition.lower() in ['critical', 'icu', 'intensive']:
        available = conn.execute('''
            SELECT * FROM beds 
            WHERE ward_name LIKE "%ICU%" AND status = "Available"
            LIMIT 3
        ''').fetchall()
    else:
        available = conn.execute('''
            SELECT * FROM beds 
            WHERE ward_name NOT LIKE "%ICU%" AND status = "Available"
            LIMIT 3
        ''').fetchall()
    
    conn.close()
    return available