from database.db_setup import get_db_connection
from datetime import datetime

def get_all_lab_tests(role=None, user_id=None):
    conn = get_db_connection()
    
    if role == 'Patient':
        patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
        if patient:
            tests = conn.execute('SELECT * FROM lab_tests WHERE patient_id = ? ORDER BY test_date DESC', 
                               (patient['id'],)).fetchall()
        else:
            tests = []
    elif role == 'Doctor':
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
        if doctor:
            tests = conn.execute('SELECT * FROM lab_tests WHERE doctor_id = ? ORDER BY test_date DESC', 
                               (doctor['id'],)).fetchall()
        else:
            tests = []
    else:
        tests = conn.execute('SELECT * FROM lab_tests ORDER BY test_date DESC').fetchall()
    
    conn.close()
    return tests

def get_diagnostic_stats(role=None, user_id=None):
    conn = get_db_connection()
    
    if role == 'Patient':
        patient = conn.execute('SELECT id FROM patients WHERE user_id = ?', (user_id,)).fetchone()
        if not patient:
            conn.close()
            return {'total_tests': 0, 'completed': 0, 'processing': 0, 'critical': 0}
        
        patient_id = patient['id']
        
        total_tests = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE patient_id = ?', (patient_id,)).fetchone()[0]
        completed = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Completed" AND patient_id = ?', (patient_id,)).fetchone()[0]
        processing = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Processing" AND patient_id = ?', (patient_id,)).fetchone()[0]
        critical = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Critical" AND patient_id = ?', (patient_id,)).fetchone()[0]
        
    elif role == 'Doctor':
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
        if not doctor:
            conn.close()
            return {'total_tests': 0, 'completed': 0, 'processing': 0, 'critical': 0}
        
        doctor_id = doctor['id']
        
        total_tests = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE doctor_id = ?', (doctor_id,)).fetchone()[0]
        completed = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Completed" AND doctor_id = ?', (doctor_id,)).fetchone()[0]
        processing = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Processing" AND doctor_id = ?', (doctor_id,)).fetchone()[0]
        critical = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Critical" AND doctor_id = ?', (doctor_id,)).fetchone()[0]
    else:
        total_tests = conn.execute('SELECT COUNT(*) FROM lab_tests').fetchone()[0]
        completed = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Completed"').fetchone()[0]
        processing = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Processing"').fetchone()[0]
        critical = conn.execute('SELECT COUNT(*) FROM lab_tests WHERE status = "Critical"').fetchone()[0]
    
    conn.close()
    
    return {
        'total_tests': total_tests,
        'completed': completed,
        'processing': processing,
        'critical': critical
    }

def add_lab_test(patient_id, test_type, doctor_id=None):
    conn = get_db_connection()
    
    patient = conn.execute('SELECT * FROM patients WHERE id = ?', (patient_id,)).fetchone()
    
    conn.execute('''
        INSERT INTO lab_tests (patient_id, patient_name, test_type, test_date, status, flags, doctor_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (patient_id, patient['name'], test_type, datetime.now().strftime('%Y-%m-%d'), 
          'Processing', 'Normal', doctor_id))
    
    conn.commit()
    conn.close()
    
    return {
        'success': True,
        'message': 'Lab test added to queue'
    }

from agents.patient_flow_agent import allocate_bed_ai
from utils.gemini_chatbot import analyze_lab_report

def upload_test_report(test_id, report_content, is_critical=False):
    """
    Lab person uploads report. AI processes it.
    If critical, triggers bed allocation proposal.
    """
    conn = get_db_connection()
    test = conn.execute('SELECT * FROM lab_tests WHERE id = ?', (test_id,)).fetchone()
    
    if not test:
        conn.close()
        return {'success': False, 'message': 'Test not found'}
    
    # AI Analysis via Gemini
    ai_analysis = analyze_lab_report(report_content, test['test_type'], test['patient_name'])
    
    status = 'Completed'
    flags = 'Normal'
    
    bed_suggestion = None
    
    # Determine critical status from AI analysis or manual override
    is_critical_content = 'critical' in ai_analysis.lower() or 'abnormal' in ai_analysis.lower() or 'urgent' in ai_analysis.lower()
    
    if is_critical or is_critical_content:
        status = 'Critical'
        flags = 'Abnormal'
        
        # Trigger Bed Allocation logic
        bed_result = allocate_bed_ai(test['patient_id'], 'Critical')
        if bed_result['success']:
            bed_suggestion = bed_result
            ai_analysis += f" | Bed Suggested: {bed_result['ward_name']} {bed_result['bed_number']}"

    conn.execute('''
        UPDATE lab_tests 
        SET status = ?, flags = ?, ai_analysis = ?, confidence = 95, report_content = ?
        WHERE id = ?
    ''', (status, flags, ai_analysis, report_content, test_id))
    
    conn.commit()
    conn.close()
    
    return {
        'success': True,
        'message': 'Report processed',
        'status': status,
        'bed_suggestion': bed_suggestion,
        'notification': {
            'to_role': 'Doctor',
            'message': f"Report ready for {test['patient_name']}. Status: {status}" + 
                       (f". Bed Proposal: {bed_suggestion['bed_number']}" if bed_suggestion else "")
        }
    }

def update_test_status(test_id, status, flags, ai_analysis, confidence):
    # Manual override or legacy update
    conn = get_db_connection()
    conn.execute('''
        UPDATE lab_tests 
        SET status = ?, flags = ?, ai_analysis = ?, confidence = ?
        WHERE id = ?
    ''', (status, flags, ai_analysis, confidence, test_id))
    conn.commit()
    conn.close()
    return {'success': True, 'message': 'Status updated'}

def generate_report(test_id):
    conn = get_db_connection()
    
    test = conn.execute('SELECT * FROM lab_tests WHERE id = ?', (test_id,)).fetchone()
    
    conn.close()
    
    if not test:
        return None
    
    report = {
        'patient_name': test['patient_name'],
        'test_type': test['test_type'],
        'test_date': test['test_date'],
        'status': test['status'],
        'flags': test['flags'],
        'ai_analysis': test['ai_analysis'],
        'confidence': test['confidence'],
        'report_content': test['report_content']
    }
    
    return report

def get_pending_tests(role=None, user_id=None):
    conn = get_db_connection()
    
    if role == 'Doctor':
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
        if doctor:
            pending = conn.execute('''
                SELECT * FROM lab_tests 
                WHERE status = "Processing" AND doctor_id = ?
                ORDER BY test_date
            ''', (doctor['id'],)).fetchall()
        else:
            pending = []
    else:
        pending = conn.execute('''
            SELECT * FROM lab_tests 
            WHERE status = "Processing" 
            ORDER BY test_date
        ''').fetchall()
    
    conn.close()
    return pending

def get_critical_results(role=None, user_id=None):
    conn = get_db_connection()
    
    if role == 'Doctor':
        doctor = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
        if doctor:
            critical = conn.execute('''
                SELECT * FROM lab_tests 
                WHERE status = "Critical" AND doctor_id = ?
                ORDER BY test_date DESC
            ''', (doctor['id'],)).fetchall()
        else:
            critical = []
    else:
        critical = conn.execute('''
            SELECT * FROM lab_tests 
            WHERE status = "Critical" 
            ORDER BY test_date DESC
        ''').fetchall()
    
    conn.close()
    return critical