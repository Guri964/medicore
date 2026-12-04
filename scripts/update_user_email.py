"""
Correct the e-mail address of a non-administrator account (e.g. doctors with
placeholder addresses such as 'dr..rajesh.kumar@hospital.com').

Equivalent to the "Accounts Needing Email Correction" panel on the admin
dashboard. Administrator accounts must use scripts/transfer_admin_email.py.

  python scripts/update_user_email.py --user-id 3
  python scripts/update_user_email.py --list          # show accounts needing correction

The address is typed interactively (twice). Only enter an address the
account holder has confirmed - never invent one.
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser, confirm  # noqa: E402


def main():
    parser = base_parser('Correct a user e-mail address')
    parser.add_argument('--user-id', type=int)
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--yes', action='store_true')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from database import db_setup
    from utils.account_service import AccountError, change_user_email, list_email_issues

    conn = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        if args.list or not args.user_id:
            issues = list_email_issues(conn)
            print(f'{len(issues)} account(s) need a valid e-mail address:')
            for i in issues:
                print(f'  id={i["id"]:<4} {i["role"]:<13} {i["username"]:<20} {i["email"] or "-":<40} {i["issue"]}'
                      + (f' | doctor profile: {i["doctor_profile_issue"]}' if i['doctor_profile_issue'] else ''))
            return
        user = conn.execute('SELECT id, username, role, full_name, email FROM users WHERE id = ?', (args.user_id,)).fetchone()
        if not user:
            raise SystemExit('ERROR: user not found')
        print(f'Account: id={user["id"]} {user["username"]!r} ({user["role"]}, {user["full_name"]}) current={user["email"]!r}')
        new_email = input('New e-mail: ').strip()
        if new_email.lower() != input('Re-enter new e-mail: ').strip().lower():
            raise SystemExit('ERROR: the addresses do not match')
        if not args.yes and not confirm('Apply this change?', 'YES'):
            raise SystemExit('Cancelled')
        db_setup.bootstrap_database()  # additive schema migrations (backed up first) if pending
        backup = db_setup.backup_database('pre-email-update')
        conn.execute('BEGIN IMMEDIATE')
        try:
            result = change_user_email(conn, user['id'], new_email, 'cli:update_user_email',
                                       forbid_roles=('Administrator',))
            conn.commit()
        except AccountError as e:
            conn.rollback()
            raise SystemExit(f'ERROR: {e}; nothing changed')
        print(f'Updated user id {result["user_id"]}: {result["old_email_masked"]} -> {result["new_email"]} '
              f'(OTPs invalidated: {result["otps_invalidated"]}, sessions revoked)')
        print(f'Backup: {backup}')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
