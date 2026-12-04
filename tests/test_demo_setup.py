"""scripts/prepare_demo_db.py builds a separate demo database and never touches hospital.db."""
import os
import sqlite3
import subprocess
import sys

from conftest import PROJECT_ROOT

SCRIPT = os.path.join(PROJECT_ROOT, 'scripts', 'prepare_demo_db.py')


def _run(*args):
    env = {k: v for k, v in os.environ.items() if k != 'MEDICORE_DB_PATH'}
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env, cwd='/', timeout=120)


def test_demo_db_reproduces_client_cases(tmp_path):
    out = str(tmp_path / 'demo.db')
    r = _run('--out', out, '--email', 'presenter@medicore-qa.dev')
    assert r.returncode == 0, r.stdout + r.stderr
    conn = sqlite3.connect(out)
    emails = dict(conn.execute('SELECT username, email FROM users'))
    assert emails['admin'] == 'presenter+admin@medicore-qa.dev'
    assert emails['dr.rajesh1'] == 'presenter+doctor@medicore-qa.dev'
    assert emails['dr.priya2'] == 'dr..priya.sharma@hospital.com'
    assert conn.execute("SELECT role FROM users WHERE username='doctorm'").fetchone()[0] == 'Patient'
    assert not os.path.exists(os.path.join(PROJECT_ROOT, 'database', 'demo.db'))
    r = _run('--out', out, '--email', 'presenter@medicore-qa.dev')            # no silent overwrite
    assert r.returncode != 0 and '--force' in r.stdout + r.stderr


def test_demo_setup_refuses_real_database_and_placeholder_email(tmp_path):
    r = _run('--out', os.path.join('database', 'hospital.db'), '--email', 'presenter@medicore-qa.dev')
    assert r.returncode != 0 and 'refusing to use the real database' in r.stdout + r.stderr
    r = _run('--out', str(tmp_path / 'd.db'), '--email', 'someone@example.com')
    assert r.returncode != 0 and not os.path.exists(tmp_path / 'd.db')
