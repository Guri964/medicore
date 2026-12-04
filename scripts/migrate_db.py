"""
Apply the additive (non-destructive) schema migrations explicitly.

The application also applies these automatically at start-up (with a backup),
but running this script first lets you review the changes.

  python scripts/migrate_db.py            # dry run: list pending changes
  python scripts/migrate_db.py --apply    # backup, then apply

Changes are additive only: new tables (auth_audit_log, user_otps if missing),
new columns (users.session_version, users.last_active, user_otps.attempts,
appointments.reminder_sent, lab_tests.report_content) and indexes. No table,
column or row is dropped or rewritten. Outstanding OTPs from the old
implementation are marked used (they expire within 10 minutes anyway).
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser  # noqa: E402


def main():
    parser = base_parser('Apply non-destructive schema migrations')
    parser.add_argument('--apply', action='store_true', help='Apply changes (default is a dry run)')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from database import db_setup

    conn = sqlite3.connect(db_path)
    try:
        pending = db_setup.pending_schema_changes(conn)
        dups = db_setup.case_insensitive_username_duplicates(conn)
    finally:
        conn.close()

    print(f'Database: {db_path}')
    print('Pending changes:' if pending else 'Schema is up to date.')
    for change in pending:
        print(f'  - {change}')
    if dups:
        print(f'WARNING: {len(dups)} case-insensitive duplicate username group(s); the case-insensitive '
              'unique index will not be created until they are resolved (see scripts/db_audit.py).')
    if not pending or not args.apply:
        if pending:
            print('\nDry run only. Re-run with --apply to back up and apply.')
        return

    backup = db_setup.backup_database('pre-schema-migration')
    print(f'Backup created: {backup}')
    db_setup.initialize_database()   # CREATE TABLE IF NOT EXISTS + additive ensure_schema()
    db_setup.ensure_schema()
    conn = sqlite3.connect(db_path)
    try:
        remaining = db_setup.pending_schema_changes(conn)
        applied = [c for c in pending if c not in remaining]
        print('Applied:')
        for change in applied:
            print(f'  + {change}')
        for change in remaining:
            print(f'  NOT applied: {change}')
        print('PRAGMA integrity_check:', conn.execute('PRAGMA integrity_check').fetchone()[0])
    finally:
        conn.close()
    print(f'Rollback: python scripts/db_backup.py restore "{backup}"')


if __name__ == '__main__':
    main()
