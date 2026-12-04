"""
Change the role of an EXISTING user - including granting or removing
Administrator privileges. Roles are never changed automatically.

Find the user ID first (read-only):
  python scripts/list_users.py --search <name>

Examples:
  # grant Administrator to an existing user (their e-mail must be valid,
  # because administrators log in with an e-mailed OTP)
  python scripts/set_user_role.py --user-id 12 --role Administrator --authorized-by "Hospital director, 2026-12-04"

  # remove Administrator from a user (refused if they are the last administrator)
  python scripts/set_user_role.py --user-id 12 --role Doctor --authorized-by "..."

  # confirmed correction, e.g. 'doctorm' stored as Patient
  python scripts/set_user_role.py --user-id 42 --role Doctor --department Cardiology \\
      --specialization Cardiology --license IMC-12345 --authorized-by "Client approval 2026-12-04"

Safety rules:
* Keeps the user ID, username, e-mail and all existing rows; nothing is deleted.
* Granting Administrator requires a valid, non-placeholder e-mail address and
  typing the username to confirm (protects against a mistyped ID).
* Removing Administrator is refused if no other administrator with a valid
  e-mail address would remain (prevents locking everyone out).
* When changing to Doctor a doctors profile is created if missing; when
  changing to Patient a patients profile is created if missing. Other
  existing profiles are kept and reported.
* Existing sessions of the user are revoked and outstanding OTPs invalidated.
* A backup is taken first; an audit record is written (auth_audit_log).
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser, confirm  # noqa: E402


def count_usable_admins(conn, exclude_user_id=None):
    """Administrators (other than *exclude_user_id*) whose e-mail can receive OTPs."""
    from utils.auth_utils import is_placeholder_email, normalize_role, validate_email
    count = 0
    for row in conn.execute('SELECT id, role, email FROM users'):
        if row[0] == exclude_user_id or normalize_role(row[1]) != 'Administrator':
            continue
        if validate_email(row[2])[0] and not is_placeholder_email(row[2]):
            count += 1
    return count


def check_admin_safety(conn, user, role):
    """Raise AccountError if the change would create an unusable admin or remove the last usable one."""
    from utils.account_service import AccountError
    from utils.auth_utils import is_placeholder_email, normalize_role, validate_email
    if role == 'Administrator':
        if not validate_email(user['email'])[0] or is_placeholder_email(user['email']):
            raise AccountError('This user has no valid e-mail address, so they could not receive the admin login OTP. '
                               'Correct it first (Admin dashboard or scripts/update_user_email.py), then retry')
    if normalize_role(user['role']) == 'Administrator' and role != 'Administrator':
        if count_usable_admins(conn, exclude_user_id=user['id']) == 0:
            raise AccountError('Refusing to remove the last administrator with a valid e-mail address. '
                               'Grant Administrator to another user first')


def set_role(conn, user_id, new_role, authorized_by, department=None, specialization=None, license_number=None):
    from otp_service import invalidate_user_otps
    from utils.account_service import AccountError, audit
    from utils.auth_utils import normalize_role
    role = normalize_role(new_role)
    if not role:
        raise AccountError('Unsupported role')
    user = conn.execute('SELECT id, username, role, full_name, email, contact FROM users WHERE id = ?',
                        (user_id,)).fetchone()
    if not user:
        raise AccountError('User not found')
    old = user['role']
    if old == role:
        raise AccountError('User already has this role')
    check_admin_safety(conn, user, role)
    notes = []
    if role == 'Patient' and not conn.execute('SELECT 1 FROM patients WHERE user_id = ?', (user_id,)).fetchone():
        patient_code = f'p{user_id}'
        if conn.execute('SELECT 1 FROM patients WHERE patient_id = ?', (patient_code,)).fetchone():
            patient_code = None  # keep the UNIQUE constraint; code can be assigned later
        conn.execute('INSERT INTO patients (name, contact, patient_id, user_id) VALUES (?, ?, ?, ?)',
                     (user['full_name'] or user['username'], user['contact'] or '', patient_code, user_id))
        notes.append('patient profile created')
    if role != 'Doctor' and conn.execute('SELECT 1 FROM doctors WHERE user_id = ?', (user_id,)).fetchone():
        notes.append('existing doctor profile kept')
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
        notes.append('existing patient profile kept')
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
    from utils.auth_utils import normalize_role

    db_setup.bootstrap_database()  # pending additive migrations only, backed up first
    conn = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        user = conn.execute('SELECT id, username, role, full_name, email FROM users WHERE id = ?',
                            (args.user_id,)).fetchone()
        if not user:
            raise SystemExit('ERROR: user not found')
        new_role = normalize_role(args.role)
        if not new_role:
            raise SystemExit(f'ERROR: unsupported role {args.role!r}; use Patient, Doctor, Administrator or Lab')
        print(f'User    : id={user["id"]} username={user["username"]!r} name={user["full_name"]!r}')
        print(f'E-mail  : {user["email"]}')
        print(f'Role    : {user["role"]} -> {new_role}')
        if user['role'] == new_role:
            raise SystemExit('ERROR: User already has this role; nothing changed')
        try:
            check_admin_safety(conn, user, new_role)   # refuse before asking / backing up
        except AccountError as e:
            raise SystemExit(f'ERROR: {e}; nothing changed')
        if not args.yes:
            if 'Administrator' in (new_role, normalize_role(user['role'])):
                ok = confirm('Administrator privileges are changing.', user['username'])
            else:
                ok = confirm('Has this change been approved?', 'YES')
            if not ok:
                raise SystemExit('Cancelled; nothing changed')
        backup = db_setup.backup_database('pre-role-change')
        conn.execute('BEGIN IMMEDIATE')
        try:
            result = set_role(conn, args.user_id, args.role, args.authorized_by,
                              args.department, args.specialization, args.license)
            conn.commit()
        except AccountError as e:
            conn.rollback()
            raise SystemExit(f'ERROR: {e}; nothing changed')
        print(f'Backup created: {backup}')
        print(f'Role changed: id={result["user_id"]} {result["username"]!r} {result["old_role"]} -> {result["new_role"]}')
        for note in result['notes']:
            print(f'  note: {note}')
        print('  OTPs invalidated and existing sessions of this user signed out.')
        if result['new_role'] == 'Administrator':
            print('Next: the user signs in at /login with the Admin card; the OTP goes to the e-mail shown above.')
        print(f'Rollback: python scripts/db_backup.py restore "{backup}"')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
