import sqlite3
import os
from datetime import datetime, timedelta
import random

DB_PATH = os.path.join(os.path.dirname(__file__), 'hospital.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def initialize_database():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS doctors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        department TEXT NOT NULL,
        email TEXT NOT NULL,
        schedule TEXT,
        user_id INTEGER,
        license_number TEXT,
        specialization TEXT,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS patients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        contact TEXT NOT NULL,
        department TEXT,
        patient_id TEXT UNIQUE,
        user_id INTEGER,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS appointments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER,
        patient_name TEXT,
        doctor_id INTEGER,
        doctor_name TEXT,
        department TEXT,
        appointment_date TEXT,
        appointment_time TEXT,
        status TEXT,
        ai_insight TEXT,
        reminder_sent INTEGER DEFAULT 0,
        FOREIGN KEY (patient_id) REFERENCES patients(id),
        FOREIGN KEY (doctor_id) REFERENCES doctors(id)
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS beds (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ward_name TEXT NOT NULL,
        bed_number TEXT NOT NULL,
        status TEXT NOT NULL,
        patient_id INTEGER,
        patient_name TEXT,
        admitted_date TEXT,
        estimated_discharge TEXT,
        ai_insight TEXT,
        FOREIGN KEY (patient_id) REFERENCES patients(id)
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_name TEXT NOT NULL,
        category TEXT,
        stock_level INTEGER,
        unit TEXT,
        supplier TEXT,
        status TEXT,
        expiry_date TEXT,
        last_updated TEXT,
        ai_prediction TEXT
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS lab_tests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER,
        patient_name TEXT,
        test_type TEXT NOT NULL,
        test_date TEXT,
        status TEXT,
        flags TEXT,
        ai_analysis TEXT,
        confidence INTEGER,
        doctor_id INTEGER,
        report_content TEXT,
        FOREIGN KEY (patient_id) REFERENCES patients(id),
        FOREIGN KEY (doctor_id) REFERENCES doctors(id)
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        email TEXT,
        role TEXT,
        full_name TEXT,
        contact TEXT,
        last_active TIMESTAMP
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS doctor_leaves (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        doctor_id INTEGER NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        reason TEXT,
        status TEXT DEFAULT 'Pending',
        approved_by INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (doctor_id) REFERENCES doctors(id),
        FOREIGN KEY (approved_by) REFERENCES users(id)
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS prescriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER NOT NULL,
        doctor_id INTEGER NOT NULL,
        appointment_id INTEGER,
        medication TEXT NOT NULL,
        dosage TEXT NOT NULL,
        instructions TEXT,
        date TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (patient_id) REFERENCES patients(id),
        FOREIGN KEY (doctor_id) REFERENCES doctors(id)
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS clinical_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER NOT NULL,
        doctor_id INTEGER NOT NULL,
        appointment_id INTEGER,
        notes TEXT NOT NULL,
        date TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (patient_id) REFERENCES patients(id),
        FOREIGN KEY (doctor_id) REFERENCES doctors(id)
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS soap_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        appointment_id INTEGER NOT NULL,
        patient_id INTEGER NOT NULL,
        doctor_id INTEGER NOT NULL,
        raw_notes TEXT,
        subjective TEXT,
        objective TEXT,
        assessment TEXT,
        plan TEXT,
        is_finalized INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (appointment_id) REFERENCES appointments(id),
        FOREIGN KEY (patient_id) REFERENCES patients(id),
        FOREIGN KEY (doctor_id) REFERENCES doctors(id)
    )
    ''')

    # New Table for Phase 4: OTP Management
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS user_otps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        otp_hash TEXT NOT NULL,
        expires_at TIMESTAMP NOT NULL,
        used INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # Safe DB Migration for existing databases: Add reminder_sent column if it doesn't exist
    try:
        cursor.execute("ALTER TABLE appointments ADD COLUMN reminder_sent INTEGER DEFAULT 0")
        print("Migration: Added 'reminder_sent' column to existing appointments table.")
    except sqlite3.OperationalError:
        pass # Column already exists, safe to ignore

    conn.commit()
    conn.close()

def seed_sample_data():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        # Admin Account
        cursor.execute('''INSERT INTO users (username, password, email, role, full_name, contact) 
                          VALUES (?, ?, ?, ?, ?, ?)''', 
                         ('admin', 'admin123', 'manish.qriocity@gmail.com', 'Administrator', 'System Administrator', '9876543210'))
                         
        # Lab Account
        cursor.execute('''INSERT INTO users (username, password, email, role, full_name, contact) 
                          VALUES (?, ?, ?, ?, ?, ?)''', 
                         ('lab_tech', 'lab123', 'lab@hospital.com', 'Lab', 'Lab Technician', '9876543211'))
        
        departments = ['Cardiology', 'Neurology', 'Orthopedics', 'General Medicine']
        
        # Doctors - 5 per department
        doctor_names = {
            'Cardiology': ['Dr. Rajesh Kumar', 'Dr. Priya Sharma', 'Dr. Amit Patel', 'Dr. Sneha Gupta', 'Dr. Vikram Singh'],
            'Neurology': ['Dr. Anjali Mehta', 'Dr. Suresh Reddy', 'Dr. Kavita Joshi', 'Dr. Arjun Nair', 'Dr. Meera Iyer'],
            'Orthopedics': ['Dr. Manoj Verma', 'Dr. Ritu Malhotra', 'Dr. Sanjay Kapoor', 'Dr. Anita Desai', 'Dr. Rahul Saxena'],
            'General Medicine': ['Dr. Pooja Chopra', 'Dr. Deepak Mishra', 'Dr. Neha Agarwal', 'Dr. Vivek Choudhary', 'Dr. Shilpa Rao']
        }
        
        doc_counter = 1
        for dept in departments:
            for name in doctor_names[dept]:
                username = f"dr.{name.split()[1].lower()}{doc_counter}"
                email = f"{name.replace(' ', '.').lower()}@hospital.com"
                
                # Create User
                cursor.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                             (username, 'doctor123', email, 'Doctor', name, f'98765000{doc_counter:02d}'))
                user_id = cursor.lastrowid
                
                # Create Doctor Profile
                schedule = 'Mon-Fri 09:00-17:00'
                license_no = f'IMC-{10000+doc_counter}'
                cursor.execute('''INSERT INTO doctors (name, department, email, schedule, user_id, license_number, specialization) 
                                VALUES (?, ?, ?, ?, ?, ?, ?)''',
                                (name, dept, email, schedule, user_id, license_no, dept))
                doc_counter += 1

        # Patients - 12 Sample Patients
        patient_data = [
            ('Aarav Patel', 'Cardiology'), ('Vihaan Sharma', 'Cardiology'), ('Aditya Verma', 'Neurology'), 
            ('Sai Kumar', 'Orthopedics'), ('Reyansh Gupta', 'General Medicine'), ('Ishaan Reddy', 'Cardiology'), 
            ('Kiara Malhotra', 'Neurology'), ('Anaya Singh', 'Orthopedics'), ('Diya Shah', 'General Medicine'),
            ('Myra Khan', 'Cardiology'), ('Arjun Das', 'Orthopedics'), ('Saanvi Nair', 'Neurology')
        ]
        
        pat_counter = 1
        for name, dept in patient_data:
            username = f"patient{pat_counter}"
            email = f"{name.replace(' ', '.').lower()}@email.com"
            contact = f'98765111{pat_counter:02d}'
            
            # Create User
            cursor.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                         (username, 'patient123', email, 'Patient', name, contact))
            user_id = cursor.lastrowid
            
            # Create Patient Profile
            patient_id = f'P{202400+pat_counter}'
            cursor.execute('INSERT INTO patients (name, contact, department, patient_id, user_id) VALUES (?, ?, ?, ?, ?)',
                         (name, contact, dept, patient_id, user_id))
            pat_counter += 1
            
    # Sample Inventory
    cursor.execute("SELECT COUNT(*) FROM inventory")
    if cursor.fetchone()[0] == 0:
        inventory_items = [
            ('Paracetamol 500mg', 'Medicine', 500, 'Strips', 'HealthIndia Pharm', 'In Stock', '2025-12-31', datetime.now().strftime('%Y-%m-%d'), 'Normal usage predicted'),
            ('Surgical Masks', 'Supplies', 120, 'Box', 'SafeMed India', 'In Stock', '2025-06-30', datetime.now().strftime('%Y-%m-%d'), 'Stock adequate'),
            ('Insulin Pen', 'Medicine', 40, 'Units', 'DiabetesCare', 'Low Stock', '2024-12-15', datetime.now().strftime('%Y-%m-%d'), 'Reorder soon'),
            ('Disposable Gloves', 'Supplies', 20, 'Box', 'MediSafe', 'Critical', '2024-12-01', datetime.now().strftime('%Y-%m-%d'), 'Approval Needed: Critical Low'),
            ('Saline Bottles', 'Medicine', 15, 'Bottles', 'PharmaCorp', 'Critical', '2025-05-20', datetime.now().strftime('%Y-%m-%d'), 'Approval Needed: Surge predicted'),
            ('Cotton Bandages', 'Supplies', 200, 'Rolls', 'SurgicalsInc', 'In Stock', '2026-01-01', datetime.now().strftime('%Y-%m-%d'), 'Stable'),
            ('Syringes 5ml', 'Supplies', 45, 'Box', 'MediSafe', 'Low Stock', '2025-08-15', datetime.now().strftime('%Y-%m-%d'), 'Trending down')
        ]
        cursor.executemany('''INSERT INTO inventory 
            (item_name, category, stock_level, unit, supplier, status, expiry_date, last_updated, ai_prediction) 
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''', inventory_items)
            
    # Sample Beds
    cursor.execute("SELECT COUNT(*) FROM beds")
    if cursor.fetchone()[0] == 0:
        wards = ['General Ward', 'ICU', 'Private Ward']
        pat_ids = cursor.execute("SELECT id, name FROM patients").fetchall()
        
        for ward in wards:
            for i in range(1, 11): # 10 beds per ward
                bed_num = f"{ward[0]}-{i:02d}"
                status = 'Available'
                p_id, p_name, admitted, discharge = None, None, None, None
                
                # Randomly occupy beds (approx 60% occupancy)
                if random.random() > 0.4 and pat_ids:
                    status = 'Occupied'
                    p = random.choice(pat_ids)
                    p_id, p_name = p[0], p[1]
                    admitted = (datetime.now() - timedelta(days=random.randint(0, 5))).strftime('%Y-%m-%d')
                    discharge = (datetime.now() + timedelta(days=random.randint(2, 7))).strftime('%Y-%m-%d')
                
                cursor.execute('''INSERT INTO beds (ward_name, bed_number, status, patient_id, patient_name, admitted_date, estimated_discharge) 
                                VALUES (?, ?, ?, ?, ?, ?, ?)''',
                                (ward, bed_num, status, p_id, p_name, admitted, discharge))

    # Sample Lab Tests with Reports
    cursor.execute("SELECT COUNT(*) FROM lab_tests")
    if cursor.fetchone()[0] == 0:
        test_types = ['Blood Test', 'X-Ray', 'MRI', 'CT Scan', 'Urine Analysis']
        docs = cursor.execute("SELECT id FROM doctors").fetchall()
        pats = cursor.execute("SELECT id, name FROM patients").fetchall()
        
        report_templates = {
            'Blood Test': "Complete Blood Count (CBC) revealed hemoglobin levels of {}. White blood cell count is {}. Platelet count is normal. Recommendation: {}.",
            'X-Ray': "Chest X-Ray shows {}. Lungs appear {}. Heart size is normal. No signs of fracture or effusion.",
            'MRI': "MRI scan of the {} indicates {}. No masses or lesions detected. Ventricles are normal size.",
            'CT Scan': "CT Scan reveals {}. verify functionality of {}. No internal bleeding detected."
        }
        
        for p in pats:
            # Each patient has 1-3 tests
            for _ in range(random.randint(1, 3)):
                t_type = random.choice(test_types)
                doc_id = random.choice(docs)[0]
                status = random.choice(['Completed', 'Completed', 'Processing', 'Pending'])
                flags = 'Normal'
                ai_analysis = 'No significant abnormalities.'
                confidence = random.randint(85, 99)
                report_content = "Report pending."
                
                if status == 'Completed':
                    if random.random() > 0.8:
                        flags = 'Abnormal'
                        ai_analysis = f'Critical anomaly detected in {t_type}. Immediate consultation recommended.'
                        report_content = f"CRITICAL FINDINGS: Parameters exceeded normal range. Detailed analysis shows irregularities consistent with acute infection."
                    else:
                        report_content = f"All parameters within normal limits. Patient is healthy. Routine follow-up recommended."
                
                date_offset = random.randint(0, 10)
                test_date = (datetime.now() - timedelta(days=date_offset)).strftime('%Y-%m-%d')
                
                cursor.execute('''INSERT INTO lab_tests (patient_id, patient_name, test_type, test_date, status, flags, ai_analysis, confidence, doctor_id, report_content)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                                (p[0], p[1], t_type, test_date, status, flags, ai_analysis, confidence, doc_id, report_content))

    conn.commit()
    conn.close()

if __name__ == '__main__':
    initialize_database()
    seed_sample_data()
    print("Database initialized successfully!")