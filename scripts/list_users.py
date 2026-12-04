"""
READ-ONLY listing of user accounts - find a user ID, check who is an
Administrator, and confirm whether each e-mail address can receive OTPs.
The database is opened in read-only mode; nothing is ever modified.

Examples:
  python scripts/list_users.py --role Administrator
  python scripts/list_users.py --search priya
  python scripts/list_users.py --user-id 1
  python scripts/list_users.py --audit 10        (last 10 security/audit events)

E-mail status column:
  OK            valid address; OTPs can be delivered
  INVALID       malformed (e.g. two dots in a row) - cannot log in until corrected
  PLACEHOLDER   placeholder/reserved domain (e.g. hospital.com, example.com) - cannot log in
  MISSING       no address
"""
import os
import sqlite3
import sys
from urllib.request import pathname2url

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser  # noqa: E402


def email_status(email):
    from utils.auth_utils import is_placeholder_email, validate_email
    if not (email or '').strip():
        return 'MISSING'
    if not validate_email(email)[0]:
        return 'INVALID'
    if is_placeholder_email(email):
        return 'PLACEHOLDER'
    return 'OK'


def open_read_only(db_path):
    conn = sqlite3.connect(f'file:{pathname2url(os.path.abspath(db_path))}?mode=ro', uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def main():
    parser = base_parser('List user accounts (read-only)')
    parser.add_argument('--role', help='Patient, Doctor, Administrator (or Admin) or Lab')
    parser.add_argument('--search', help='part of the username, full name or e-mail (case-insensitive)')
    parser.add_argument('--user-id', type=int)
    parser.add_argument('--audit', type=int, metavar='N', help='show the last N audit-log events instead')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from utils.auth_utils import normalize_role

    conn = open_read_only(db_path)
    try:
        if args.audit:
            has_table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_audit_log'").fetchone()
            if not has_table:
                print('No audit log yet (it is created the first time the updated application or a script runs).')
                return
            rows = conn.execute('SELECT id, created_at, event, target_user_id, actor, details FROM auth_audit_log '
                                'ORDER BY id DESC LIMIT ?', (args.audit,)).fetchall()
            print(f'Last {len(rows)} audit event(s), newest first (times are UTC):')
            for r in rows:
                print(f'  #{r["id"]:<5} {r["created_at"]}  {r["event"]:<22} user_id={r["target_user_id"]}  '
                      f'by={r["actor"]}  {r["details"] or ""}')
            return

        query = 'SELECT id, username, role, full_name, email FROM users'
        clauses, params = [], []
        if args.user_id is not None:
            clauses.append('id = ?')
            params.append(args.user_id)
        if args.search:
            clauses.append('(lower(username) LIKE ? OR lower(full_name) LIKE ? OR lower(email) LIKE ?)')
            like = f'%{args.search.strip().lower()}%'
            params += [like, like, like]
        if clauses:
            query += ' WHERE ' + ' AND '.join(clauses)
        rows = conn.execute(query + ' ORDER BY id', params).fetchall()

        if args.role:
            wanted = normalize_role(args.role)
            if not wanted:
                raise SystemExit(f'ERROR: unsupported role {args.role!r}; use Patient, Doctor, Administrator or Lab')
            rows = [r for r in rows if normalize_role(r['role']) == wanted]

        if not rows:
            print('No matching users.')
            return
        print(f'{"ID":>4}  {"Username":<20} {"Role":<14} {"Full name":<24} {"E-mail status":<13} E-mail')
        print('-' * 110)
        for r in rows:
            print(f'{r["id"]:>4}  {(r["username"] or "")[:20]:<20} {(r["role"] or "")[:14]:<14} '
                  f'{(r["full_name"] or "")[:24]:<24} {email_status(r["email"]):<13} {r["email"] or ""}')
        admins = sum(1 for r in conn.execute('SELECT role, email FROM users')
                     if normalize_role(r['role']) == 'Administrator' and email_status(r['email']) == 'OK')
        print(f'\n{len(rows)} user(s) shown. Administrators able to receive OTPs (whole database): {admins}')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
