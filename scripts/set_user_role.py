"""
Apply a CLIENT-CONFIRMED role correction (e.g. 'doctorm' stored as Patient).

Roles are never changed automatically. Run scripts/db_audit.py, get written
confirmation from the client, then:

  python scripts/set_user_role.py --user-id 42 --role Doctor --department Cardiology \
      --specialization Cardiology --license IMC-12345 --authorized-by "Client approval 2026-12-04"

* Keeps the user ID and all existing rows. An existing patients profile is
  NOT deleted (appointments/lab tests may reference it) - it is reported.
* When promoting to Doctor, a doctors profile row is created if missing.
* Existing sessions of the user are revoked and outstanding OTPs invalidated.
* A backup is taken first; an audit record is written.
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser, confirm  # noqa: E402


def set_role(conn, user_id, new_role, authorized_by, department=None, specialization=None, license_number=None):
    from otp_service import invalidate_user_otps
    from utils.account_service import AccountError, audit
    from utils.auth_utils import normalize_role
    role = normalize_role(new_role)
    if not role:
        raise AccountError('Unsupported role')
    user = conn.execute('SELECT id, username, role, full_name, email FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        raise AccountError('User not found')
    old = user['role']
    if normalize_role(old) == role and old == role:
        raise AccountError('User already has this role')
    notes = []
    if role == 'Doctor':
        has_doc = conn.execute('SELECT id FROM doctors WHERE user_id = ?', (user_id,)).fetchone()
        if not has_doc:
            if not department:
                raise AccountError('--department is required to create the doctor profile')
            conn.execute('''INSERT INTO doctors (name, department, email, schedule, user_id, license_number, specialization)
                            VALUES (?, ?, ?, ?, ?, ?, ?)''',
                         (user['full_name'] or user['username'], department, user['email'] or '',
                          'Mon-Fri 09:00-17:00', user_id, license_number, specialization or department))
            notes.append('doctor profile created')
    if conn.execute('SELECT 1 FROM patients WHERE user_id = ?', (user_id,)).fetchone() and role != 'Patient':
        notes.append('existing patients profile kept (review with client)')
    conn.execute('UPDATE users SET role = ?, session_version = COALESCE(session_version, 0) + 1 WHERE id = ?',
                 (role, user_id))
    invalidate_user_otps(user_id, conn=conn)
    audit(conn, 'role_changed', f'cli:set_user_role authorized_by={authorized_by[:120]}', user_id,
          f'{old} -> {role}; ' + '; '.join(notes))
    return {'user_id': user_id, 'username': user['username'], 'old_role': old, 'new_role': role, 'notes': notes}


def main():
    parser = base_parser('Apply a client-confirmed role correction')
    parser.add_argument('--user-id', type=int, required=True)
    parser.add_argument('--role', required=True)
    parser.add_argument('--department')
    parser.add_argument('--specialization')
    parser.add_argument('--license')
    parser.add_argument('--authorized-by', required=True)
    parser.add_argument('--yes', action='store_true')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from database import db_setup
    from utils.account_service import AccountError

    db_setup.bootstrap_database()  # pending additive migrations only, backed up first
    conn = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        user = conn.execute('SELECT id, username, role FROM users WHERE id = ?', (args.user_id,)).fetchone()
        if not user:
            raise SystemExit('ERROR: user not found')
        print(f'User id={user["id"]} {user["username"]!r}: {user["role"]} -> {args.role}')
        if not args.yes and not confirm('Client has confirmed this change in writing?', 'YES'):
            raise SystemExit('Cancelled')
        backup = db_setup.backup_database('pre-role-change')
        conn.execute('BEGIN IMMEDIATE')
        try:
            result = set_role(conn, args.user_id, args.role, args.authorized_by,
                              args.department, args.specialization, args.license)
            conn.commit()
        except AccountError as e:
            conn.rollback()
            raise SystemExit(f'ERROR: {e}; nothing changed')
        print('Done:', result)
        print(f'Rollback: python scripts/db_backup.py restore "{backup}"')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
