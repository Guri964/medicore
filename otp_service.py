"""
One-time password (OTP) generation, storage and verification.

Security properties
-------------------
* 6-digit codes from ``secrets`` (CSPRNG).
* Only a keyed HMAC-SHA256 of ``user_id:otp`` is stored, so a leaked database
  cannot be brute-forced offline without the server secret.
* Expiry timestamps are stored in UTC (format of SQLite CURRENT_TIMESTAMP).
* A new code invalidates every previous unused code for that user.
* A code is single-use; it is invalidated on success, on expiry and after
  OTP_MAX_VERIFY_ATTEMPTS wrong guesses.
* The plaintext OTP is never logged.
"""
import hashlib
import hmac
import logging
import os
import secrets
import string
from datetime import datetime, timedelta, timezone

from database.db_setup import get_db_connection

logger = logging.getLogger('medicore.otp')

_TS_FORMAT = '%Y-%m-%d %H:%M:%S'
_PROCESS_FALLBACK_KEY = secrets.token_bytes(32)


def _int_env(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def otp_expiry_minutes():
    return max(1, _int_env('OTP_EXPIRY_MINUTES', 10))


def otp_max_verify_attempts():
    return max(1, _int_env('OTP_MAX_VERIFY_ATTEMPTS', 5))


def _hmac_key():
    secret = os.getenv('OTP_SECRET') or os.getenv('FLASK_SECRET_KEY')
    return secret.encode('utf-8') if secret else _PROCESS_FALLBACK_KEY


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_ts(value):
    """Parse timestamps written by this module or by older versions."""
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S.%f', _TS_FORMAT):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError('Unrecognised timestamp format')


def generate_secure_otp(length=6):
    """Generates a cryptographically secure random string of digits."""
    return ''.join(secrets.choice(string.digits) for _ in range(length))


def hash_otp(otp, user_id=None):
    """Keyed hash of the OTP bound to the user it was issued for."""
    message = f'{user_id}:{otp}'.encode('utf-8')
    return hmac.new(_hmac_key(), message, hashlib.sha256).hexdigest()


def create_and_store_otp(user_id, expiration_minutes=None):
    """
    Generate an OTP, store its hash, invalidate older codes and return
    ``plaintext_otp`` (or ``None`` on database failure).
    """
    expiration_minutes = expiration_minutes or otp_expiry_minutes()
    plaintext_otp = generate_secure_otp()
    now = _utcnow()
    expires_at = now + timedelta(minutes=expiration_minutes)

    conn = get_db_connection()
    try:
        conn.execute('UPDATE user_otps SET used = 1 WHERE user_id = ? AND used = 0', (user_id,))
        conn.execute(
            '''INSERT INTO user_otps (user_id, otp_hash, expires_at, used, created_at, attempts)
               VALUES (?, ?, ?, 0, ?, 0)''',
            (user_id, hash_otp(plaintext_otp, user_id),
             expires_at.strftime(_TS_FORMAT), now.strftime(_TS_FORMAT)),
        )
        conn.commit()
        return plaintext_otp
    except Exception as e:  # pragma: no cover - logged for operators
        logger.error('[OTP ERROR] Could not store OTP for user_id=%s: %s', user_id, type(e).__name__)
        return None
    finally:
        conn.close()


def invalidate_user_otps(user_id, conn=None):
    """Mark every outstanding OTP for *user_id* as used. Returns count."""
    own = conn is None
    conn = conn or get_db_connection()
    try:
        cur = conn.execute('UPDATE user_otps SET used = 1 WHERE user_id = ? AND used = 0', (user_id,))
        if own:
            conn.commit()
        return cur.rowcount
    finally:
        if own:
            conn.close()


def recent_otp_count(user_id, window_minutes=60):
    """Number of OTPs issued to *user_id* in the last *window_minutes*."""
    since = (_utcnow() - timedelta(minutes=window_minutes)).strftime(_TS_FORMAT)
    conn = get_db_connection()
    try:
        row = conn.execute(
            'SELECT COUNT(*) FROM user_otps WHERE user_id = ? AND created_at >= ?',
            (user_id, since),
        ).fetchone()
        return row[0]
    finally:
        conn.close()


def verify_otp(user_id, provided_otp):
    """
    Verify *provided_otp* for *user_id*.

    Returns ``(is_valid, message)``. Messages are for server-side use; the
    login route returns a single generic message to clients.
    """
    provided_otp = (provided_otp or '').strip() if isinstance(provided_otp, str) else ''
    conn = get_db_connection()
    try:
        otp_record = conn.execute(
            '''SELECT id, otp_hash, expires_at, attempts
               FROM user_otps
               WHERE user_id = ? AND used = 0
               ORDER BY id DESC LIMIT 1''',
            (user_id,),
        ).fetchone()

        if not otp_record:
            return False, 'No valid OTP found.'

        try:
            expires_at = _parse_ts(otp_record['expires_at'])
        except ValueError:
            conn.execute('UPDATE user_otps SET used = 1 WHERE id = ?', (otp_record['id'],))
            conn.commit()
            return False, 'OTP has expired.'

        if _utcnow() > expires_at:
            conn.execute('UPDATE user_otps SET used = 1 WHERE id = ?', (otp_record['id'],))
            conn.commit()
            return False, 'OTP has expired.'

        if hmac.compare_digest(otp_record['otp_hash'], hash_otp(provided_otp, user_id)):
            # Atomic single-use: only one concurrent request can flip used 0 -> 1.
            cur = conn.execute('UPDATE user_otps SET used = 1 WHERE id = ? AND used = 0',
                               (otp_record['id'],))
            conn.commit()
            if cur.rowcount != 1:
                return False, 'No valid OTP found.'
            return True, 'OTP verified successfully.'

        attempts = (otp_record['attempts'] or 0) + 1
        if attempts >= otp_max_verify_attempts():
            conn.execute('UPDATE user_otps SET attempts = ?, used = 1 WHERE id = ?',
                         (attempts, otp_record['id']))
            conn.commit()
            logger.warning('[OTP] Too many incorrect attempts; OTP invalidated for user_id=%s', user_id)
            return False, 'Too many incorrect attempts. Please request a new OTP.'
        conn.execute('UPDATE user_otps SET attempts = ? WHERE id = ?', (attempts, otp_record['id']))
        conn.commit()
        return False, 'Invalid OTP.'

    except Exception as e:  # pragma: no cover - logged for operators
        logger.error('[OTP ERROR] Verification failed for user_id=%s: %s', user_id, type(e).__name__)
        return False, 'Internal error during verification.'
    finally:
        conn.close()
