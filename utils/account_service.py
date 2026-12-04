"""
Account-management operations shared by the admin API and the management
scripts in ``scripts/``. Callers own the connection and must commit.
"""
from database.db_setup import utc_now_str
from otp_service import invalidate_user_otps
from utils.auth_utils import (
    email_issue,
    is_placeholder_email,
    mask_email,
    normalize_role,
    validate_email,
)


class AccountError(Exception):
    """Validation / authorisation problem with a safe, user-facing message."""


def audit(conn, event, actor, target_user_id=None, details=None):
    """Append to auth_audit_log. *details* must not contain secrets."""
    conn.execute(
        'INSERT INTO auth_audit_log (event, actor, target_user_id, details, created_at) VALUES (?, ?, ?, ?, ?)',
        (event, actor, target_user_id, details, utc_now_str()),
    )


def email_in_use(conn, email, exclude_user_id):
    """True if another user (or another user's doctor profile) uses *email*."""
    row = conn.execute(
        'SELECT id FROM users WHERE lower(trim(email)) = lower(?) AND id != ? LIMIT 1',
        (email, exclude_user_id),
    ).fetchone()
    if row:
        return True
    row = conn.execute(
        '''SELECT id FROM doctors WHERE lower(trim(email)) = lower(?)
           AND (user_id IS NULL OR user_id != ?) LIMIT 1''',
        (email, exclude_user_id),
    ).fetchone()
    return row is not None


def change_user_email(conn, user_id, new_email, actor, *, expected_role=None,
                      forbid_roles=(), allow_placeholder=False):
    """
    Validate and update a user's e-mail address, keeping the user ID and all
    relationships. Also updates the linked doctors.email (if any), invalidates
    outstanding OTPs, revokes existing sessions (session_version + 1) and
    writes an audit record with masked addresses.
    """
    user = conn.execute('SELECT id, username, role, email FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        raise AccountError('User not found')
    role = normalize_role(user['role'])
    if expected_role and role != expected_role:
        raise AccountError(f'Target account is not an {expected_role} account')
    if role in forbid_roles:
        raise AccountError('This account type must be updated with the verified transfer procedure '
                           '(scripts/transfer_admin_email.py)')

    ok, normalized = validate_email(new_email)
    if not ok:
        raise AccountError(f'Invalid email address: {normalized}')
    if not allow_placeholder and is_placeholder_email(normalized):
        raise AccountError('Placeholder/reserved email domains cannot receive login codes; '
                           'please provide a real address')
    if (user['email'] or '').strip().lower() == normalized.lower():
        raise AccountError('The new email address is the same as the current one')
    if email_in_use(conn, normalized, user_id):
        raise AccountError('Another account already uses this email address')

    old_email = user['email']
    conn.execute(
        'UPDATE users SET email = ?, session_version = COALESCE(session_version, 0) + 1 WHERE id = ?',
        (normalized, user_id),
    )
    conn.execute('UPDATE doctors SET email = ? WHERE user_id = ?', (normalized, user_id))
    revoked = invalidate_user_otps(user_id, conn=conn)
    audit(conn, 'email_changed', actor, user_id,
          f'{mask_email(old_email)} -> {mask_email(normalized)}; otps_invalidated={revoked}; sessions_revoked')
    return {
        'user_id': user['id'],
        'username': user['username'],
        'role': role,
        'old_email_masked': mask_email(old_email),
        'new_email': normalized,
        'otps_invalidated': revoked,
    }


def list_email_issues(conn):
    """Accounts whose users.email (or linked doctors.email) is missing/malformed/placeholder."""
    rows = conn.execute(
        '''SELECT u.id, u.username, u.role, u.full_name, u.email,
                  d.id AS doctor_id, d.email AS doctor_email
           FROM users u LEFT JOIN doctors d ON d.user_id = u.id
           ORDER BY u.id'''
    ).fetchall()
    issues = []
    for r in rows:
        problem = email_issue(r['email'])
        doc_problem = None
        if r['doctor_id'] is not None:
            doc_problem = email_issue(r['doctor_email'])
            if not doc_problem and (r['doctor_email'] or '').strip().lower() != (r['email'] or '').strip().lower():
                doc_problem = 'differs from users.email'
        if problem or doc_problem:
            issues.append({
                'id': r['id'],
                'username': r['username'],
                'role': r['role'],
                'full_name': r['full_name'],
                'email': r['email'],
                'issue': problem or 'ok',
                'doctor_profile_email': r['doctor_email'] if r['doctor_id'] is not None else None,
                'doctor_profile_issue': doc_problem,
            })
    return issues
