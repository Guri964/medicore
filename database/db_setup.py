import sqlite3
import os
import secrets
import logging
from datetime import datetime, timedelta, timezone
import random

logger = logging.getLogger('medicore.db')

# Directory containing this file, resolved to an absolute path so the
# database location never depends on the current working directory.
DATABASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(DATABASE_DIR)
# Optional override; by default backups go to a 'backups' folder next to the DB file.
BACKUP_DIR = None


def _resolve_db_path():
    """
    Resolve the SQLite path.

    * Default: <project>/database/hospital.db (unchanged location).
    * Optional override: MEDICORE_DB_PATH (relative paths are resolved
      against the project root, not the working directory). Used for
      isolated test databases.
    """
    override = os.getenv('MEDICORE_DB_PATH', '').strip()
    if override:
        if not os.path.isabs(override):
            override = os.path.join(PROJECT_ROOT, override)
        return os.path.abspath(override)
    return os.path.join(DATABASE_DIR, 'hospital.db')


DB_PATH = _resolve_db_path()


def get_backup_dir(db_path=None):
    if BACKUP_DIR:
        return BACKUP_DIR
    env_dir = os.getenv('MEDICORE_BACKUP_DIR', '').strip()
    if env_dir:
        return os.path.abspath(env_dir if os.path.isabs(env_dir) else os.path.join(PROJECT_ROOT, env_dir))
    return os.path.join(os.path.dirname(os.path.abspath(db_path or DB_PATH)), 'backups')


def get_db_connection():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def utc_now_str():
    """UTC timestamp in the same format SQLite's CURRENT_TIMESTAMP uses."""
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


# ---------------------------------------------------------------------------
# Backups (sqlite3 online backup API - safe while the app is running)
# ---------------------------------------------------------------------------
def backup_database(label='manual', db_path=None, backup_dir=None):
    """Create a consistent copy of the database and return its path."""
    db_path = db_path or DB_PATH
    if not os.path.exists(db_path):
        raise FileNotFoundError(f'Database not found: {db_path}')
    backup_dir = backup_dir or get_backup_dir(db_path)
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    safe_label = ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in label)
    base = os.path.splitext(os.path.basename(db_path))[0]
    dest = os.path.join(backup_dir, f'{base}-{stamp}-{safe_label}.db')
    src = sqlite3.connect(db_path, timeout=15)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest


def restore_database(backup_path, db_path=None):
    """Restore a backup over the live database (a safety copy is taken first)."""
    db_path = db_path or DB_PATH
    if not os.path.exists(backup_path):
        raise FileNotFoundError(backup_path)
    safety = backup_database('pre-restore', db_path=db_path) if os.path.exists(db_path) else None
    src = sqlite3.connect(backup_path)
    dst = sqlite3.connect(db_path, timeout=15)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return safety


# ---------------------------------------------------------------------------
# Non-destructive schema migrations
# ---------------------------------------------------------------------------
# Every step only ADDS tables / columns / indexes. Nothing is dropped,
# renamed or rewritten, so existing rows, IDs and relationships are kept.
_ADDITIVE_COLUMNS = [
    # (table, column, definition)
    ('users', 'last_active', 'TIMESTAMP'),
    ('users', 'session_version', 'INTEGER NOT NULL DEFAULT 0'),
    ('appointments', 'reminder_sent', 'INTEGER DEFAULT 0'),
    ('lab_tests', 'report_content', 'TEXT'),
    ('user_otps', 'attempts', 'INTEGER NOT NULL DEFAULT 0'),
]


def _table_exists(conn, table):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def _columns(conn, table):
    return {row[1] for row in conn.execute(f'PRAGMA table_info({table})')}


def _index_exists(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", (name,)
    ).fetchone() is not None


def case_insensitive_username_duplicates(conn):
    return conn.execute(
        """SELECT lower(trim(username)) AS norm, COUNT(*) AS n, group_concat(id) AS ids
           FROM users GROUP BY lower(trim(username)) HAVING COUNT(*) > 1"""
    ).fetchall()


def pending_schema_changes(conn):
    """List the additive changes ensure_schema() would apply (for dry runs)."""
    changes = []
    for table in ('user_otps', 'auth_audit_log'):
        if not _table_exists(conn, table):
            changes.append(f'create table {table}')
    for table, column, _ in _ADDITIVE_COLUMNS:
        if _table_exists(conn, table) and column not in _columns(conn, table):
            changes.append(f'add column {table}.{column}')
        elif not _table_exists(conn, table) and table == 'user_otps':
            pass  # created with the column
    if _table_exists(conn, 'users') and not _index_exists(conn, 'idx_users_username_ci'):
        if not case_insensitive_username_duplicates(conn):
            changes.append('create unique index idx_users_username_ci')
    if _table_exists(conn, 'user_otps') and not _index_exists(conn, 'idx_user_otps_user'):
        changes.append('create index idx_user_otps_user')
    return changes


def ensure_schema(conn=None):
    """
    Apply additive, idempotent migrations. Returns the list of applied changes.
    Safe to run on every start-up.
    """
    own = conn is None
    if own:
        conn = sqlite3.connect(DB_PATH, timeout=15)
    applied = []
    try:
        cur = conn.cursor()
        if not _table_exists(conn, 'user_otps'):
            cur.execute('''
            CREATE TABLE IF NOT EXISTS user_otps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                otp_hash TEXT NOT NULL,
                expires_at TIMESTAMP NOT NULL,
                used INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                attempts INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )''')
            applied.append('create table user_otps')

        if not _table_exists(conn, 'auth_audit_log'):
            cur.execute('''
            CREATE TABLE IF NOT EXISTS auth_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event TEXT NOT NULL,
                actor TEXT,
                target_user_id INTEGER,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            applied.append('create table auth_audit_log')

        for table, column, definition in _ADDITIVE_COLUMNS:
            if _table_exists(conn, table) and column not in _columns(conn, table):
                cur.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
                applied.append(f'add column {table}.{column}')
                if table == 'user_otps' and column == 'attempts':
                    # One-time: OTPs issued by the previous implementation used
                    # an unsalted hash and local-time expiry. They are short-lived,
                    # so invalidate any still outstanding (rows are kept).
                    cur.execute('UPDATE user_otps SET used = 1 WHERE used = 0')

        if _table_exists(conn, 'users') and not _index_exists(conn, 'idx_users_username_ci'):
            dups = case_insensitive_username_duplicates(conn)
            if dups:
                logger.warning(
                    '[DB] Case-insensitive duplicate usernames exist (%d group(s)); '
                    'unique index NOT created. Run scripts/db_audit.py.', len(dups))
            else:
                cur.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_ci '
                            'ON users (lower(trim(username)))')
                applied.append('create unique index idx_users_username_ci')

        if _table_exists(conn, 'user_otps') and not _index_exists(conn, 'idx_user_otps_user'):
            cur.execute('CREATE INDEX IF NOT EXISTS idx_user_otps_user ON user_otps (user_id, used)')
            applied.append('create index idx_user_otps_user')

        conn.commit()
    finally:
        if own:
            conn.close()
    return applied


def bootstrap_database():
    """
    Start-up entry point.

    * New install (no DB file): create tables and demo seed data.
    * Existing DB: back it up ONLY if additive migrations are pending, then
      apply them. Existing data is never deleted or recreated.
    """
    if not os.path.exists(DB_PATH):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        initialize_database()
        seed_sample_data()
        logger.info('[DB] New database initialised with sample data at %s', DB_PATH)
        return {'created': True, 'applied': [], 'backup': None}

    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        pending = pending_schema_changes(conn)
    finally:
        conn.close()
    backup_path = None
    applied = []
    if pending:
        backup_path = backup_database('pre-schema-migration')
        logger.info('[DB] Backup created before schema migration: %s', backup_path)
        initialize_database()  # CREATE TABLE IF NOT EXISTS for any missing tables
        applied = ensure_schema()
        logger.info('[DB] Applied schema changes: %s', ', '.join(applied) or 'none')
    return {'created': False, 'applied': applied, 'backup': backup_path}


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
        last_active TIMESTAMP,
        session_version INTEGER NOT NULL DEFAULT 0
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
        attempts INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    conn.commit()
    # Additive migrations for databases created by older versions
    # (reminder_sent, last_active, report_content, session_version, OTP attempts...)
    ensure_schema(conn)
    conn.close()

# Demo seed data uses the RFC 2606 reserved domain ".example", which can never
# receive mail, so no OTP is ever sent to a real third party by accident.
SEED_EMAIL_DOMAIN = 'medicore.example'


def _seed_password_hash():
    """Seeded demo accounts get a random (unknown) password, stored hashed.
    Login is OTP-based, so nobody needs these values."""
    from utils.auth_utils import hash_password
    return hash_password(secrets.token_urlsafe(16))


def _seed_email(display_name):
    """'Dr. Rajesh Kumar' -> 'rajesh.kumar@medicore.example' (no 'dr..' artefact)."""
    parts = [p.strip('.').lower() for p in display_name.split()]
    parts = [p for p in parts if p and p not in ('dr', 'mr', 'mrs', 'ms')]
    return f"{'.'.join(parts)}@{SEED_EMAIL_DOMAIN}"


def seed_sample_data():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        # Admin Account - the real admin address is never hardcoded. Set
        # SEED_ADMIN_EMAIL before the first run, or use
        # scripts/transfer_admin_email.py afterwards.
        admin_email = os.getenv('SEED_ADMIN_EMAIL', '').strip() or f'admin@{SEED_EMAIL_DOMAIN}'
        cursor.execute('''INSERT INTO users (username, password, email, role, full_name, contact) 
                          VALUES (?, ?, ?, ?, ?, ?)''', 
                         ('admin', _seed_password_hash(), admin_email, 'Administrator', 'System Administrator', '9876543210'))
                         
        # Lab Account
        cursor.execute('''INSERT INTO users (username, password, email, role, full_name, contact) 
                          VALUES (?, ?, ?, ?, ?, ?)''', 
                         ('lab_tech', _seed_password_hash(), f'lab@{SEED_EMAIL_DOMAIN}', 'Lab', 'Lab Technician', '9876543211'))
        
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
                email = _seed_email(name)
                
                # Create User
                cursor.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                             (username, _seed_password_hash(), email, 'Doctor', name, f'98765000{doc_counter:02d}'))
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
            email = _seed_email(name)
            contact = f'98765111{pat_counter:02d}'
            
            # Create User
            cursor.execute('INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
                         (username, _seed_password_hash(), email, 'Patient', name, contact))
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
    import sys
    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    logging.basicConfig(level=logging.INFO)
    result = bootstrap_database()
    print(f"Database ready at {DB_PATH}: {result}")