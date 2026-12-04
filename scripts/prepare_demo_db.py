"""
Create a SEPARATE demo database for recording a walkthrough video.

The real database (database/hospital.db) is never opened or modified.

  python scripts/prepare_demo_db.py                  # asks for your e-mail address
  python scripts/prepare_demo_db.py --force          # re-create the demo database

Then start the app on the demo database (same PowerShell window):
  $env:MEDICORE_DB_PATH = "database\\demo.db"; python app.py

What it sets up (all login codes go to YOUR inbox, using "plus" addresses,
e.g. you+doctor@gmail.com - Gmail and Outlook deliver these to you@gmail.com):
  admin       Administrator  you+admin@...
  dr.rajesh1  Doctor         you+doctor@...
  lab_tech    Lab            you+lab@...
  patient1    Patient        you+patient@...
  doctorm     Patient        you+doctorm@...   (reproduces the client's case: signed up as
                                                "Doctor" with the old code, stored as Patient)
  dr.priya2   Doctor         dr..priya.sharma@hospital.com   (reproduces the client's malformed
                                                doctor e-mail; fix it on camera in the admin panel)
All other demo accounts keep placeholder addresses and cannot receive codes.
"""
import argparse
import os
import secrets
import sqlite3
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB = os.path.normcase(os.path.abspath(os.path.join(PROJECT_ROOT, 'database', 'hospital.db')))

PLUS_ACCOUNTS = [('admin', 'admin'), ('dr.rajesh1', 'doctor'), ('lab_tech', 'lab'), ('patient1', 'patient')]
MALFORMED_DOCTOR = ('dr.priya2', 'dr..priya.sharma@hospital.com')


def plus_address(base, tag):
    local, domain = base.rsplit('@', 1)
    local = local.split('+', 1)[0]
    return f'{local}+{tag}@{domain}'


def main():
    parser = argparse.ArgumentParser(description='Create a separate demo database for a walkthrough video')
    parser.add_argument('--out', default=os.path.join('database', 'demo.db'),
                        help='demo database file (default: database\\demo.db)')
    parser.add_argument('--email', help='your own e-mail address (asked for if omitted)')
    parser.add_argument('--force', action='store_true', help='replace an existing demo database')
    args = parser.parse_args()

    out = args.out if os.path.isabs(args.out) else os.path.join(PROJECT_ROOT, args.out)
    out = os.path.abspath(out)
    if os.path.normcase(out) == REAL_DB or os.path.basename(out).lower() == 'hospital.db':
        raise SystemExit('ERROR: refusing to use the real database (hospital.db). Choose another --out file.')
    if os.path.exists(out):
        if not args.force:
            raise SystemExit(f'ERROR: {out} already exists. Use --force to re-create the demo database.')
        for suffix in ('', '-wal', '-shm', '-journal'):
            if os.path.exists(out + suffix):
                os.remove(out + suffix)

    os.environ['MEDICORE_DB_PATH'] = out          # must be set before importing project modules
    sys.path.insert(0, PROJECT_ROOT)
    from database import db_setup
    from utils.account_service import change_user_email
    from utils.auth_utils import hash_password, is_placeholder_email, validate_email

    base = args.email or input('Your own e-mail address (codes for every demo account go here): ').strip()
    ok, base = validate_email(base)
    if not ok or is_placeholder_email(base):
        raise SystemExit('ERROR: please enter a real e-mail address that you can open.')

    db_setup.bootstrap_database()
    conn = sqlite3.connect(out, isolation_level=None)
    conn.row_factory = sqlite3.Row

    def user_id(username):
        row = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
        if not row:
            raise SystemExit(f'ERROR: demo account {username!r} not found in the sample data')
        return row['id']

    try:
        conn.execute('BEGIN IMMEDIATE')
        rows = []
        for username, tag in PLUS_ACCOUNTS:
            uid = user_id(username)
            address = plus_address(base, tag)
            change_user_email(conn, uid, address, 'demo-setup')
            role = conn.execute('SELECT role FROM users WHERE id = ?', (uid,)).fetchone()['role']
            rows.append((username, role, address, 'can log in'))

        # Reproduce the client's malformed doctor e-mail (demo database only).
        uid = user_id(MALFORMED_DOCTOR[0])
        conn.execute('UPDATE users SET email = ? WHERE id = ?', (MALFORMED_DOCTOR[1], uid))
        conn.execute('UPDATE doctors SET email = ? WHERE user_id = ?', (MALFORMED_DOCTOR[1], uid))
        rows.append((MALFORMED_DOCTOR[0], 'Doctor', MALFORMED_DOCTOR[1], 'NO code until fixed in admin panel'))

        # Reproduce 'doctorm': registered via the old sign-up page as "Doctor" but stored as Patient.
        address = plus_address(base, 'doctorm')
        cur = conn.execute('INSERT INTO users (username, password, email, role, full_name, contact) '
                           'VALUES (?, ?, ?, ?, ?, ?)',
                           ('doctorm', hash_password(secrets.token_urlsafe(16)), address, 'Patient',
                            'Doctor M', '9000000000'))
        conn.execute('INSERT INTO patients (name, contact, patient_id, user_id) VALUES (?, ?, ?, ?)',
                     ('Doctor M', '9000000000', f'p{cur.lastrowid}', cur.lastrowid))
        rows.append(('doctorm', 'Patient', address, 'Patient card works; Doctor card gets no code'))
        conn.execute('COMMIT')
    except BaseException:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        raise
    finally:
        conn.close()

    print(f'Demo database created: {out}')
    print('The real database (database\\hospital.db) was not touched.\n')
    print(f'{"Username":<12} {"Role":<14} {"E-mail":<40} Note')
    print('-' * 100)
    for username, role, address, note in rows:
        print(f'{username:<12} {role:<14} {address:<40} {note}')
    print('\nStart the app on the demo database (same PowerShell window):')
    print('  $env:MEDICORE_DB_PATH = "database\\demo.db"; python app.py')


if __name__ == '__main__':
    main()
