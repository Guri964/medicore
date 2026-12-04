"""
SMTP e-mail delivery for MediCore.

Configuration is read from the environment at call time (not import time),
so values loaded from .env are always picked up:

    SENDER_EMAIL      account used to log in to SMTP and the From address
    SENDER_PASSWORD   SMTP password (for Gmail: a 16-character App Password)
    SENDER_NAME       display name (default "MediCore AI")
    SMTP_HOST         default smtp.gmail.com   (SMTP_SERVER also accepted)
    SMTP_PORT         default 587
    SMTP_SECURITY     "starttls" (default for 587) or "ssl" (default for 465)
    SMTP_TIMEOUT      seconds, default 15

Credentials, OTP values and full recipient addresses are never logged.
"""
import logging
import os
import smtplib
import socket
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from utils.auth_utils import is_deliverable_email, mask_email, validate_email

logger = logging.getLogger('medicore.email')

# Kept for backwards compatibility with any code importing these names.
SMTP_SERVER = 'smtp.gmail.com'
SMTP_PORT = 587


def get_smtp_config():
    host = (os.getenv('SMTP_HOST') or os.getenv('SMTP_SERVER') or 'smtp.gmail.com').strip()
    try:
        port = int(os.getenv('SMTP_PORT', '587'))
    except ValueError:
        port = 587
    security = (os.getenv('SMTP_SECURITY') or ('ssl' if port == 465 else 'starttls')).strip().lower()
    try:
        timeout = float(os.getenv('SMTP_TIMEOUT', '15'))
    except ValueError:
        timeout = 15.0
    sender = (os.getenv('SENDER_EMAIL') or '').strip()
    password = os.getenv('SENDER_PASSWORD') or ''
    if 'gmail' in host.lower() or 'googlemail' in host.lower():
        # Google shows App Passwords as "abcd efgh ijkl mnop"; the spaces are
        # not part of the password. App Passwords never contain spaces.
        password = password.replace(' ', '').strip()
    else:
        password = password.strip()
    return {
        'host': host,
        'port': port,
        'security': security,
        'timeout': timeout,
        'sender': sender,
        'password': password,
        'sender_name': (os.getenv('SENDER_NAME') or 'MediCore AI').strip(),
    }


def check_email_configuration():
    """Return a list of human-readable configuration problems (no secrets)."""
    cfg = get_smtp_config()
    problems = []
    if not cfg['sender']:
        problems.append('SENDER_EMAIL is not set')
    elif not validate_email(cfg['sender'])[0]:
        problems.append('SENDER_EMAIL is not a valid e-mail address')
    if not cfg['password']:
        problems.append('SENDER_PASSWORD is not set')
    elif 'gmail' in cfg['host'].lower() and len(cfg['password']) != 16:
        problems.append('SENDER_PASSWORD does not look like a 16-character Gmail App Password')
    if cfg['security'] not in ('starttls', 'ssl'):
        problems.append("SMTP_SECURITY must be 'starttls' or 'ssl'")
    return problems


def _sanitize(text, cfg, extra=()):
    """Remove credentials and addresses from exception text before logging."""
    text = str(text)
    for secret in (cfg.get('password'), os.getenv('SENDER_PASSWORD')):
        if secret:
            text = text.replace(secret, '***')
    for addr in (cfg.get('sender'), *extra):
        if addr:
            text = text.replace(addr, mask_email(addr))
    return text[:300]


_ERROR_HINTS = {
    'SMTPAuthenticationError': 'SMTP login rejected - check SENDER_EMAIL / SENDER_PASSWORD '
                               '(Gmail requires 2-Step Verification and an App Password)',
    'SMTPRecipientsRefused': 'recipient address refused by the server',
    'SMTPSenderRefused': 'sender address refused by the server',
    'SMTPConnectError': 'could not connect to SMTP server',
    'SMTPServerDisconnected': 'SMTP server closed the connection',
    'SMTPNotSupportedError': 'server does not support the requested feature (check SMTP_SECURITY)',
    'SSLError': 'TLS negotiation failed (check SMTP_PORT / SMTP_SECURITY)',
    'SSLCertVerificationError': 'TLS certificate verification failed',
    'timeout': 'connection timed out',
    'TimeoutError': 'connection timed out',
    'ConnectionRefusedError': 'connection refused (check SMTP_HOST / SMTP_PORT / firewall)',
    'gaierror': 'SMTP host name could not be resolved',
}


def send_email(to_email, subject, body, html_body=None):
    """
    Send an e-mail. Returns ``{'success': bool, 'message': str, 'error_type': str|None}``.
    ``message`` is generic and safe to show to end users.
    """
    cfg = get_smtp_config()
    if not cfg['sender'] or not cfg['password']:
        logger.error('[EMAIL ERROR] ConfigurationError: SENDER_EMAIL or SENDER_PASSWORD not set')
        print('[EMAIL ERROR] ConfigurationError: SENDER_EMAIL or SENDER_PASSWORD not set')
        return {'success': False, 'message': 'Email service is not configured',
                'error_type': 'ConfigurationError'}

    ok, normalized = validate_email(to_email)
    if not ok:
        logger.error('[EMAIL ERROR] InvalidRecipient: %s (%s)', mask_email(to_email), normalized)
        print(f'[EMAIL ERROR] InvalidRecipient: {mask_email(to_email)} ({normalized})')
        return {'success': False, 'message': 'Invalid recipient email address',
                'error_type': 'InvalidRecipient'}
    to_email = normalized

    msg = MIMEMultipart('alternative')
    msg['From'] = formataddr((cfg['sender_name'], cfg['sender']))
    msg['Reply-To'] = cfg['sender']
    msg['To'] = to_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain', 'utf-8'))
    if html_body:
        msg.attach(MIMEText(html_body, 'html', 'utf-8'))

    context = ssl.create_default_context()  # verifies the server certificate
    try:
        if cfg['security'] == 'ssl':
            server = smtplib.SMTP_SSL(cfg['host'], cfg['port'], timeout=cfg['timeout'], context=context)
        else:
            server = smtplib.SMTP(cfg['host'], cfg['port'], timeout=cfg['timeout'])
        with server:
            server.ehlo()
            if cfg['security'] != 'ssl':
                server.starttls(context=context)
                server.ehlo()
            server.login(cfg['sender'], cfg['password'])
            refused = server.sendmail(cfg['sender'], [to_email], msg.as_string())
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)

        logger.info('[EMAIL SENT] to=%s subject=%r', mask_email(to_email), subject)
        return {'success': True, 'message': 'Email sent successfully', 'error_type': None}

    except (smtplib.SMTPException, ssl.SSLError, socket.gaierror, socket.timeout, OSError) as e:
        name = type(e).__name__
        hint = _ERROR_HINTS.get(name, 'delivery failed')
        detail = _sanitize(e, cfg, extra=(to_email,))
        logger.error('[EMAIL ERROR] %s: %s | to=%s | host=%s:%s | %s',
                     name, detail, mask_email(to_email), cfg['host'], cfg['port'], hint)
        print(f'[EMAIL ERROR] {name}: {detail} ({hint})')
        return {'success': False, 'message': 'Email delivery failed', 'error_type': name}
    except Exception as e:  # unexpected - still never leak secrets
        name = type(e).__name__
        detail = _sanitize(e, cfg, extra=(to_email,))
        logger.exception('[EMAIL ERROR] Unexpected %s: %s', name, detail)
        print(f'[EMAIL ERROR] {name}: {detail}')
        return {'success': False, 'message': 'Email delivery failed', 'error_type': name}


def send_notification_email(email_data):
    if not email_data.get('requires_email', False):
        return {'success': True, 'message': 'No email required'}

    recipient = (email_data.get('email_to') or '').strip()
    if not recipient:
        logger.error('[EMAIL ERROR] No recipient address provided. Skipping send.')
        return {'success': False, 'message': 'No recipient email address'}
    if not is_deliverable_email(recipient):
        # Malformed or placeholder address (e.g. the 'patient@hospital.com'
        # fallback) - never deliver to an unverified third-party domain.
        logger.warning('[EMAIL] Skipping notification to undeliverable/placeholder address %s',
                       mask_email(recipient))
        return {'success': False, 'message': 'Recipient email address is not deliverable'}

    return send_email(
        recipient,
        email_data.get('email_subject', 'Hospital Notification'),
        email_data.get('email_body', 'Notification from MediCore AI'),
        email_data.get('email_html_body')
    )
