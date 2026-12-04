"""
Shared bootstrap for management scripts.

Every script accepts ``--db PATH`` (defaults to the application database,
<project>/database/hospital.db, or MEDICORE_DB_PATH if set). The path is put
in the environment *before* any project module is imported so that all
modules use the same database.
"""
import argparse
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(PROJECT_ROOT, '.env'))
except ImportError:  # pragma: no cover
    pass


def base_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--db', help='Path to the SQLite database (default: application database)')
    return parser


def apply_db_arg(args):
    """Must be called before importing database.db_setup. Returns the DB path."""
    if args.db:
        os.environ['MEDICORE_DB_PATH'] = os.path.abspath(args.db)
    from database import db_setup
    if not os.path.exists(db_setup.DB_PATH):
        print(f'ERROR: database not found: {db_setup.DB_PATH}')
        sys.exit(2)
    return db_setup.DB_PATH


def confirm(prompt, expected='YES'):
    try:
        answer = input(f'{prompt} Type {expected} to continue: ')
    except EOFError:
        return False
    return answer.strip() == expected
