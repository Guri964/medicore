"""
Builds a database exactly as the ORIGINAL code (commit d8a45ee) would have:
original DDL, plaintext passwords, 'dr..name@hospital.com' doctor e-mails,
plus 11 self-registered users (including 'doctorm', who picked "Doctor" on the
signup page but was stored as Patient by the old /signup route) for a total
of 45 users - matching the client's description. This is a SIMULATION of the
production database, which is not available in the repository.
"""
import random
import sqlite3

ORIGINAL_DDL = [
    '''CREATE TABLE doctors (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, department TEXT NOT NULL,
       email TEXT NOT NULL, schedule TEXT, user_id INTEGER, license_number TEXT, specialization TEXT,
       FOREIGN KEY (user_id) REFERENCES users(id))''',
    '''CREATE TABLE patients (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, contact TEXT NOT NULL,
       department TEXT, patient_id TEXT UNIQUE, user_id INTEGER, FOREIGN KEY (user_id) REFERENCES users(id))''',
    '''CREATE TABLE appointments (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, patient_name TEXT,
       doctor_id INTEGER, doctor_name TEXT, department TEXT, appointment_date TEXT, appointment_time TEXT,
       status TEXT, ai_insight TEXT{reminder},
       FOREIGN KEY (patient_id) REFERENCES patients(id), FOREIGN KEY (doctor_id) REFERENCES doctors(id))''',
    '''CREATE TABLE beds (id INTEGER PRIMARY KEY AUTOINCREMENT, ward_name TEXT NOT NULL, bed_number TEXT NOT NULL,
       status TEXT NOT NULL, patient_id INTEGER, patient_name TEXT, admitted_date TEXT, estimated_discharge TEXT,
       ai_insight TEXT, FOREIGN KEY (patient_id) REFERENCES patients(id))''',
    '''CREATE TABLE inventory (id INTEGER PRIMARY KEY AUTOINCREMENT, item_name TEXT NOT NULL, category TEXT,
       stock_level INTEGER, unit TEXT, supplier TEXT, status TEXT, expiry_date TEXT, last_updated TEXT, ai_prediction TEXT)''',
    '''CREATE TABLE lab_tests (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, patient_name TEXT,
       test_type TEXT NOT NULL, test_date TEXT, status TEXT, flags TEXT, ai_analysis TEXT, confidence INTEGER,
       doctor_id INTEGER{report_content}, FOREIGN KEY (patient_id) REFERENCES patients(id),
       FOREIGN KEY (doctor_id) REFERENCES doctors(id))''',
    '''CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
       email TEXT, role TEXT, full_name TEXT, contact TEXT{last_active})''',
    '''CREATE TABLE doctor_leaves (id INTEGER PRIMARY KEY AUTOINCREMENT, doctor_id INTEGER NOT NULL, start_date TEXT NOT NULL,
       end_date TEXT NOT NULL, reason TEXT, status TEXT DEFAULT 'Pending', approved_by INTEGER,
       created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (doctor_id) REFERENCES doctors(id),
       FOREIGN KEY (approved_by) REFERENCES users(id))''',
    '''CREATE TABLE prescriptions (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER NOT NULL, doctor_id INTEGER NOT NULL,
       appointment_id INTEGER, medication TEXT NOT NULL, dosage TEXT NOT NULL, instructions TEXT, date TEXT NOT NULL,
       created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''',
    '''CREATE TABLE clinical_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER NOT NULL, doctor_id INTEGER NOT NULL,
       appointment_id INTEGER, notes TEXT NOT NULL, date TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''',
    '''CREATE TABLE soap_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, appointment_id INTEGER NOT NULL, patient_id INTEGER NOT NULL,
       doctor_id INTEGER NOT NULL, raw_notes TEXT, subjective TEXT, objective TEXT, assessment TEXT, plan TEXT,
       is_finalized INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''',
]
OTP_DDL = '''CREATE TABLE user_otps (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, otp_hash TEXT NOT NULL,
       expires_at TIMESTAMP NOT NULL, used INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
       FOREIGN KEY (user_id) REFERENCES users(id))'''

DOCTOR_NAMES = {
    'Cardiology': ['Dr. Rajesh Kumar', 'Dr. Priya Sharma', 'Dr. Amit Patel', 'Dr. Sneha Gupta', 'Dr. Vikram Singh'],
    'Neurology': ['Dr. Anjali Mehta', 'Dr. Suresh Reddy', 'Dr. Kavita Joshi', 'Dr. Arjun Nair', 'Dr. Meera Iyer'],
    'Orthopedics': ['Dr. Manoj Verma', 'Dr. Ritu Malhotra', 'Dr. Sanjay Kapoor', 'Dr. Anita Desai', 'Dr. Rahul Saxena'],
    'General Medicine': ['Dr. Pooja Chopra', 'Dr. Deepak Mishra', 'Dr. Neha Agarwal', 'Dr. Vivek Choudhary', 'Dr. Shilpa Rao'],
}
PATIENTS = ['Aarav Patel', 'Vihaan Sharma', 'Aditya Verma', 'Sai Kumar', 'Reyansh Gupta', 'Ishaan Reddy',
            'Kiara Malhotra', 'Anaya Singh', 'Diya Shah', 'Myra Khan', 'Arjun Das', 'Saanvi Nair']
SIGNUPS = ['doctorm', 'rohit_k', 'meena22', 'sunil.v', 'kavya', 'harpreet', 'anil_m', 'pooja.s', 'ravi99',
           'neetu', 'gaurav_t']


def build_legacy_db(path, very_old=False, admin_email='admin.legacy@qa-medicore.dev'):
    """Return dict of original plaintext passwords keyed by user id."""
    rnd = random.Random(42)
    conn = sqlite3.connect(path)
    c = conn.cursor()
    for ddl in ORIGINAL_DDL:
        c.execute(ddl.format(
            reminder='' if very_old else ', reminder_sent INTEGER DEFAULT 0',
            report_content='' if very_old else ', report_content TEXT',
            last_active='' if very_old else ', last_active TIMESTAMP'))
    if not very_old:
        c.execute(OTP_DDL)
    passwords = {}

    def add(username, pw, email, role, name, contact):
        c.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?,?,?,?,?,?)',
                  (username, pw, email, role, name, contact))
        passwords[c.lastrowid] = pw
        return c.lastrowid

    add('admin', 'admin123', admin_email, 'Administrator', 'System Administrator', '9876543210')
    add('lab_tech', 'lab123', 'lab@hospital.com', 'Lab', 'Lab Technician', '9876543211')
    n = 1
    for dept, names in DOCTOR_NAMES.items():
        for name in names:
            email = f"{name.replace(' ', '.').lower()}@hospital.com"   # original bug -> dr..x.y@
            uid = add(f"dr.{name.split()[1].lower()}{n}", 'doctor123', email, 'Doctor', name, f'98765000{n:02d}')
            c.execute('INSERT INTO doctors (name, department, email, schedule, user_id, license_number, specialization) '
                      'VALUES (?,?,?,?,?,?,?)', (name, dept, email, 'Mon-Fri 09:00-17:00', uid, f'IMC-{10000+n}', dept))
            n += 1
    for i, name in enumerate(PATIENTS, 1):
        uid = add(f'patient{i}', 'patient123', f"{name.replace(' ', '.').lower()}@email.com", 'Patient', name, f'98765111{i:02d}')
        c.execute('INSERT INTO patients (name, contact, department, patient_id, user_id) VALUES (?,?,?,?,?)',
                  (name, f'98765111{i:02d}', 'Cardiology', f'P{202400+i}', uid))
    for s in SIGNUPS:   # old /signup forced role='Patient' even when "Doctor" was selected
        uid = add(s, f'pw-{s}-123', f'{s.replace(".", "")}@qa-medicore.dev', 'Patient', s.title(), '9000000000')
        c.execute('INSERT INTO patients (name, contact, patient_id, user_id) VALUES (?,?,?,?)',
                  (s.title(), '9000000000', f'p{uid}', uid))
    pats = c.execute('SELECT id, name FROM patients').fetchall()
    docs = c.execute('SELECT id, name, department FROM doctors').fetchall()
    for k in range(30):
        p, d = rnd.choice(pats), rnd.choice(docs)
        c.execute('INSERT INTO appointments (patient_id, patient_name, doctor_id, doctor_name, department, appointment_date, '
                  'appointment_time, status, ai_insight) VALUES (?,?,?,?,?,?,?,?,?)',
                  (p[0], p[1], d[0], d[1], d[2], f'2026-12-{(k % 28) + 1:02d}', '10:00 AM', 'Scheduled', 'ok'))
    for k in range(20):
        p, d = rnd.choice(pats), rnd.choice(docs)
        c.execute('INSERT INTO lab_tests (patient_id, patient_name, test_type, test_date, status, flags, ai_analysis, '
                  'confidence, doctor_id) VALUES (?,?,?,?,?,?,?,?,?)',
                  (p[0], p[1], 'Blood Test', '2026-11-30', 'Completed', 'Normal', 'fine', 90, d[0]))
    for k in range(10):
        c.execute("INSERT INTO beds (ward_name, bed_number, status) VALUES ('ICU', ?, 'Available')", (f'I-{k:02d}',))
    c.execute("INSERT INTO inventory (item_name, category, stock_level, unit, status) VALUES ('Gloves','Supplies',20,'Box','Critical')")
    c.execute("INSERT INTO doctor_leaves (doctor_id, start_date, end_date, reason) VALUES (1, '2026-12-10', '2026-12-12', 'Conf')")
    if not very_old:
        # an outstanding OTP written by the OLD implementation (sha256, local time)
        c.execute("INSERT INTO user_otps (user_id, otp_hash, expires_at, used) VALUES (1, 'deadbeef', '2999-01-01 00:00:00.000001', 0)")
    conn.commit()
    conn.close()
    return passwords


def snapshot(path, exclude_columns=()):
    """{table: [row tuples]} for every original table, excluding given 'table.column' names."""
    conn = sqlite3.connect(path)
    out = {}
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    for t in tables:
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info({t})') if f'{t}.{r[1]}' not in exclude_columns]
        out[t] = {'columns': cols,
                  'rows': conn.execute(f'SELECT {", ".join(cols)} FROM {t} ORDER BY id').fetchall()}
    conn.close()
    return out
