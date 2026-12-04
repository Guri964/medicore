"""
Hash legacy plaintext passwords in the users table (Werkzeug scrypt/pbkdf2).

  python scripts/migrate_passwords.py            # dry run: counts only
  python scripts/migrate_passwords.py --apply    # backup, then hash in one transaction

* Already-hashed values are left untouched (idempotent).
* Each new hash is verified against the original value before committing.
* User IDs, usernames and every other column are unchanged.
* Password values are never printed or logged.

Rollback: restore the backup printed by --apply
  python scripts/db_backup.py restore <backup-file>
The backup still contains the plaintext passwords - delete it securely once
you have verified the migration.
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser  # noqa: E402


def migrate(conn):
    """Hash every plaintext password. Returns number of rows migrated. Caller commits."""
    from utils.auth_utils import hash_password, is_password_hashed, verify_password
    rows = conn.execute('SELECT id, password FROM users').fetchall()
    migrated = 0
    for user_id, stored in rows:
        if stored is None or stored == '' or is_password_hashed(stored):
            continue
        new_hash = hash_password(stored)
        ok, _ = verify_password(new_hash, stored)
        if not ok:
            raise RuntimeError(f'Hash verification failed for user id {user_id}; aborting')
        conn.execute('UPDATE users SET password = ? WHERE id = ?', (new_hash, user_id))
        migrated += 1
    return migrated


def counts(conn):
    from utils.auth_utils import is_password_hashed
    rows = conn.execute('SELECT password FROM users').fetchall()
    hashed = sum(1 for (p,) in rows if is_password_hashed(p))
    empty = sum(1 for (p,) in rows if not p)
    return len(rows), hashed, len(rows) - hashed - empty, empty


def main():
    parser = base_parser('Hash legacy plaintext passwords')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from database import db_setup

    conn = sqlite3.connect(db_path)
    total, hashed, plain, empty = counts(conn)
    print(f'Database: {db_path}')
    print(f'Users: {total} | already hashed: {hashed} | plaintext: {plain} | empty: {empty}')
    if not plain:
        print('Nothing to migrate.')
        conn.close()
        return
    if not args.apply:
        print('Dry run only. Re-run with --apply to back up and migrate.')
        conn.close()
        return
    conn.close()

    backup = db_setup.backup_database('pre-password-migration')
    print(f'Backup created (contains plaintext passwords - protect/delete after verification): {backup}')
    db_setup.ensure_schema()  # additive only; guarantees auth_audit_log exists
    conn = sqlite3.connect(db_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        migrated = migrate(conn)
        conn.execute(
            'INSERT INTO auth_audit_log (event, actor, details, created_at) VALUES (?, ?, ?, ?)',
            ('passwords_migrated', 'cli', f'rows={migrated}', db_setup.utc_now_str()))
        conn.commit()
    except Exception:
        conn.rollback()
        print('Migration failed - no changes were committed.')
        raise
    total, hashed, plain, empty = counts(conn)
    conn.close()
    print(f'Migrated {migrated} password(s). Now: hashed={hashed}, plaintext={plain}, empty={empty}')
    print('Recommendation: because these passwords were stored in plaintext, ask affected users to set new '
          'passwords (see CLIENT_ACTION_CHECKLIST.md).')
    print(f'Rollback: python scripts/db_backup.py restore "{backup}"')


if __name__ == '__main__':
    main()
