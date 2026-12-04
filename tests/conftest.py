"""
Test fixtures.

* Every test runs against its own temporary SQLite database - the real
  database/hospital.db is never touched.
* E-mail delivery is MOCKED (no network, no real mailbox). Tests that
  exercise utils.email_sender.send_email mock smtplib instead.
"""
import os
import re
import sys
import tempfile

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

# Must be set BEFORE importing the app so import-time bootstrap uses a temp DB.
_BOOT_DIR = tempfile.mkdtemp(prefix='medicore-test-boot-')
os.environ['MEDICORE_DB_PATH'] = os.path.join(_BOOT_DIR, 'boot.db')
os.environ['FLASK_SECRET_KEY'] = 'test-only-secret-key-not-for-production'
os.environ.pop('GROQ_API_KEY', None)
os.environ['SENDER_EMAIL'] = 'mailer@medicore-qa.dev'
os.environ['SENDER_PASSWORD'] = 'abcdabcdabcdabcd'

from werkzeug.security import generate_password_hash  # noqa: E402

from database import db_setup  # noqa: E402

# Fast deterministic hash for seeded demo accounts in tests (real seeding uses scrypt).
_FAST_SEED_HASH = generate_password_hash('seed-demo', method='pbkdf2:sha256:1000')
db_setup._seed_password_hash = lambda: _FAST_SEED_HASH

import app as app_module  # noqa: E402

from qa_accounts import FAST_TEST_HASH, QA_ACCOUNTS, QA_DOMAIN, TEST_PASSWORD, add_user  # noqa: E402,F401


def _prepare_db(path, seed):
    db_setup.DB_PATH = path
    db_setup.initialize_database()
    if seed:
        db_setup.seed_sample_data()
    conn = db_setup.get_db_connection()
    ids = {}
    for username, role, email, name in QA_ACCOUNTS:
        ids[username] = add_user(conn, username, role, email, name)
    conn.commit()
    conn.close()
    return ids


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Fresh isolated DB with only the QA accounts."""
    path = str(tmp_path / 'test.db')
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    monkeypatch.setattr(db_setup, 'BACKUP_DIR', str(tmp_path / 'backups'))
    ids = _prepare_db(path, seed=False)
    return {'path': path, 'ids': ids}


@pytest.fixture
def seeded_db(tmp_path, monkeypatch):
    """Fresh isolated DB with demo seed data + QA accounts (for module tests)."""
    path = str(tmp_path / 'seeded.db')
    monkeypatch.setattr(db_setup, 'DB_PATH', path)
    monkeypatch.setattr(db_setup, 'BACKUP_DIR', str(tmp_path / 'backups'))
    ids = _prepare_db(path, seed=True)
    return {'path': path, 'ids': ids}


class MockMailbox:
    """Records messages instead of sending them. MOCKED delivery only."""

    def __init__(self):
        self.sent = []
        self.fail = False

    def __call__(self, to_email, subject, body, html_body=None):
        if self.fail:
            return {'success': False, 'message': 'Email delivery failed', 'error_type': 'SMTPAuthenticationError'}
        self.sent.append({'to': to_email, 'subject': subject, 'body': body})
        return {'success': True, 'message': 'Email sent successfully', 'error_type': None}

    def last_otp(self):
        assert self.sent, 'no e-mail was sent'
        match = re.search(r'\b(\d{6})\b', self.sent[-1]['body'])
        assert match, 'no OTP found in e-mail body'
        return match.group(1)


@pytest.fixture
def mailbox(monkeypatch):
    box = MockMailbox()
    monkeypatch.setattr(app_module, 'send_email', box)
    monkeypatch.setattr(app_module, 'send_notification_email', lambda data: {'success': True})
    return box


@pytest.fixture(autouse=True)
def _reset_limits(monkeypatch):
    app_module.AUTH_LIMITER.reset()
    for var in ('OTP_RESEND_COOLDOWN_SECONDS', 'OTP_MAX_SENDS_PER_HOUR', 'AUTH_IP_SEND_LIMIT',
                'AUTH_IP_VERIFY_LIMIT', 'AUTH_ID_VERIFY_LIMIT', 'OTP_MAX_VERIFY_ATTEMPTS',
                'BLOCK_PLACEHOLDER_EMAILS', 'PLACEHOLDER_EMAIL_DOMAINS', 'OTP_EXPIRY_MINUTES'):
        monkeypatch.delenv(var, raising=False)
    yield
    app_module.AUTH_LIMITER.reset()


@pytest.fixture
def client(db):
    app_module.app.config['TESTING'] = True
    return app_module.app.test_client()


@pytest.fixture
def seeded_client(seeded_db):
    app_module.app.config['TESTING'] = True
    return app_module.app.test_client()


def send_otp(client, username, role):
    return client.post('/api/auth/send-otp', json={'username': username, 'role': role})


def login(client, username, role, otp):
    return client.post('/login', json={'username': username, 'role': role, 'otp': otp})


def full_login(client, mailbox, username, role):
    rv = send_otp(client, username, role)
    assert rv.status_code == 200, rv.get_json()
    otp = mailbox.last_otp()
    rv = login(client, username, role, otp)
    assert rv.status_code == 200, rv.get_json()
    app_module.AUTH_LIMITER.reset()
    return rv
