"""Database path, non-destructive migration, audit and password-migration tests
(run against SIMULATED legacy databases built with the original schema)."""
import hashlib
import os
import sqlite3
import subprocess
import sys

import pytest

from conftest import PROJECT_ROOT
from database import db_setup
from legacy_db import build_legacy_db, snapshot
from utils.auth_utils import is_password_hashed, verify_password

SCRIPTS = os.path.join(PROJECT_ROOT, 'scripts')
NEW_COLUMNS = {'users.session_version', 'user_otps.attempts', 'users.last_active',
               'lab_tests.report_content', 'appointments.reminder_sent'}


def _sha(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _run(name, *args, db=None):
    env = dict(os.environ)
    env.pop('MEDICORE_DB_PATH', None)
    cmd = [sys.executable, os.path.join(SCRIPTS, name)] + (['--db', db] if db else []) + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, env=env, cwd='/', timeout=180)


@pytest.fixture
def legacy(tmp_path, monkeypatch):
    path = str(tmp_path / 'legacy.db')
    passwords = build_legacy_db(path)
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    monkeypatch.setattr(db_setup, 'BACKUP_DIR', None)
    return path, passwords


# ---------------------------------------------------------------- path resolution
def test_db_path_independent_of_working_directory(tmp_path):
    code = 'from database import db_setup; print(db_setup.DB_PATH)'
    env = {k: v for k, v in os.environ.items() if k != 'MEDICORE_DB_PATH'}
    env['PYTHONPATH'] = PROJECT_ROOT
    outs = {subprocess.run([sys.executable, '-c', code], cwd=cwd, env=env, capture_output=True, text=True).stdout.strip()
            for cwd in ('/', str(tmp_path), PROJECT_ROOT)}
    assert outs == {os.path.join(PROJECT_ROOT, 'database', 'hospital.db')}


def test_db_path_env_override_relative_to_project(tmp_path):
    code = 'from database import db_setup; print(db_setup.DB_PATH)'
    env = dict(os.environ, PYTHONPATH=PROJECT_ROOT, MEDICORE_DB_PATH='database/test_override.db')
    out = subprocess.run([sys.executable, '-c', code], cwd=str(tmp_path), env=env, capture_output=True, text=True).stdout.strip()
    assert out == os.path.join(PROJECT_ROOT, 'database', 'test_override.db')


# ---------------------------------------------------------------- migrations
@pytest.mark.parametrize('very_old', [False, True])
def test_bootstrap_migration_is_non_destructive(tmp_path, monkeypatch, very_old):
    path = str(tmp_path / 'legacy.db')
    build_legacy_db(path, very_old=very_old)
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    monkeypatch.setattr(db_setup, 'BACKUP_DIR', None)
    before = snapshot(path)
    fk_before = sqlite3.connect(path).execute('PRAGMA foreign_key_check').fetchall()

    result = db_setup.bootstrap_database()
    assert result['created'] is False and result['backup'] and os.path.exists(result['backup'])
    assert _sha(result['backup']) and snapshot(result['backup']) == before      # backup == original

    after = snapshot(path)
    for table, data in before.items():
        cols = data['columns']
        after_rows = sqlite3.connect(path).execute(f'SELECT {", ".join(cols)} FROM {table} ORDER BY id').fetchall()
        if table == 'user_otps':
            # Only change: outstanding legacy OTPs are marked used.
            assert [r[:4] for r in after_rows] == [r[:4] for r in data['rows']]
            assert all(r[cols.index('used')] == 1 for r in after_rows)
        else:
            assert after_rows == data['rows'], table          # same IDs, same values
    conn = sqlite3.connect(path)
    cols = {f'{t}.{r[1]}' for t in after for r in conn.execute(f'PRAGMA table_info({t})')}
    assert NEW_COLUMNS <= cols
    assert {'auth_audit_log', 'user_otps'} <= set(after)
    assert conn.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 45
    assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert conn.execute('PRAGMA foreign_key_check').fetchall() == fk_before
    conn.close()

    # idempotent: second start-up changes nothing and makes no new backup
    again = db_setup.bootstrap_database()
    assert again['applied'] == [] and again['backup'] is None


def test_restore_rolls_back(legacy):
    path, _ = legacy
    before = snapshot(path)
    result = db_setup.bootstrap_database()
    assert snapshot(path) != before
    db_setup.restore_database(result['backup'])
    assert snapshot(path) == before


def test_migrate_db_script_dry_run_then_apply(legacy):
    path, _ = legacy
    digest = _sha(path)
    r = _run('migrate_db.py', db=path)
    assert r.returncode == 0 and 'Pending changes' in r.stdout and 'Dry run' in r.stdout
    assert _sha(path) == digest                                   # dry run wrote nothing
    r = _run('migrate_db.py', '--apply', db=path)
    assert r.returncode == 0 and 'integrity_check: ok' in r.stdout, r.stdout + r.stderr
    assert '+ add column users.session_version' in r.stdout and 'NOT applied' not in r.stdout
    assert 'up to date' in _run('migrate_db.py', db=path).stdout


def test_ci_duplicate_usernames_block_unique_index_but_not_startup(tmp_path, monkeypatch):
    path = str(tmp_path / 'dup.db')
    build_legacy_db(path)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO users (username, password, role) VALUES ('ADMIN', 'x', 'Patient')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    monkeypatch.setattr(db_setup, 'BACKUP_DIR', None)
    db_setup.bootstrap_database()
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='idx_users_username_ci'").fetchone() is None
    assert conn.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 46


# ---------------------------------------------------------------- password migration
def test_password_migration(legacy):
    path, passwords = legacy
    db_setup.bootstrap_database()
    before = snapshot(path, exclude_columns={'users.password'})
    r = _run('migrate_passwords.py', db=path)
    assert r.returncode == 0 and 'plaintext: 45' in r.stdout and 'Dry run' in r.stdout
    r = _run('migrate_passwords.py', '--apply', db=path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'Migrated 45' in r.stdout
    for pw in set(passwords.values()):
        assert pw not in r.stdout + r.stderr                       # never printed
    after = snapshot(path, exclude_columns={'users.password'})
    after.pop('auth_audit_log'); before.pop('auth_audit_log')
    assert after == before                                         # nothing else changed
    conn = sqlite3.connect(path)
    for uid, stored in conn.execute('SELECT id, password FROM users'):
        assert is_password_hashed(stored)
        assert verify_password(stored, passwords[uid]) == (True, False)
    conn.close()
    assert 'Nothing to migrate' in _run('migrate_passwords.py', '--apply', db=path).stdout   # idempotent


# ---------------------------------------------------------------- audit report
def test_audit_report_on_simulated_45_user_db(legacy, tmp_path):
    path, passwords = legacy
    digest = _sha(path)
    out = str(tmp_path / 'audit.md')
    r = _run('db_audit.py', '--expected-users', '45', '--out', out, db=path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _sha(path) == digest                                    # read-only
    text = open(out, encoding='utf-8').read()
    assert 'Users found: **45**, expected: **45** -> **MATCH**' in text
    doctorm_line = [l for l in text.splitlines() if '| doctorm |' in l and 'suggests Doctor' in l]
    assert doctorm_line and 'do not change automatically' in doctorm_line[0]
    assert text.count('dr..rajesh.kumar@hospital.com') >= 2        # users.email + doctors.email
    assert 'malformed (consecutive dots in local part)' in text
    assert 'Plaintext (legacy, needs migration): **45**' in text
    assert 'integrity_check`: **ok**' in text
    for pw in ('admin123', 'doctor123', 'patient123'):
        assert pw not in text
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT role FROM users WHERE username='doctorm'").fetchone()[0] == 'Patient'   # not promoted


def test_set_user_role_script_for_confirmed_change(legacy):
    path, _ = legacy
    db_setup.bootstrap_database()
    conn = sqlite3.connect(path)
    uid = conn.execute("SELECT id FROM users WHERE username='doctorm'").fetchone()[0]
    pat_rows = conn.execute('SELECT COUNT(*) FROM patients WHERE user_id=?', (uid,)).fetchone()[0]
    conn.close()
    r = _run('set_user_role.py', '--user-id', str(uid), '--role', 'Doctor', '--department', 'Cardiology',
             '--authorized-by', 'QA simulated client confirmation', '--yes', db=path)
    assert r.returncode == 0, r.stdout + r.stderr
    conn = sqlite3.connect(path)
    assert conn.execute('SELECT role FROM users WHERE id=?', (uid,)).fetchone()[0] == 'Doctor'
    assert conn.execute('SELECT COUNT(*) FROM doctors WHERE user_id=?', (uid,)).fetchone()[0] == 1
    assert conn.execute('SELECT COUNT(*) FROM patients WHERE user_id=?', (uid,)).fetchone()[0] == pat_rows  # kept
    assert conn.execute("SELECT COUNT(*) FROM auth_audit_log WHERE event='role_changed'").fetchone()[0] == 1


def test_new_database_seed_has_no_plaintext_or_malformed_emails(tmp_path, monkeypatch):
    from utils.auth_utils import validate_email
    path = str(tmp_path / 'new.db')
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    assert db_setup.bootstrap_database()['created'] is True
    conn = sqlite3.connect(path)
    rows = conn.execute('SELECT email, password FROM users').fetchall()
    assert len(rows) == 34
    assert all(validate_email(e)[0] and e.endswith('.example') for e, _ in rows)
    assert all(is_password_hashed(p) for _, p in rows)
    assert 'gmail.com' not in ''.join(e for e, _ in rows)


def test_update_user_email_list_is_read_only_and_cli_update_works(legacy):
    path, _ = legacy
    digest = _sha(path)
    r = _run('update_user_email.py', '--list', db=path)
    assert r.returncode == 0 and 'dr..rajesh.kumar@hospital.com' in r.stdout
    assert _sha(path) == digest                                    # listing never writes
    conn = sqlite3.connect(path)
    uid = conn.execute("SELECT id FROM users WHERE email = 'dr..rajesh.kumar@hospital.com'").fetchone()[0]
    conn.close()
    env = dict(os.environ)
    env.pop('MEDICORE_DB_PATH', None)
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'update_user_email.py'), '--db', path,
                        '--user-id', str(uid), '--yes'], input='rajesh.verified@client-hospital.in\n'
                       'rajesh.verified@client-hospital.in\n', capture_output=True, text=True, env=env, cwd='/', timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    conn = sqlite3.connect(path)
    assert conn.execute('SELECT email FROM users WHERE id=?', (uid,)).fetchone()[0] == 'rajesh.verified@client-hospital.in'
    assert conn.execute('SELECT email FROM doctors WHERE user_id=?', (uid,)).fetchone()[0] == 'rajesh.verified@client-hospital.in'
    assert conn.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 45
    # admin accounts are refused by this tool
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'update_user_email.py'), '--db', path,
                        '--user-id', '1', '--yes'], input='x@client-hospital.in\nx@client-hospital.in\n',
                       capture_output=True, text=True, env=env, cwd='/', timeout=60)
    assert r.returncode != 0 and 'transfer' in (r.stdout + r.stderr)
