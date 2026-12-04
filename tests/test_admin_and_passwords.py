"""Admin e-mail management, administrator transfer and password security tests."""
import os
import sqlite3
import subprocess
import sys

import pytest

import app as app_module
from conftest import PROJECT_ROOT, TEST_PASSWORD, full_login, send_otp
from utils.auth_utils import hash_password, is_password_hashed, verify_password

SCRIPTS = os.path.join(PROJECT_ROOT, 'scripts')


def _row(path, sql, args=()):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, args).fetchone()
    finally:
        conn.close()


def _run_script(name, *args, db=None, env_extra=None, stdin=''):
    env = dict(os.environ)
    env.pop('MEDICORE_DB_PATH', None)
    env.update(env_extra or {})
    cmd = [sys.executable, os.path.join(SCRIPTS, name)] + (['--db', db] if db else []) + list(args)
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, env=env, cwd='/', timeout=120)


# ---------------------------------------------------------------- admin e-mail correction API
def test_admin_lists_and_fixes_doctor_email(client, mailbox, db):
    full_login(client, mailbox, 'qa_admin', 'Administrator')
    issues = client.get('/api/admin/email-issues').get_json()
    assert {i['username'] for i in issues} >= {'qa_baddoc', 'qa_placeholder'}
    uid = db['ids']['qa_baddoc']
    rv = client.post(f'/api/admin/users/{uid}/email', json={'email': 'bad.doctor.fixed@medicore-qa.dev'})
    assert rv.status_code == 200, rv.get_json()
    user = _row(db['path'], 'SELECT id, email, role FROM users WHERE id = ?', (uid,))
    doc = _row(db['path'], 'SELECT email FROM doctors WHERE user_id = ?', (uid,))
    assert user['id'] == uid and user['role'] == 'Doctor'
    assert user['email'] == doc['email'] == 'bad.doctor.fixed@medicore-qa.dev'
    audit = _row(db['path'], "SELECT * FROM auth_audit_log WHERE event='email_changed' AND target_user_id=?", (uid,))
    assert audit and 'bad.doctor.fixed' not in audit['details']   # masked
    # the doctor can now log in
    other = app_module.app.test_client()
    app_module.AUTH_LIMITER.reset()
    full_login(other, mailbox, 'qa_baddoc', 'Doctor')
    assert mailbox.sent[-1]['to'] == 'bad.doctor.fixed@medicore-qa.dev'


@pytest.mark.parametrize('email,fragment', [
    ('dr..x@medicore-qa.dev', 'Invalid email'),
    ('someone@hospital.com', 'Placeholder'),
    ('qa.patient@medicore-qa.dev', 'already uses'),   # duplicate-account conflict
    ('', 'required'),
])
def test_admin_email_update_validation(client, mailbox, db, email, fragment):
    full_login(client, mailbox, 'qa_admin', 'Administrator')
    rv = client.post(f'/api/admin/users/{db["ids"]["qa_baddoc"]}/email', json={'email': email})
    assert rv.status_code == 400 and fragment.lower() in rv.get_json()['message'].lower()


def test_admin_api_cannot_change_admin_email(client, mailbox, db):
    full_login(client, mailbox, 'qa_admin', 'Administrator')
    rv = client.post(f'/api/admin/users/{db["ids"]["qa_admin"]}/email', json={'email': 'new.admin@medicore-qa.dev'})
    assert rv.status_code == 400 and 'transfer' in rv.get_json()['message']


def test_non_admin_cannot_update_emails(client, mailbox, db):
    full_login(client, mailbox, 'QA_Doctor', 'Doctor')
    rv = client.post(f'/api/admin/users/{db["ids"]["qa_baddoc"]}/email', json={'email': 'x@medicore-qa.dev'})
    assert rv.status_code == 403


def test_email_change_revokes_target_sessions(client, mailbox, db):
    doctor = app_module.app.test_client()
    full_login(doctor, mailbox, 'QA_Doctor', 'Doctor')
    assert doctor.get('/doctor-dashboard').status_code == 200
    full_login(client, mailbox, 'qa_admin', 'Administrator')
    rv = client.post(f'/api/admin/users/{db["ids"]["QA_Doctor"]}/email', json={'email': 'qa.doctor2@medicore-qa.dev'})
    assert rv.status_code == 200
    assert doctor.get('/doctor-dashboard').status_code == 302   # signed out


# ---------------------------------------------------------------- administrator transfer
def _transfer_module():
    sys.path.insert(0, SCRIPTS)
    import transfer_admin_email
    return transfer_admin_email


def test_admin_transfer_functions(client, mailbox, db):
    t = _transfer_module()
    conn = sqlite3.connect(db['path'])
    conn.row_factory = sqlite3.Row
    admin_id = db['ids']['qa_admin']
    with pytest.raises(SystemExit):
        t.load_admin(conn, db['ids']['qa_patient'])            # not an admin
    for bad in ('dr..x@client.in', 'x@hospital.com', 'qa.lab@medicore-qa.dev', 'qa.admin@medicore-qa.dev'):
        with pytest.raises(SystemExit):
            t.precheck_email(conn, admin_id, bad)              # invalid / placeholder / duplicate / same
    new = t.precheck_email(conn, admin_id, '  Client.Owner@Client-Hospital.IN ')
    assert new == 'Client.Owner@client-hospital.in'

    # verification code is sent to the NEW address (mocked) and must match
    sent = []
    code, sent_at = t.send_verification_code(new, send=lambda to, s, b: sent.append((to, b)) or {'success': True})
    assert sent[0][0] == new and code in sent[0][1]
    assert t.code_matches(code, code, sent_at) and not t.code_matches(code, '000000' if code != '000000' else '1', sent_at)
    assert not t.code_matches(code, code, sent_at, now=sent_at + 601)    # expired

    # an admin session and an outstanding OTP exist before the transfer
    full_login(client, mailbox, 'qa_admin', 'Administrator')
    send_otp(app_module.app.test_client(), 'qa_admin', 'Administrator')
    before = _row(db['path'], 'SELECT session_version FROM users WHERE id = ?', (admin_id,))[0]

    result = t.perform_transfer(conn, admin_id, new, 'QA test authorization')
    conn.close()
    assert result['user_id'] == admin_id and result['otps_invalidated'] >= 1
    row = _row(db['path'], 'SELECT id, username, role, email, session_version FROM users WHERE id = ?', (admin_id,))
    assert (row['id'], row['username'], row['role'], row['email']) == (admin_id, 'qa_admin', 'Administrator', new)
    assert row['session_version'] == before + 1
    assert _row(db['path'], 'SELECT COUNT(*) FROM user_otps WHERE user_id=? AND used=0', (admin_id,))[0] == 0
    audit = _row(db['path'], "SELECT actor FROM auth_audit_log WHERE event='email_changed' AND target_user_id=?", (admin_id,))
    assert 'QA test authorization' in audit['actor']

    assert client.get('/admin-dashboard').status_code == 302      # old session revoked
    app_module.AUTH_LIMITER.reset()
    full_login(client, mailbox, 'qa_admin', 'Administrator')      # admin retains access
    assert mailbox.sent[-1]['to'] == new


def test_admin_transfer_cli_end_to_end(db):
    """Runs the real script in a subprocess against the temp DB (verification skipped: no SMTP in tests)."""
    r = _run_script('transfer_admin_email.py', '--user-id', str(db['ids']['qa_admin']),
                    '--authorized-by', 'QA CLI test', '--email-env', 'NEW_ADMIN_EMAIL',
                    '--skip-verification', '--yes', db=db['path'],
                    env_extra={'NEW_ADMIN_EMAIL': 'cli.client@client-hospital.in'})
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'Transfer complete' in r.stdout and 'user id preserved' in r.stdout
    assert _row(db['path'], 'SELECT email FROM users WHERE id=?', (db['ids']['qa_admin'],))[0] == 'cli.client@client-hospital.in'
    backups = os.listdir(os.path.join(os.path.dirname(db['path']), 'backups'))
    assert any('pre-admin-email-transfer' in b for b in backups)


def test_admin_transfer_cli_refuses_non_admin_and_mismatch(db):
    r = _run_script('transfer_admin_email.py', '--user-id', str(db['ids']['qa_patient']),
                    '--authorized-by', 'x', '--skip-verification', '--yes', db=db['path'])
    assert r.returncode != 0 and 'not an Administrator' in (r.stdout + r.stderr)
    r = _run_script('transfer_admin_email.py', '--user-id', str(db['ids']['qa_admin']), '--authorized-by', 'x',
                    '--skip-verification', '--yes', db=db['path'], stdin='a@client.in\nb@client.in\n')
    assert r.returncode != 0 and 'do not match' in (r.stdout + r.stderr)
    assert _row(db['path'], 'SELECT email FROM users WHERE id=?', (db['ids']['qa_admin'],))[0] == 'qa.admin@medicore-qa.dev'


# ---------------------------------------------------------------- passwords
def test_hash_and_verify_helpers():
    h = hash_password('S3cret!!')
    assert is_password_hashed(h) and 'S3cret' not in h
    assert verify_password(h, 'S3cret!!') == (True, False)
    assert verify_password(h, 'wrong') == (False, False)
    assert verify_password('legacy-plain', 'legacy-plain') == (True, True)   # legacy -> needs rehash
    assert verify_password('legacy-plain', 'nope') == (False, False)
    assert verify_password('', '') == (False, False)


def test_signup_stores_hashed_password_and_normalises(client, mailbox, db):
    rv = client.post('/signup', json={'role': 'Patient', 'username': '  new_patient  ', 'password': 'Passw0rd',
                                      'email': 'new.patient@medicore-qa.dev', 'full_name': 'New P', 'contact': '1'})
    assert rv.status_code == 200, rv.get_json()
    user = _row(db['path'], "SELECT * FROM users WHERE username = 'new_patient'")
    assert user['role'] == 'Patient' and is_password_hashed(user['password'])
    assert verify_password(user['password'], 'Passw0rd')[0]
    assert _row(db['path'], 'SELECT COUNT(*) FROM patients WHERE user_id=?', (user['id'],))[0] == 1
    full_login(client, mailbox, 'NEW_PATIENT', 'Patient')


def test_signup_rejects_doctor_role_ci_duplicates_and_bad_input(client, db):
    base = {'role': 'Patient', 'password': 'Passw0rd', 'email': 'z@medicore-qa.dev', 'full_name': 'Z', 'contact': '1'}
    rv = client.post('/signup', json={**base, 'role': 'Doctor', 'username': 'doctor_self'})
    assert rv.status_code == 403 and 'administrator' in rv.get_json()['message']
    assert _row(db['path'], "SELECT COUNT(*) FROM users WHERE username='doctor_self'")[0] == 0
    assert client.post('/signup', json={**base, 'username': 'QA_PATIENT'}).status_code == 400   # CI duplicate
    assert client.post('/signup', json={**base, 'username': 'okname', 'email': 'dr..x@y.com'}).status_code == 400
    assert client.post('/signup', json={**base, 'username': 'okname', 'email': 'x@hospital.com'}).status_code == 400
    assert client.post('/signup', json={**base, 'username': 'okname', 'password': '123'}).status_code == 400
    assert client.post('/signup', json={**base, 'username': 'bad name!'}).status_code == 400


def test_admin_created_doctor_and_lab_hashed(client, mailbox, db):
    full_login(client, mailbox, 'qa_admin', 'Administrator')
    rv = client.post('/api/admin/create-doctor', json={
        'username': 'dr.new', 'password': 'DocPass1', 'email': 'dr.new@medicore-qa.dev', 'full_name': 'Dr. New',
        'department': 'Neurology', 'license_number': 'L-1', 'specialization': 'Neuro'})
    assert rv.status_code == 200, rv.get_json()
    rv = client.post('/api/admin/create-lab', json={
        'username': 'lab.new', 'password': 'LabPass1', 'email': 'lab.new@medicore-qa.dev', 'full_name': 'Lab New'})
    assert rv.status_code == 200, rv.get_json()
    for u in ('dr.new', 'lab.new'):
        assert is_password_hashed(_row(db['path'], 'SELECT password FROM users WHERE username=?', (u,))[0])
    dup = client.post('/api/admin/create-lab', json={
        'username': 'LAB.NEW', 'password': 'LabPass1', 'email': 'lab.other@medicore-qa.dev', 'full_name': 'Lab'})
    assert dup.status_code == 400
    bad = client.post('/api/admin/create-doctor', json={
        'username': 'dr.bad', 'password': 'DocPass1', 'email': 'dr..bad@hospital.com', 'full_name': 'Dr. Bad',
        'department': 'Neurology'})
    assert bad.status_code == 400


def test_test_accounts_password_verifies(db):
    stored = _row(db['path'], "SELECT password FROM users WHERE username='qa_admin'")[0]
    assert verify_password(stored, TEST_PASSWORD)[0]
