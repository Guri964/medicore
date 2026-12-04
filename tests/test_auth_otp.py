"""OTP authentication flow tests (e-mail delivery is MOCKED)."""
import sqlite3

import pytest

import app as app_module
import otp_service
from conftest import full_login, login, send_otp


# ---------------------------------------------------------------- route basics
def test_send_otp_route_get_is_405_post_is_not_404(client, mailbox):
    assert client.get('/api/auth/send-otp').status_code == 405
    rv = send_otp(client, 'qa_admin', 'Administrator')
    assert rv.status_code == 200 and rv.get_json()['success'] is True


# ---------------------------------------------------------------- per-role login
@pytest.mark.parametrize('username,role,dashboard', [
    ('qa_patient', 'Patient', '/dashboard'),
    ('QA_Doctor', 'Doctor', '/doctor-dashboard'),
    ('qa_admin', 'Administrator', '/admin-dashboard'),
    ('qa_lab', 'Lab', '/lab-dashboard'),
])
def test_login_each_role(client, mailbox, username, role, dashboard):
    rv = full_login(client, mailbox, username, role)
    assert rv.get_json()['redirect'] == dashboard
    with client.session_transaction() as s:
        assert s['role'] == role and s['user'] == username
    assert client.get(dashboard).status_code == 200


# ---------------------------------------------------------------- normalisation
@pytest.mark.parametrize('typed', ['qa_doctor', 'QA_DOCTOR', 'Qa_DoCtOr', 'QA_Doctor'])
def test_username_case_insensitive(client, mailbox, typed):
    full_login(client, mailbox, typed, 'Doctor')
    with client.session_transaction() as s:
        assert s['user'] == 'QA_Doctor'  # canonical stored username


@pytest.mark.parametrize('typed', ['  qa_admin', 'qa_admin  ', '\tqa_admin \n', '  QA_ADMIN  '])
def test_username_whitespace_trimmed(client, mailbox, typed):
    full_login(client, mailbox, typed, 'Administrator')


@pytest.mark.parametrize('role', ['administrator', 'ADMINISTRATOR', 'Admin', 'admin', ' Administrator '])
def test_role_representation_normalised(client, mailbox, role):
    full_login(client, mailbox, 'qa_admin', role)
    with client.session_transaction() as s:
        assert s['role'] == 'Administrator'


@pytest.mark.parametrize('role', ['Superuser', 'root', '', None, 123, 'Doctor; DROP TABLE users'])
def test_invalid_role_rejected(client, mailbox, role):
    rv = send_otp(client, 'qa_admin', role)
    assert rv.status_code == 400
    assert not mailbox.sent


def test_missing_fields_and_non_json(client, mailbox):
    assert send_otp(client, '', 'Patient').status_code == 400
    assert send_otp(client, '   ', 'Patient').status_code == 400
    assert client.post('/api/auth/send-otp', data='username=x').status_code == 400
    assert client.post('/login', json={'username': 'qa_admin'}).status_code == 400


def test_case_insensitive_duplicates_are_never_guessed(client, mailbox, db):
    # Legacy data may contain users differing only by case (index absent on such DBs).
    conn = sqlite3.connect(db['path'])
    conn.execute('DROP INDEX idx_users_username_ci')
    conn.execute("INSERT INTO users (username, password, email, role, full_name) VALUES "
                 "('Twin', 'x', 'twin1@medicore-qa.dev', 'Patient', 'Twin 1'), "
                 "('TWIN', 'x', 'twin2@medicore-qa.dev', 'Patient', 'Twin 2')")
    conn.commit()
    conn.close()
    send_otp(client, 'twin', 'Patient')            # ambiguous -> nobody gets a code
    assert not mailbox.sent
    app_module.AUTH_LIMITER.reset()
    send_otp(client, 'TWIN', 'Patient')            # exact match -> that user only
    assert [m['to'] for m in mailbox.sent] == ['twin2@medicore-qa.dev']


# ---------------------------------------------------------------- role security / enumeration
def test_wrong_role_gets_generic_response_and_no_email(client, mailbox):
    ok = send_otp(client, 'qa_patient', 'Patient').get_json()
    app_module.AUTH_LIMITER.reset()
    mailbox.sent.clear()
    wrong = send_otp(client, 'qa_patient', 'Doctor')
    assert wrong.status_code == 200
    assert wrong.get_json() == ok          # indistinguishable
    assert not mailbox.sent


def test_nonexistent_user_indistinguishable(client, mailbox):
    real = send_otp(client, 'qa_lab', 'Lab')
    app_module.AUTH_LIMITER.reset()
    fake = send_otp(client, 'no_such_user', 'Lab')
    assert real.status_code == fake.status_code == 200
    assert real.get_json() == fake.get_json()
    assert len(mailbox.sent) == 1
    rv = login(client, 'no_such_user', 'Lab', '123456')
    assert rv.status_code == 401


def test_patient_otp_cannot_open_doctor_or_admin_session(client, mailbox):
    send_otp(client, 'qa_patient', 'Patient')
    otp = mailbox.last_otp()
    for role in ('Doctor', 'Administrator', 'Lab'):
        rv = login(client, 'qa_patient', role, otp)
        assert rv.status_code == 401
        assert rv.get_json()['message'] == app_module.GENERIC_LOGIN_FAILURE
    with client.session_transaction() as s:
        assert 'user' not in s
    assert login(client, 'qa_patient', 'Patient', otp).status_code == 200


def test_doctorm_stored_as_patient_cannot_login_as_doctor(client, mailbox):
    # Reported case: account stored as Patient is NOT auto-promoted.
    send_otp(client, 'doctorm', 'Doctor')
    assert not mailbox.sent
    full_login(client, mailbox, 'doctorm', 'Patient')
    assert client.get('/doctor-dashboard').status_code == 403


# ---------------------------------------------------------------- e-mail problems
def test_invalid_email_account_gets_no_otp(client, mailbox, db):
    rv = send_otp(client, 'qa_baddoc', 'Doctor')   # dr..bad.doctor@hospital.com
    assert rv.status_code == 200 and not mailbox.sent
    conn = sqlite3.connect(db['path'])
    assert conn.execute('SELECT COUNT(*) FROM user_otps WHERE user_id = ?', (db['ids']['qa_baddoc'],)).fetchone()[0] == 0


def test_placeholder_email_blocked_unless_configured(client, mailbox, monkeypatch):
    send_otp(client, 'qa_placeholder', 'Patient')
    assert not mailbox.sent
    monkeypatch.setenv('BLOCK_PLACEHOLDER_EMAILS', 'false')
    app_module.AUTH_LIMITER.reset()
    send_otp(client, 'qa_placeholder', 'Patient')
    assert len(mailbox.sent) == 1


def test_smtp_failure_reports_error_and_invalidates_otp(client, mailbox, db):
    mailbox.fail = True
    rv = send_otp(client, 'qa_admin', 'Administrator')
    body = rv.get_json()
    assert rv.status_code == 503 and body['success'] is False
    assert 'could not send' in body['message'].lower()
    conn = sqlite3.connect(db['path'])
    unused = conn.execute('SELECT COUNT(*) FROM user_otps WHERE user_id = ? AND used = 0',
                          (db['ids']['qa_admin'],)).fetchone()[0]
    assert unused == 0


# ---------------------------------------------------------------- OTP verification
def test_correct_and_incorrect_otp(client, mailbox):
    send_otp(client, 'qa_lab', 'Lab')
    otp = mailbox.last_otp()
    wrong = '000000' if otp != '000000' else '111111'
    rv = login(client, 'qa_lab', 'Lab', wrong)
    assert rv.status_code == 401
    assert login(client, 'qa_lab', 'Lab', otp).status_code == 200


@pytest.mark.parametrize('bad', ['12345', '1234567', 'abcdef', '12 456', ''])
def test_malformed_otp_rejected(client, mailbox, bad):
    send_otp(client, 'qa_lab', 'Lab')
    assert login(client, 'qa_lab', 'Lab', bad).status_code == 400


def test_expired_otp(client, mailbox, db):
    send_otp(client, 'qa_patient', 'Patient')
    otp = mailbox.last_otp()
    conn = sqlite3.connect(db['path'])
    conn.execute("UPDATE user_otps SET expires_at = '2000-01-01 00:00:00' WHERE user_id = ?",
                 (db['ids']['qa_patient'],))
    conn.commit()
    conn.close()
    rv = login(client, 'qa_patient', 'Patient', otp)
    assert rv.status_code == 401
    assert rv.get_json()['message'] == app_module.GENERIC_LOGIN_FAILURE


def test_reused_otp_rejected(client, mailbox):
    send_otp(client, 'qa_patient', 'Patient')
    otp = mailbox.last_otp()
    assert login(client, 'qa_patient', 'Patient', otp).status_code == 200
    client.get('/logout')
    assert login(client, 'qa_patient', 'Patient', otp).status_code == 401


def test_otp_stored_hashed_not_plaintext(client, mailbox, db):
    send_otp(client, 'qa_patient', 'Patient')
    otp = mailbox.last_otp()
    conn = sqlite3.connect(db['path'])
    stored = conn.execute('SELECT otp_hash FROM user_otps ORDER BY id DESC LIMIT 1').fetchone()[0]
    import hashlib
    assert otp not in stored and stored != hashlib.sha256(otp.encode()).hexdigest()


def test_otp_not_written_to_logs(client, mailbox, caplog, capsys):
    caplog.set_level('DEBUG')
    send_otp(client, 'qa_patient', 'Patient')
    otp = mailbox.last_otp()
    login(client, 'qa_patient', 'Patient', otp)
    out = capsys.readouterr()
    assert otp not in caplog.text and otp not in out.out and otp not in out.err


def test_expiry_timestamp_parsing_handles_legacy_formats():
    # Original code crashed (-> 'Internal error') when microseconds were 0.
    assert otp_service._parse_ts('2026-12-04 10:00:00').second == 0
    assert otp_service._parse_ts('2026-12-04 10:00:00.123456').microsecond == 123456
    assert otp_service._parse_ts('2026-12-04T10:00:00').hour == 10


# ---------------------------------------------------------------- resend
def test_resend_cooldown_and_old_code_invalidated(client, mailbox, monkeypatch):
    rv = send_otp(client, 'qa_admin', 'Administrator')
    assert rv.get_json()['resend_after'] == 60
    first = mailbox.last_otp()
    rv = send_otp(client, 'qa_admin', 'Administrator')      # immediate resend
    assert rv.status_code == 429 and int(rv.headers['Retry-After']) > 0
    assert len(mailbox.sent) == 1
    app_module.AUTH_LIMITER.reset()                         # simulate cooldown elapsed
    assert send_otp(client, 'qa_admin', 'Administrator').status_code == 200
    second = mailbox.last_otp()
    if first != second:
        assert login(client, 'qa_admin', 'Administrator', first).status_code == 401
    assert login(client, 'qa_admin', 'Administrator', second).status_code == 200


def test_cooldown_applies_to_nonexistent_accounts_too(client, mailbox):
    send_otp(client, 'ghost', 'Doctor')
    assert send_otp(client, 'ghost', 'Doctor').status_code == 429


# ---------------------------------------------------------------- rate limiting / brute force
def test_otp_invalidated_after_max_wrong_attempts(client, mailbox, monkeypatch):
    monkeypatch.setenv('OTP_MAX_VERIFY_ATTEMPTS', '3')
    send_otp(client, 'qa_admin', 'Administrator')
    otp = mailbox.last_otp()
    wrong = '000000' if otp != '000000' else '111111'
    for _ in range(3):
        assert login(client, 'qa_admin', 'Administrator', wrong).status_code == 401
    assert login(client, 'qa_admin', 'Administrator', otp).status_code == 401  # burned


def test_verify_rate_limit_per_identifier(client, mailbox, monkeypatch):
    monkeypatch.setenv('AUTH_ID_VERIFY_LIMIT', '4')
    monkeypatch.setenv('OTP_MAX_VERIFY_ATTEMPTS', '100')
    send_otp(client, 'qa_lab', 'Lab')
    codes = [rv.status_code for rv in (login(client, 'qa_lab', 'Lab', '999999') for _ in range(6))]
    assert codes[:4] == [401] * 4 and codes[4:] == [429, 429]


def test_send_rate_limit_per_ip(client, mailbox, monkeypatch):
    monkeypatch.setenv('AUTH_IP_SEND_LIMIT', '3')
    codes = [send_otp(client, f'user{i}', 'Patient').status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_hourly_send_cap_per_account(client, mailbox, monkeypatch):
    monkeypatch.setenv('OTP_MAX_SENDS_PER_HOUR', '2')
    monkeypatch.setenv('OTP_RESEND_COOLDOWN_SECONDS', '1')
    import time
    results = []
    for _ in range(3):
        results.append(send_otp(client, 'qa_patient', 'Patient').status_code)
        time.sleep(1.05)
    assert results == [200, 200, 429]
    # persistent DB backstop also blocks after the in-memory limiter is cleared (e.g. restart)
    app_module.AUTH_LIMITER.reset()
    assert send_otp(client, 'qa_patient', 'Patient').status_code == 429
    assert len(mailbox.sent) == 2


# ---------------------------------------------------------------- sessions / authorization
def test_unauthenticated_redirects(client):
    for path in ('/dashboard', '/doctor-dashboard', '/admin-dashboard', '/lab-dashboard', '/inventory'):
        rv = client.get(path)
        assert rv.status_code == 302 and '/login' in rv.headers['Location']


@pytest.mark.parametrize('username,role,forbidden', [
    ('qa_patient', 'Patient', ['/doctor-dashboard', '/admin-dashboard', '/lab-dashboard', '/inventory',
                               '/api/admin/email-issues', '/api/admin/leaves']),
    ('QA_Doctor', 'Doctor', ['/admin-dashboard', '/lab-dashboard', '/dashboard', '/api/admin/email-issues']),
    ('qa_lab', 'Lab', ['/admin-dashboard', '/doctor-dashboard', '/dashboard', '/inventory']),
])
def test_role_based_access_control(client, mailbox, username, role, forbidden):
    full_login(client, mailbox, username, role)
    for path in forbidden:
        assert client.get(path).status_code == 403, path


def test_patient_cannot_upload_lab_reports(client, mailbox):
    full_login(client, mailbox, 'qa_patient', 'Patient')
    rv = client.post('/api/diagnostics/upload', json={'test_id': 1, 'report_content': 'x'})
    assert rv.status_code == 403


def test_patient_cannot_read_other_patients_report(seeded_client, mailbox, seeded_db):
    conn = sqlite3.connect(seeded_db['path'])
    other = conn.execute('''SELECT t.id FROM lab_tests t JOIN patients p ON t.patient_id = p.id
                            WHERE p.user_id != ? LIMIT 1''', (seeded_db['ids']['qa_patient'],)).fetchone()[0]
    conn.close()
    full_login(seeded_client, mailbox, 'qa_patient', 'Patient')
    assert seeded_client.get(f'/api/diagnostics/report/{other}').status_code == 404


def test_session_fixation_prevented(client, mailbox):
    with client.session_transaction() as s:
        s['attacker_marker'] = 'x'
    full_login(client, mailbox, 'qa_patient', 'Patient')
    with client.session_transaction() as s:
        assert 'attacker_marker' not in s


def test_session_revoked_when_role_changes(client, mailbox, db):
    full_login(client, mailbox, 'QA_Doctor', 'Doctor')
    assert client.get('/doctor-dashboard').status_code == 200
    conn = sqlite3.connect(db['path'])
    conn.execute("UPDATE users SET role = 'Patient' WHERE id = ?", (db['ids']['QA_Doctor'],))
    conn.commit()
    conn.close()
    rv = client.get('/doctor-dashboard')
    assert rv.status_code == 302
