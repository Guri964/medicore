"""
Change the e-mail address of an existing Administrator account (e.g. hand over admin to a new person).

The account keeps its user ID (default 1), username, role and every related
record; only users.email changes. Afterwards all outstanding OTPs for the
account are invalidated and all existing admin sessions are revoked.

Run by the hospital's own authorised operator (see ADMIN_MANAGEMENT_GUIDE.txt).
The person who owns the new mailbox must be available to read back the
confirmation code that is e-mailed to it.

Usage (interactive - the address is typed twice, never passed on the command line):
  python scripts/transfer_admin_email.py --authorized-by "Your name, reason/date"

Options:
  --user-id N          target account (default 1)
  --email-env VAR      read the new address from environment variable VAR instead of prompting
  --skip-verification  do not e-mail a confirmation code to the new address (NOT recommended;
                       only if SMTP is not configured yet and the address was verified another way)
  --yes                skip the final TRANSFER confirmation prompt
  --db PATH            database file (default: application database)

Flow: validate target is an Administrator -> validate address (syntax, not a
placeholder, not used by another account) -> e-mail a 6-digit confirmation
code to the NEW address and require it to be typed back (proves the new owner
can receive admin OTPs, so the admin never gets locked out) -> backup ->
update in one transaction -> audit log entry.
"""
import hmac
import os
import secrets
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import apply_db_arg, base_parser, confirm  # noqa: E402

CODE_TTL_SECONDS = 600
MAX_CODE_ATTEMPTS = 3


def load_admin(conn, user_id):
    from utils.auth_utils import normalize_role
    row = conn.execute('SELECT id, username, role, full_name, email FROM users WHERE id = ?', (user_id,)).fetchone()
    if not row:
        raise SystemExit(f'ERROR: no user with id {user_id}')
    if normalize_role(row['role']) != 'Administrator':
        raise SystemExit(f'ERROR: user id {user_id} is not an Administrator (role={row["role"]!r}); aborting')
    return row


def precheck_email(conn, user_id, new_email):
    """Validate without modifying anything. Returns the normalised address."""
    from utils.account_service import email_in_use
    from utils.auth_utils import is_placeholder_email, validate_email
    ok, normalized = validate_email(new_email)
    if not ok:
        raise SystemExit(f'ERROR: invalid e-mail address ({normalized})')
    if is_placeholder_email(normalized):
        raise SystemExit('ERROR: placeholder/reserved domains cannot receive OTPs')
    current = conn.execute('SELECT email FROM users WHERE id = ?', (user_id,)).fetchone()[0]
    if (current or '').strip().lower() == normalized.lower():
        raise SystemExit('ERROR: the new address is the same as the current one')
    if email_in_use(conn, normalized, user_id):
        raise SystemExit('ERROR: another account already uses this address (duplicate-account conflict)')
    return normalized


def send_verification_code(new_email, send=None):
    """E-mail a one-off code to the new address. Returns (code, sent_at)."""
    if send is None:
        from utils.email_sender import send_email as send
    code = ''.join(secrets.choice('0123456789') for _ in range(6))
    body = ('This address has been nominated as the MediCore AI administrator e-mail.\n\n'
            f'Confirmation code: {code}\n\n'
            'Give this code to the person performing the transfer only if you requested it. '
            'It expires in 10 minutes.\n\nMediCore AI Security')
    result = send(new_email, 'MediCore AI - confirm administrator e-mail transfer', body)
    if not result.get('success'):
        raise SystemExit(f'ERROR: could not send the confirmation code ({result.get("error_type")}). '
                         'Fix the SMTP settings (python scripts/check_email_config.py) and retry. Nothing was changed.')
    return code, time.monotonic()


def code_matches(expected, provided, sent_at, now=None):
    now = time.monotonic() if now is None else now
    if now - sent_at > CODE_TTL_SECONDS:
        return False
    return hmac.compare_digest(expected, (provided or '').strip())


def perform_transfer(conn, user_id, new_email, authorized_by):
    """Atomic update. Caller handles backup. Returns the change summary."""
    from utils.account_service import change_user_email
    actor = f'cli:transfer_admin_email authorized_by={authorized_by[:120]}'
    conn.execute('BEGIN IMMEDIATE')
    try:
        result = change_user_email(conn, user_id, new_email, actor, expected_role='Administrator')
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise


def main():
    parser = base_parser('Transfer the Administrator e-mail address')
    parser.add_argument('--user-id', type=int, default=1)
    parser.add_argument('--authorized-by', required=True,
                        help='Free-text note: who approved/performed the change and why (recorded in auth_audit_log)')
    parser.add_argument('--email-env', help='Environment variable holding the new address')
    parser.add_argument('--skip-verification', action='store_true')
    parser.add_argument('--yes', action='store_true')
    args = parser.parse_args()
    db_path = apply_db_arg(args)
    from database import db_setup
    from utils.account_service import AccountError
    from utils.auth_utils import mask_email

    db_setup.bootstrap_database()  # pending additive migrations only, backed up first
    conn = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        admin = load_admin(conn, args.user_id)
        print(f'Target account: id={admin["id"]} username={admin["username"]!r} role={admin["role"]} '
              f'current e-mail={mask_email(admin["email"])}')

        if args.email_env:
            new_email = os.environ.get(args.email_env, '')
            if not new_email:
                raise SystemExit(f'ERROR: environment variable {args.email_env} is empty')
        else:
            new_email = input('New administrator e-mail: ').strip()
            again = input('Re-enter the new e-mail: ').strip()
            if new_email.lower() != again.lower():
                raise SystemExit('ERROR: the addresses do not match; nothing changed')
        new_email = precheck_email(conn, admin['id'], new_email)

        if args.skip_verification:
            print('WARNING: skipping e-mail verification. Make sure the new owner can receive mail at this address, '
                  'otherwise admin login (OTP) will fail.')
        else:
            print(f'Sending a confirmation code to {mask_email(new_email)} ...')
            code, sent_at = send_verification_code(new_email)
            for attempt in range(1, MAX_CODE_ATTEMPTS + 1):
                entered = input(f'Enter the 6-digit code received at the new address (attempt {attempt}/{MAX_CODE_ATTEMPTS}): ')
                if code_matches(code, entered, sent_at):
                    print('Address verified.')
                    break
                print('Incorrect or expired code.')
            else:
                raise SystemExit('ERROR: address not verified; nothing changed')

        if not args.yes and not confirm(
                f'Change admin id={admin["id"]} e-mail {mask_email(admin["email"])} -> {new_email}?', 'TRANSFER'):
            raise SystemExit('Cancelled; nothing changed')

        backup = db_setup.backup_database('pre-admin-email-transfer')
        print(f'Backup created: {backup}')
        try:
            result = perform_transfer(conn, admin['id'], new_email, args.authorized_by)
        except AccountError as e:
            raise SystemExit(f'ERROR: {e}; nothing changed')
        print('Transfer complete:')
        print(f'  user id preserved : {result["user_id"]}  (username {result["username"]!r})')
        print(f'  e-mail            : {result["old_email_masked"]} -> {result["new_email"]}')
        print(f'  OTPs invalidated  : {result["otps_invalidated"]}')
        print('  sessions revoked  : yes (all existing admin sessions must sign in again)')
        print(f'Next: sign in at /login with the Admin card and username {result["username"]!r}; the OTP will go to the new address.')
        print(f'Rollback: python scripts/db_backup.py restore "{backup}"')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
