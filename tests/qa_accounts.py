"""Isolated QA test accounts (shared by pytest fixtures and the frontend test server)."""
from werkzeug.security import generate_password_hash

QA_DOMAIN = 'medicore-qa.dev'
TEST_PASSWORD = 'Str0ngPass!'
FAST_TEST_HASH = generate_password_hash(TEST_PASSWORD, method='pbkdf2:sha256:1000')

QA_ACCOUNTS = [
    # username,        role,            email,                             full name
    ('qa_patient',     'Patient',       f'qa.patient@{QA_DOMAIN}',         'QA Patient'),
    ('QA_Doctor',      'Doctor',        f'qa.doctor@{QA_DOMAIN}',          'Dr. QA Doctor'),
    ('qa_admin',       'Administrator', f'qa.admin@{QA_DOMAIN}',           'QA Administrator'),
    ('qa_lab',         'Lab',           f'qa.lab@{QA_DOMAIN}',             'QA Lab Tech'),
    ('qa_baddoc',      'Doctor',        'dr..bad.doctor@hospital.com',     'Dr. Bad Email'),
    ('qa_placeholder', 'Patient',       'someone@hospital.com',            'Placeholder Patient'),
    ('doctorm',        'Patient',       f'doctorm@{QA_DOMAIN}',            'Doctor M'),
]


def add_user(conn, username, role, email, full_name, password_hash=FAST_TEST_HASH):
    cur = conn.execute(
        'INSERT INTO users (username, password, email, role, full_name, contact) VALUES (?, ?, ?, ?, ?, ?)',
        (username, password_hash, email, role, full_name, '9999999999'))
    uid = cur.lastrowid
    if role == 'Doctor':
        conn.execute('''INSERT INTO doctors (name, department, email, schedule, user_id, license_number, specialization)
                        VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (full_name, 'Cardiology', email, 'Mon-Fri 09:00-17:00', uid, 'QA-1', 'Cardiology'))
    if role == 'Patient':
        conn.execute('INSERT INTO patients (name, contact, department, patient_id, user_id) VALUES (?, ?, ?, ?, ?)',
                     (full_name, '9999999999', 'Cardiology', f'QA{uid}', uid))
    return uid
