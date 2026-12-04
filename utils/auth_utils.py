"""
Shared authentication helpers for MediCore.

Centralises username / role normalisation, e-mail validation, password
hashing and log-safe masking so that every flow (OTP send, OTP login,
signup, admin account creation, management scripts) behaves identically.
"""
import hashlib
import hmac
import os
import re

from werkzeug.security import check_password_hash, generate_password_hash

# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
# Canonical role names exactly as stored in users.role and used by
# role_required() decorators and the login page (data-role attributes).
SUPPORTED_ROLES = ('Patient', 'Doctor', 'Administrator', 'Lab')

# Accepted aliases (case-insensitive) -> canonical role.
# "Admin" is the label shown on the login card; the value sent is
# "Administrator", but we accept the label too for robustness.
_ROLE_ALIASES = {
    'patient': 'Patient',
    'doctor': 'Doctor',
    'administrator': 'Administrator',
    'admin': 'Administrator',
    'lab': 'Lab',
}

ROLE_DASHBOARDS = {
    'Administrator': '/admin-dashboard',
    'Doctor': '/doctor-dashboard',
    'Lab': '/lab-dashboard',
    'Patient': '/dashboard',
}


def normalize_role(role):
    """Return the canonical role for *role* or ``None`` if unsupported."""
    if not isinstance(role, str):
        return None
    return _ROLE_ALIASES.get(role.strip().lower())


# ---------------------------------------------------------------------------
# Usernames
# ---------------------------------------------------------------------------
USERNAME_PATTERN = re.compile(r'^[A-Za-z0-9._@-]{3,50}$')


def normalize_username(username):
    """Trim surrounding whitespace. Returns '' for non-strings."""
    if not isinstance(username, str):
        return ''
    return username.strip()


def is_valid_new_username(username):
    """Validation for *newly created* usernames (existing ones are untouched)."""
    return bool(USERNAME_PATTERN.match(username or ''))


def find_users_case_insensitive(conn, username, columns='*'):
    """
    Return every user whose trimmed, case-folded username equals *username*.

    SQLite's lower()/trim() are used on BOTH sides so that the comparison is
    identical to the one used by the case-insensitive unique index created in
    ``database.db_setup.ensure_schema``.
    """
    return conn.execute(
        f'SELECT {columns} FROM users WHERE lower(trim(username)) = lower(trim(?))',
        (username,),
    ).fetchall()


def resolve_login_user(conn, username):
    """
    Resolve a login identifier to exactly one user row, or ``None``.

    * Exactly one case-insensitive match  -> that user.
    * Several case-insensitive matches (legacy data that differs only by
      case/whitespace) -> only an exact (trimmed, case-sensitive) match is
      accepted, which preserves the original behaviour for those accounts and
      never guesses between two different people.
    """
    username = normalize_username(username)
    if not username:
        return None
    rows = find_users_case_insensitive(conn, username)
    if len(rows) == 1:
        return rows[0]
    if len(rows) > 1:
        exact = [r for r in rows if (r['username'] or '').strip() == username]
        if len(exact) == 1:
            return exact[0]
    return None


def username_exists(conn, username, exclude_user_id=None):
    rows = find_users_case_insensitive(conn, username, columns='id')
    return any(r['id'] != exclude_user_id for r in rows)


# ---------------------------------------------------------------------------
# E-mail validation
# ---------------------------------------------------------------------------
_LOCAL_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LOCAL_RE = re.compile(rf'^{_LOCAL_ATOM}(?:\.{_LOCAL_ATOM})*$')  # no leading/trailing/double dots
_LABEL_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$')
_TLD_RE = re.compile(r'^(?:[A-Za-z]{2,63}|xn--[A-Za-z0-9-]{1,59})$')

# Reserved names (RFC 2606 / RFC 6761) that can never receive mail.
_RESERVED_TLDS = ('example', 'test', 'invalid', 'localhost', 'local')
_DEFAULT_PLACEHOLDER_DOMAINS = (
    'example.com,example.net,example.org,hospital.com,email.com,test.com'
)


def validate_email(email):
    """
    Return ``(True, normalized_email)`` or ``(False, reason)``.

    Practical RFC 5321/5322 "dot-atom" validation; rejects addresses such as
    ``dr..rajesh.kumar@hospital.com`` (consecutive dots), missing TLDs, spaces,
    multiple '@', over-long parts, etc.
    """
    if not isinstance(email, str):
        return False, 'missing'
    email = email.strip()
    if not email:
        return False, 'missing'
    if len(email) > 254:
        return False, 'too long'
    if email.count('@') != 1:
        return False, "must contain exactly one '@'"
    local, domain = email.rsplit('@', 1)
    if not local or len(local) > 64:
        return False, 'invalid local part length'
    if '..' in local:
        return False, 'consecutive dots in local part'
    if local.startswith('.') or local.endswith('.'):
        return False, 'local part starts or ends with a dot'
    if not _LOCAL_RE.match(local):
        return False, 'invalid characters in local part'
    labels = domain.split('.')
    if len(labels) < 2:
        return False, 'domain has no top-level domain'
    if any(not _LABEL_RE.match(label) for label in labels):
        return False, 'invalid domain'
    if not _TLD_RE.match(labels[-1]):
        return False, 'invalid top-level domain'
    # Normalise only the domain part (local parts may be case-sensitive).
    return True, f'{local}@{domain.lower()}'


def is_valid_email(email):
    return validate_email(email)[0]


def placeholder_domains():
    raw = os.getenv('PLACEHOLDER_EMAIL_DOMAINS', _DEFAULT_PLACEHOLDER_DOMAINS)
    return {d.strip().lower() for d in raw.split(',') if d.strip()}


def is_placeholder_email(email):
    """True for reserved / known placeholder domains (configurable)."""
    if not isinstance(email, str) or '@' not in email:
        return False
    domain = email.strip().rsplit('@', 1)[1].lower()
    if domain.rsplit('.', 1)[-1] in _RESERVED_TLDS:
        return True
    return domain in placeholder_domains()


def block_placeholder_emails():
    return os.getenv('BLOCK_PLACEHOLDER_EMAILS', 'true').strip().lower() not in ('0', 'false', 'no', 'off')


def email_issue(email):
    """Return a short issue description for reports, or ``None`` if OK."""
    ok, reason = validate_email(email)
    if not ok:
        return 'missing' if reason == 'missing' else f'malformed ({reason})'
    if is_placeholder_email(email):
        return 'placeholder domain (needs real address)'
    return None


def is_deliverable_email(email):
    """Valid syntax and (unless allowed by config) not a placeholder domain."""
    if not is_valid_email(email):
        return False
    if block_placeholder_emails() and is_placeholder_email(email):
        return False
    return True


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
_HASH_PREFIX_RE = re.compile(r'^(?:scrypt|pbkdf2):[^$]+\$[^$]+\$[0-9a-f]+$')
MIN_PASSWORD_LENGTH = 6  # matches the existing signup page validation


def _hash_method():
    # scrypt is Werkzeug's default; fall back if OpenSSL lacks scrypt.
    return 'scrypt' if hasattr(hashlib, 'scrypt') else 'pbkdf2:sha256:600000'


def hash_password(password):
    if not isinstance(password, str) or not password:
        raise ValueError('Password must be a non-empty string')
    return generate_password_hash(password, method=_hash_method())


def is_password_hashed(stored):
    return isinstance(stored, str) and bool(_HASH_PREFIX_RE.match(stored))


def verify_password(stored, provided):
    """
    Return ``(matches, needs_rehash)``.

    Supports legacy plaintext values (constant-time compare) so accounts that
    have not yet been migrated keep working; callers should re-hash and store
    when ``needs_rehash`` is True.
    """
    if not isinstance(stored, str) or not isinstance(provided, str) or not stored:
        return False, False
    if is_password_hashed(stored):
        return check_password_hash(stored, provided), False
    matches = hmac.compare_digest(stored.encode('utf-8'), provided.encode('utf-8'))
    return matches, matches


# ---------------------------------------------------------------------------
# Log-safe masking
# ---------------------------------------------------------------------------
def mask_email(email):
    """'john.doe@gmail.com' -> 'j***@g***.com' (safe for logs)."""
    if not isinstance(email, str) or '@' not in email:
        return '<invalid>'
    local, domain = email.strip().rsplit('@', 1)
    dom_parts = domain.split('.')
    tld = dom_parts[-1] if len(dom_parts) > 1 else ''
    masked_domain = (dom_parts[0][:1] + '***') + (f'.{tld}' if tld else '')
    return f'{local[:1]}***@{masked_domain}'


def identifier_fingerprint(value):
    """Short non-reversible fingerprint used to correlate log lines."""
    return hashlib.sha256((value or '').strip().lower().encode('utf-8')).hexdigest()[:10]
