"""
Backup / restore / list database backups (uses SQLite's online backup API).

  python scripts/db_backup.py backup [--label before-change]
  python scripts/db_backup.py list
  python scripts/db_backup.py restore database/backups/hospital-....db

'restore' first takes a safety backup of the current database. Stop the
application before restoring.
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser, confirm  # noqa: E402


def main():
    parser = base_parser('Backup / restore the MediCore database')
    sub = parser.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('backup')
    b.add_argument('--label', default='manual')
    sub.add_parser('list')
    r = sub.add_parser('restore')
    r.add_argument('backup_file')
    r.add_argument('--yes', action='store_true', help='Skip the confirmation prompt')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from database import db_setup

    if args.cmd == 'backup':
        print('Backup created:', db_setup.backup_database(args.label))
    elif args.cmd == 'list':
        backup_dir = db_setup.get_backup_dir()
        if not os.path.isdir(backup_dir):
            print('No backups yet.')
            return
        for name in sorted(os.listdir(backup_dir)):
            path = os.path.join(backup_dir, name)
            print(f'{os.path.getsize(path):>10}  {path}')
    elif args.cmd == 'restore':
        src = os.path.abspath(args.backup_file)
        check = sqlite3.connect(f'file:{src.replace(chr(92), "/")}?mode=ro', uri=True)
        try:
            status = check.execute('PRAGMA integrity_check').fetchone()[0]
        finally:
            check.close()
        if status != 'ok':
            print(f'Backup failed integrity check ({status}); aborting.')
            sys.exit(1)
        print(f'Restore {src}\n   over {db_path}')
        if not args.yes and not confirm('This replaces the current database contents.', 'RESTORE'):
            print('Cancelled.')
            return
        safety = db_setup.restore_database(src)
        print('Restored. Safety copy of the previous database:', safety)


if __name__ == '__main__':
    main()
