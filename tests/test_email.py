"""utils.email_sender tests - smtplib is MOCKED; no real SMTP connection is made."""
import smtplib
import ssl

import pytest

from utils import email_sender
from utils.auth_utils import is_placeholder_email, mask_email, validate_email


class FakeSMTP:
    instances = []
    fail_with = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.timeout, self.context = host, port, timeout, context
        self.calls = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append('quit')

    def ehlo(self):
        self.calls.append('ehlo')

    def starttls(self, context=None):
        self.calls.append(('starttls', context))

    def login(self, user, password):
        self.calls.append(('login', user, password))
        if FakeSMTP.fail_with:
            raise FakeSMTP.fail_with

    def sendmail(self, sender, to, msg):
        self.calls.append(('sendmail', sender, to))
        return {}


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.fail_with = None
    monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
    monkeypatch.setattr(smtplib, 'SMTP_SSL', FakeSMTP)
    monkeypatch.setenv('SENDER_EMAIL', 'mailer@medicore-qa.dev')
    monkeypatch.setenv('SENDER_PASSWORD', 'abcd efgh ijkl mnop')
    for var in ('SMTP_HOST', 'SMTP_SERVER', 'SMTP_PORT', 'SMTP_SECURITY'):
        monkeypatch.delenv(var, raising=False)
    return FakeSMTP


def test_starttls_with_verified_context_and_app_password_spaces_removed(fake_smtp):
    result = email_sender.send_email('user@medicore-qa.dev', 'Subj', 'Body')
    assert result['success'] is True
    smtp = fake_smtp.instances[0]
    assert (smtp.host, smtp.port) == ('smtp.gmail.com', 587)
    tls = [c for c in smtp.calls if isinstance(c, tuple) and c[0] == 'starttls'][0]
    assert isinstance(tls[1], ssl.SSLContext) and tls[1].verify_mode == ssl.CERT_REQUIRED
    assert tls[1].check_hostname is True
    login = [c for c in smtp.calls if isinstance(c, tuple) and c[0] == 'login'][0]
    assert login[2] == 'abcdefghijklmnop'
    assert 'quit' in smtp.calls


def test_ssl_port_465(fake_smtp, monkeypatch):
    monkeypatch.setenv('SMTP_PORT', '465')
    assert email_sender.send_email('user@medicore-qa.dev', 'S', 'B')['success']
    smtp = fake_smtp.instances[0]
    assert smtp.port == 465 and isinstance(smtp.context, ssl.SSLContext)
    assert not any(isinstance(c, tuple) and c[0] == 'starttls' for c in smtp.calls)


def test_config_read_at_call_time(fake_smtp, monkeypatch):
    monkeypatch.setenv('SMTP_HOST', 'smtp.office365.com')
    email_sender.send_email('user@medicore-qa.dev', 'S', 'B')
    assert fake_smtp.instances[0].host == 'smtp.office365.com'


def test_missing_credentials(fake_smtp, monkeypatch, capsys):
    monkeypatch.delenv('SENDER_PASSWORD')
    result = email_sender.send_email('user@medicore-qa.dev', 'S', 'B')
    assert result == {'success': False, 'message': 'Email service is not configured',
                      'error_type': 'ConfigurationError'}
    assert not fake_smtp.instances
    assert '[EMAIL ERROR]' in capsys.readouterr().out


def test_invalid_recipient_never_contacts_server(fake_smtp):
    result = email_sender.send_email('dr..rajesh.kumar@hospital.com', 'S', 'B')
    assert result['success'] is False and result['error_type'] == 'InvalidRecipient'
    assert not fake_smtp.instances


def test_auth_failure_logged_without_secrets(fake_smtp, capsys, caplog):
    fake_smtp.fail_with = smtplib.SMTPAuthenticationError(
        535, b'5.7.8 Username and Password not accepted for mailer@medicore-qa.dev abcdefghijklmnop')
    result = email_sender.send_email('victim.user@medicore-qa.dev', 'S', 'B')
    assert result['success'] is False and result['error_type'] == 'SMTPAuthenticationError'
    logged = capsys.readouterr().out + caplog.text
    assert '[EMAIL ERROR] SMTPAuthenticationError' in logged
    assert 'abcdefghijklmnop' not in logged and 'abcd efgh' not in logged
    assert 'mailer@medicore-qa.dev' not in logged
    assert 'victim.user@medicore-qa.dev' not in logged
    assert 'App Password' in logged  # actionable hint


@pytest.mark.parametrize('exc', [TimeoutError('timed out'), ConnectionRefusedError(111, 'refused'),
                                 smtplib.SMTPServerDisconnected('bye')])
def test_network_failures_handled(fake_smtp, exc):
    fake_smtp.fail_with = exc
    result = email_sender.send_email('user@medicore-qa.dev', 'S', 'B')
    assert result['success'] is False and result['error_type'] == type(exc).__name__


def test_config_check_detects_problems(monkeypatch):
    monkeypatch.setenv('SENDER_EMAIL', 'not-an-email')
    monkeypatch.setenv('SENDER_PASSWORD', 'short')
    monkeypatch.delenv('SMTP_HOST', raising=False)
    problems = email_sender.check_email_configuration()
    assert any('SENDER_EMAIL' in p for p in problems)
    assert any('App Password' in p for p in problems)


def test_notification_to_placeholder_skipped(fake_smtp):
    r = email_sender.send_notification_email({'requires_email': True, 'email_to': 'patient@hospital.com',
                                              'email_subject': 's', 'email_body': 'b'})
    assert r['success'] is False and not fake_smtp.instances


# ---------------------------------------------------------------- validation helpers
@pytest.mark.parametrize('email', ['dr..rajesh.kumar@hospital.com', '.a@b.com', 'a.@b.com', 'a@b', 'a@@b.com',
                                   'a b@c.com', 'a@-b.com', 'a@b.c', '', None, 'a@b..com', 'x' * 65 + '@b.com'])
def test_invalid_emails(email):
    assert validate_email(email)[0] is False


@pytest.mark.parametrize('email', ['rajesh.kumar@gmail.com', 'a+tag@sub.domain.co.in', "o'brien@x.org",
                                   ' Spaces.Trimmed@Example.ORG '])
def test_valid_emails(email):
    ok, norm = validate_email(email)
    assert ok and norm == norm.strip()


def test_placeholder_detection():
    assert is_placeholder_email('dr.x@hospital.com')
    assert is_placeholder_email('a@medicore.example')
    assert not is_placeholder_email('client@gmail.com')


def test_mask_email():
    assert mask_email('john.doe@gmail.com') == 'j***@g***.com'
    assert 'john' not in mask_email('john.doe@gmail.com')
