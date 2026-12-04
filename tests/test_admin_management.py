"""
Client self-service administrator management (ADMIN_MANAGEMENT_GUIDE.txt):
interactive admin e-mail transfer with code verification, granting/removing
Administrator safely, the read-only user listing, and the guide's manual SQL.
All e-mail is MOCKED; databases are temporary copies.
"""
import builtins
import hashlib
import os
import re
import runpy
import sqlite3
import subprocess
import sys

import pytest

import app as app_module
from conftest import PROJECT_ROOT, full_login, send_otp
from database import db_setup
from legacy_db import build_legacy_db

SCRIPTS = os.path.join(PROJECT_ROOT, 'scripts')
GUIDE = os.path.join(PROJECT_ROOT, 'ADMIN_MANAGEMENT_GUIDE.txt')
NEW_ADDR = 'handover.admin@medicore-qa.dev'   # QA-only domain, never a real person


def _sha(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _cli(name, *args, db, stdin=''):
    env = {k: v for k, v in os.environ.items() if k != 'MEDICORE_DB_PATH'}
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, name), '--db', db, *args], input=stdin,
                          capture_output=True, text=True, env=env, cwd='/', timeout=120)


def _q(path, sql, params=()):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


@pytest.fixture
def legacy(tmp_path, monkeypatch):
    """Simulated 45-user production database (original schema), migrated like the real upgrade."""
    path = str(tmp_path / 'hospital.db')
    build_legacy_db(path)
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    monkeypatch.setattr(db_setup, 'BACKUP_DIR', None)
    db_setup.bootstrap_database()
    return path


def _backups(path):
    folder = os.path.join(os.path.dirname(path), 'backups')
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def _run_interactive(monkeypatch, script, args, answers, code_override=None):
    """Run a script in-process with scripted keyboard input and a mocked mailer."""
    import utils.email_sender as es
    sent = []

    def fake_send(to, subject, body, *a, **k):
        sent.append({'to': to, 'subject': subject, 'body': body})
        return {'success': True, 'message': 'sent', 'error_type': None}

    queue = list(answers)

    def fake_input(prompt=''):
        if 'code' in prompt.lower() and sent:
            return code_override if code_override is not None else re.search(r'\b(\d{6})\b', sent[-1]['body']).group(1)
        return queue.pop(0)

    monkeypatch.setattr(es, 'send_email', fake_send)
    monkeypatch.setattr(builtins, 'input', fake_input)
    monkeypatch.setattr(sys, 'argv', [script] + args)
    code = 0
    try:
        runpy.run_path(os.path.join(SCRIPTS, script), run_name='__main__')
    except SystemExit as e:
        code = e.code
    return code, sent


# ------------------------------------------------------------- Part 2: e-mail transfer
def test_interactive_transfer_with_emailed_code_then_new_admin_otp_login(legacy, monkeypatch, capsys, mailbox):
    old = _q(legacy, 'SELECT email FROM users WHERE id=1')[0]
    code, sent = _run_interactive(monkeypatch, 'transfer_admin_email.py',
                                  ['--db', legacy, '--authorized-by', 'QA operator - handover - test'],
                                  [NEW_ADDR, NEW_ADDR, 'TRANSFER'])
    out = capsys.readouterr().out
    assert code in (None, 0), out
    assert [m['to'] for m in sent] == [NEW_ADDR]                       # code went ONLY to the new address
    assert 'Address verified.' in out and 'Transfer complete' in out and 'user id preserved : 1' in out
    assert NEW_ADDR not in ''.join(m['body'] for m in sent)            # address not echoed in the mail body
    assert _q(legacy, 'SELECT id, username, role, email FROM users WHERE id=1') == (1, 'admin', 'Administrator', NEW_ADDR)
    assert _q(legacy, 'SELECT COUNT(*) FROM users')[0] == 45
    assert any('pre-admin-email-transfer' in b for b in _backups(legacy))
    assert _q(legacy, "SELECT COUNT(*) FROM auth_audit_log WHERE event='email_changed' AND target_user_id=1")[0] == 1
    # Part 5: OTP login now reaches the new address; the old address gets nothing
    client = app_module.app.test_client()
    full_login(client, mailbox, ' ADMIN ', 'Admin')
    assert [m['to'] for m in mailbox.sent] == [NEW_ADDR] and old != NEW_ADDR
    assert client.get('/admin-dashboard').status_code == 200


def test_interactive_transfer_wrong_code_or_cancel_changes_nothing(legacy, monkeypatch, capsys):
    digest_rows = _q(legacy, 'SELECT email, session_version FROM users WHERE id=1')
    code, _ = _run_interactive(monkeypatch, 'transfer_admin_email.py', ['--db', legacy, '--authorized-by', 'x'],
                               [NEW_ADDR, NEW_ADDR], code_override='000000')
    assert 'address not verified; nothing changed' in str(code)
    code, _ = _run_interactive(monkeypatch, 'transfer_admin_email.py', ['--db', legacy, '--authorized-by', 'x'],
                               [NEW_ADDR, NEW_ADDR, 'transfer'])                 # wrong confirmation word
    assert 'Cancelled' in str(code)
    assert _q(legacy, 'SELECT email, session_version FROM users WHERE id=1') == digest_rows
    assert not any('pre-admin-email-transfer' in b for b in _backups(legacy))


@pytest.mark.parametrize('addr,msg', [('new..admin@medicore-qa.dev', 'invalid e-mail'),
                                      ('admin@hospital.com', 'placeholder'),
                                      ('doctorm@qa-medicore.dev', 'another account already uses')])
def test_transfer_refuses_bad_addresses_before_sending_anything(legacy, monkeypatch, addr, msg):
    code, sent = _run_interactive(monkeypatch, 'transfer_admin_email.py', ['--db', legacy, '--authorized-by', 'x'],
                                  [addr, addr])
    assert msg in str(code) and sent == []


# ------------------------------------------------------------- Parts 3/4: roles
def test_grant_admin_requires_username_confirmation_and_valid_email(legacy):
    before = _backups(legacy)
    r = _cli('set_user_role.py', '--user-id', '4', '--role', 'Administrator', '--authorized-by', 'x', db=legacy)
    assert r.returncode != 0 and 'no valid e-mail address' in r.stdout + r.stderr       # dr..priya.sharma@hospital.com
    assert _backups(legacy) == before                                                    # refused before any backup
    r = _cli('set_user_role.py', '--user-id', '36', '--role', 'Administrator', '--authorized-by', 'x',
             db=legacy, stdin='YES\n')                                                    # not the username
    assert 'Cancelled; nothing changed' in r.stdout + r.stderr
    assert _q(legacy, 'SELECT role FROM users WHERE id=36')[0] == 'Patient'
    r = _cli('set_user_role.py', '--user-id', '36', '--role', 'Admin', '--authorized-by', 'QA grant',
             db=legacy, stdin='rohit_k\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'Role changed: id=36' in r.stdout and 'Patient -> Administrator' in r.stdout
    assert _q(legacy, 'SELECT role FROM users WHERE id=36')[0] == 'Administrator'        # canonical spelling stored
    assert _q(legacy, 'SELECT COUNT(*) FROM patients WHERE user_id=36')[0] == 1           # profile kept


def test_granted_admin_logs_in_and_revoked_admin_is_signed_out(legacy, mailbox):
    client = app_module.app.test_client()
    assert _cli('set_user_role.py', '--user-id', '36', '--role', 'Administrator', '--authorized-by', 'g',
                '--yes', db=legacy).returncode == 0
    full_login(client, mailbox, 'rohit_k', 'Administrator')
    assert client.get('/admin-dashboard').status_code == 200
    r = _cli('set_user_role.py', '--user-id', '36', '--role', 'Patient', '--authorized-by', 'r', '--yes', db=legacy)
    assert r.returncode == 0, r.stdout + r.stderr
    rv = client.get('/admin-dashboard')
    assert rv.status_code == 302 and '/login' in rv.headers['Location']
    assert send_otp(client, 'rohit_k', 'Administrator').status_code == 200 and len(mailbox.sent) == 1  # no new admin code


def test_last_usable_admin_cannot_be_removed(legacy):
    r = _cli('set_user_role.py', '--user-id', '1', '--role', 'Patient', '--authorized-by', 'x', '--yes', db=legacy)
    assert r.returncode != 0 and 'last administrator' in r.stdout + r.stderr
    assert _q(legacy, 'SELECT role FROM users WHERE id=1')[0] == 'Administrator'
    # an admin with an unusable address does not count as a replacement
    conn = sqlite3.connect(legacy)
    conn.execute("UPDATE users SET role='Administrator' WHERE id=4")       # dr..priya.sharma@hospital.com
    conn.commit()
    conn.close()
    r = _cli('set_user_role.py', '--user-id', '1', '--role', 'Patient', '--authorized-by', 'x', '--yes', db=legacy)
    assert r.returncode != 0 and 'last administrator' in r.stdout + r.stderr
    # once a usable admin exists, removal works and a patient profile is created for the former admin
    assert _cli('set_user_role.py', '--user-id', '36', '--role', 'Administrator', '--authorized-by', 'g',
                '--yes', db=legacy).returncode == 0
    r = _cli('set_user_role.py', '--user-id', '1', '--role', 'Patient', '--authorized-by', 'x', '--yes', db=legacy)
    assert r.returncode == 0 and 'patient profile created' in r.stdout
    assert _q(legacy, 'SELECT COUNT(*) FROM patients WHERE user_id=1')[0] == 1


def test_list_users_is_read_only(legacy):
    digest = _sha(legacy)
    r = _cli('list_users.py', '--role', 'Admin', db=legacy)
    assert r.returncode == 0 and ' admin ' in r.stdout and 'Administrators able to receive OTPs (whole database): 1' in r.stdout
    r = _cli('list_users.py', '--search', 'priya', db=legacy)
    assert 'INVALID' in r.stdout and 'dr.priya2' in r.stdout
    r = _cli('list_users.py', '--audit', '5', db=legacy)
    assert r.returncode == 0
    assert _sha(legacy) == digest


# ------------------------------------------------------------- Part 6: the guide's manual SQL
def _guide_sql_blocks():
    text = open(GUIDE, encoding='utf-8').read()
    return re.findall(r'^BEGIN IMMEDIATE;\n.*?^COMMIT;$', text, flags=re.S | re.M)


def test_guide_manual_sql_blocks_work_with_the_app(legacy, mailbox):
    blocks = _guide_sql_blocks()
    assert len(blocks) == 3, 'expected transfer, grant and revoke blocks in ADMIN_MANAGEMENT_GUIDE.txt'
    transfer, grant, revoke = (b.replace('NEW-EMAIL-HERE', NEW_ADDR).replace('<your name>', 'QA') for b in blocks)
    assert 'id = 1' in transfer and 'id = 36' in grant and 'id = 36' in revoke

    client_old = app_module.app.test_client()
    full_login(client_old, mailbox, 'admin', 'Administrator')               # session with the old address
    conn = sqlite3.connect(legacy, isolation_level=None)
    conn.executescript(transfer)
    assert client_old.get('/admin-dashboard').status_code == 302            # old admin session signed out
    client = app_module.app.test_client()
    full_login(client, mailbox, 'admin', 'Administrator')
    assert mailbox.sent[-1]['to'] == NEW_ADDR

    conn.executescript(grant)
    c2 = app_module.app.test_client()
    full_login(c2, mailbox, 'rohit_k', 'Administrator')
    assert c2.get('/admin-dashboard').status_code == 200
    conn.executescript(revoke)
    assert c2.get('/admin-dashboard').status_code == 302
    assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert conn.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 45
    assert conn.execute("SELECT COUNT(*) FROM auth_audit_log WHERE actor='manual-sql: QA'").fetchone()[0] == 3
    conn.close()


def test_guide_contains_no_real_email_addresses():
    text = open(GUIDE, encoding='utf-8').read()
    found = set(re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', text))
    assert not found, found    # only placeholders (<new e-mail>) and masked forms (n***@y***.com)
