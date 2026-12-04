"""
Read-only database consistency audit.

Produces a Markdown report of records that need CLIENT CONFIRMATION. It never
modifies the database and never prints password values.

Checks
  * user count (optionally compared with --expected-users, e.g. 45)
  * unsupported / non-canonical roles
  * role <-> profile mismatches (Doctor without doctors row, doctors row on a
    non-Doctor user, Patient without patients row, ...)
  * usernames that *suggest* a different role than stored (e.g. 'doctorm'
    stored as Patient) - reported only, never auto-promoted
  * usernames with surrounding whitespace / case-insensitive duplicates
  * missing, malformed and placeholder e-mail addresses (users + doctors)
  * duplicate e-mail addresses
  * plaintext (unhashed) password count
  * orphaned foreign keys, PRAGMA integrity_check / foreign_key_check

Usage:
  python scripts/db_audit.py [--db PATH] [--expected-users 45] [--out reports/db_audit.md]
"""
import os
import re
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import PROJECT_ROOT, apply_db_arg, base_parser  # noqa: E402

ROLE_HINT_PATTERNS = [
    (re.compile(r'^(dr[._-]?|doc|doctor)', re.I), 'Doctor'),
    (re.compile(r'(admin)', re.I), 'Administrator'),
    (re.compile(r'^(lab|labtech|lab_tech)', re.I), 'Lab'),
]

ORPHAN_CHECKS = [
    ('doctors.user_id -> users', 'SELECT id, user_id FROM doctors WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)'),
    ('patients.user_id -> users', 'SELECT id, user_id FROM patients WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)'),
    ('appointments.patient_id -> patients', 'SELECT id, patient_id FROM appointments WHERE patient_id IS NOT NULL AND patient_id NOT IN (SELECT id FROM patients)'),
    ('appointments.doctor_id -> doctors', 'SELECT id, doctor_id FROM appointments WHERE doctor_id IS NOT NULL AND doctor_id NOT IN (SELECT id FROM doctors)'),
    ('lab_tests.patient_id -> patients', 'SELECT id, patient_id FROM lab_tests WHERE patient_id IS NOT NULL AND patient_id NOT IN (SELECT id FROM patients)'),
    ('lab_tests.doctor_id -> doctors', 'SELECT id, doctor_id FROM lab_tests WHERE doctor_id IS NOT NULL AND doctor_id NOT IN (SELECT id FROM doctors)'),
    ('beds.patient_id -> patients', 'SELECT id, patient_id FROM beds WHERE patient_id IS NOT NULL AND patient_id NOT IN (SELECT id FROM patients)'),
    ('user_otps.user_id -> users', 'SELECT id, user_id FROM user_otps WHERE user_id NOT IN (SELECT id FROM users)'),
    ('doctor_leaves.doctor_id -> doctors', 'SELECT id, doctor_id FROM doctor_leaves WHERE doctor_id NOT IN (SELECT id FROM doctors)'),
]


def _table_exists(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _md_table(headers, rows):
    if not rows:
        return '_None found._\n'
    out = ['| ' + ' | '.join(headers) + ' |', '|' + '---|' * len(headers)]
    for r in rows:
        out.append('| ' + ' | '.join(str(c if c is not None else '') .replace('|', '\\|') for c in r) + ' |')
    return '\n'.join(out) + '\n'


def run_audit(conn, expected_users=None):
    """Return (markdown_text, summary_dict). Pure read-only."""
    from utils.auth_utils import (SUPPORTED_ROLES, email_issue, is_password_hashed,
                                  mask_email, normalize_role)
    conn.row_factory = sqlite3.Row
    users = conn.execute('SELECT * FROM users ORDER BY id').fetchall()
    doctors_by_user = {}
    if _table_exists(conn, 'doctors'):
        for d in conn.execute('SELECT * FROM doctors'):
            doctors_by_user.setdefault(d['user_id'], []).append(d)
    patients_by_user = {}
    if _table_exists(conn, 'patients'):
        for p in conn.execute('SELECT * FROM patients'):
            patients_by_user.setdefault(p['user_id'], []).append(p)

    summary = {'users': len(users)}
    md = ['# MediCore Database Audit\n',
          f'- Generated: {datetime.now():%Y-%m-%d %H:%M:%S}',
          f'- Database: `{conn.execute("PRAGMA database_list").fetchone()[2]}`',
          '- Mode: read-only (no records were modified)\n']

    # --- counts
    md.append('## 1. Record counts\n')
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    md.append(_md_table(['Table', 'Rows'], [(t, conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]) for t in tables]))
    if expected_users is not None:
        status = 'MATCH' if len(users) == expected_users else 'MISMATCH - confirm with client'
        md.append(f'\nUsers found: **{len(users)}**, expected: **{expected_users}** -> **{status}**\n')
        summary['expected_users_match'] = len(users) == expected_users

    roles = {}
    for u in users:
        roles[u['role']] = roles.get(u['role'], 0) + 1
    md.append('\n### Role distribution\n')
    md.append(_md_table(['Stored role', 'Users'], sorted(roles.items(), key=lambda kv: str(kv[0]))))

    # --- roles
    md.append('\n## 2. Role consistency (requires client confirmation - nothing changed)\n')
    role_rows = []
    for u in users:
        uid, stored = u['id'], u['role']
        canon = normalize_role(stored)
        if canon is None:
            role_rows.append((uid, u['username'], stored, 'Unsupported role value', f'One of {", ".join(SUPPORTED_ROLES)}'))
            continue
        if canon != stored:
            role_rows.append((uid, u['username'], stored, f'Non-canonical spelling of {canon}', canon))
        has_doc = uid in doctors_by_user
        has_pat = uid in patients_by_user
        if canon == 'Doctor' and not has_doc:
            role_rows.append((uid, u['username'], stored, 'Doctor without doctors profile row', 'Create profile or confirm role'))
        if canon != 'Doctor' and has_doc:
            role_rows.append((uid, u['username'], stored, 'Has doctors profile row but role is not Doctor', 'Confirm intended role'))
        if canon == 'Patient' and not has_pat:
            role_rows.append((uid, u['username'], stored, 'Patient without patients profile row', 'Confirm'))
        if canon != 'Patient' and has_pat:
            role_rows.append((uid, u['username'], stored, 'Has patients profile row but role is not Patient', 'Confirm'))
        uname = (u['username'] or '').strip()
        for pattern, hinted in ROLE_HINT_PATTERNS:
            if pattern.search(uname) and hinted != canon:
                role_rows.append((uid, u['username'], stored,
                                  f'Username suggests {hinted} but stored as {canon}',
                                  'CONFIRM with client - do not change automatically'))
                break
    md.append(_md_table(['User ID', 'Username', 'Stored role', 'Finding', 'Action'], role_rows))
    summary['role_findings'] = len(role_rows)

    # --- usernames
    md.append('\n## 3. Username normalisation\n')
    ws = [(u['id'], repr(u['username'])) for u in users if (u['username'] or '') != (u['username'] or '').strip()]
    md.append('### Leading/trailing whitespace\n')
    md.append(_md_table(['User ID', 'Username (repr)'], ws))
    dups = conn.execute('''SELECT lower(trim(username)) AS norm, group_concat(id) AS ids, group_concat(username, ' / ') AS names
                           FROM users GROUP BY lower(trim(username)) HAVING COUNT(*) > 1''').fetchall()
    md.append('\n### Case-insensitive duplicates (block the unique index; must be resolved by the client)\n')
    md.append(_md_table(['Normalised', 'User IDs', 'Usernames'], [(d['norm'], d['ids'], d['names']) for d in dups]))
    summary['username_ci_duplicates'] = len(dups)
    summary['username_whitespace'] = len(ws)

    # --- emails
    md.append('\n## 4. E-mail addresses requiring a valid address\n')
    md.append('Placeholder / malformed addresses cannot receive OTPs; the app will not send codes to them. '
              'Do **not** invent replacements - collect real addresses from each person.\n')
    email_rows = []
    for u in users:
        issue = email_issue(u['email'])
        if issue:
            email_rows.append((u['id'], u['username'], u['role'], u['full_name'], 'users.email', u['email'] or '', issue))
        for d in doctors_by_user.get(u['id'], []):
            d_issue = email_issue(d['email'])
            if d_issue:
                email_rows.append((u['id'], u['username'], u['role'], u['full_name'], f'doctors.email (doctor id {d["id"]})', d['email'] or '', d_issue))
            elif (d['email'] or '').strip().lower() != (u['email'] or '').strip().lower():
                email_rows.append((u['id'], u['username'], u['role'], u['full_name'], f'doctors.email (doctor id {d["id"]})',
                                   mask_email(d['email']), 'differs from users.email'))
    md.append(_md_table(['User ID', 'Username', 'Role', 'Name', 'Field', 'Current value', 'Issue'], email_rows))
    summary['email_findings'] = len(email_rows)
    summary['malformed_emails'] = sum(1 for r in email_rows if r[6].startswith('malformed'))

    dup_emails = conn.execute('''SELECT lower(trim(email)) AS e, group_concat(id) AS ids FROM users
                                 WHERE email IS NOT NULL AND trim(email) != ''
                                 GROUP BY lower(trim(email)) HAVING COUNT(*) > 1''').fetchall()
    md.append('\n### Duplicate e-mail addresses (shared inbox receives several accounts\' OTPs)\n')
    md.append(_md_table(['E-mail (masked)', 'User IDs'], [(mask_email(d['e']), d['ids']) for d in dup_emails]))

    # --- passwords
    md.append('\n## 5. Password storage\n')
    hashed = sum(1 for u in users if is_password_hashed(u['password']))
    plain = len(users) - hashed
    md.append(f'- Hashed: **{hashed}**\n- Plaintext (legacy, needs migration): **{plain}**\n')
    md.append('\nPassword values are never displayed. Run `scripts/migrate_passwords.py` to hash plaintext values.\n')
    summary['plaintext_passwords'] = plain

    # --- admin
    md.append('\n## 6. Administrator accounts\n')
    admins = [(u['id'], u['username'], mask_email(u['email']), email_issue(u['email']) or 'ok')
              for u in users if normalize_role(u['role']) == 'Administrator']
    md.append(_md_table(['User ID', 'Username', 'E-mail (masked)', 'E-mail status'], admins))

    # --- integrity
    md.append('\n## 7. Relational integrity\n')
    orphan_rows = []
    for label, sql in ORPHAN_CHECKS:
        table = label.split('.')[0]
        if not _table_exists(conn, table):
            continue
        try:
            rows = conn.execute(sql).fetchall()
        except sqlite3.OperationalError:
            continue
        if rows:
            orphan_rows.append((label, len(rows), ', '.join(str(r[0]) for r in rows[:20])))
    md.append(_md_table(['Relationship', 'Orphan rows', 'Row IDs (first 20)'], orphan_rows))
    integrity = conn.execute('PRAGMA integrity_check').fetchone()[0]
    fk = conn.execute('PRAGMA foreign_key_check').fetchall()
    md.append(f'\n- `PRAGMA integrity_check`: **{integrity}**\n- `PRAGMA foreign_key_check` violations: **{len(fk)}**\n')
    summary['integrity'] = integrity
    summary['orphans'] = sum(r[1] for r in orphan_rows)
    return '\n'.join(md), summary


def main():
    parser = base_parser(__doc__.split('\n')[1])
    parser.add_argument('--expected-users', type=int, default=None)
    parser.add_argument('--out', default=None, help='Output Markdown file (default reports/db_audit-<time>.md)')
    args = parser.parse_args()
    db_path = apply_db_arg(args)

    # Open read-only so the audit can never change data.
    uri = 'file:' + db_path.replace('\\', '/') + '?mode=ro'
    conn = sqlite3.connect(uri, uri=True)
    try:
        text, summary = run_audit(conn, args.expected_users)
    finally:
        conn.close()

    out = args.out or os.path.join(PROJECT_ROOT, 'reports', f'db_audit-{datetime.now():%Y%m%d-%H%M%S}.md')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write(text)
    print(f'Audit report written to: {out}')
    for k, v in summary.items():
        print(f'  {k}: {v}')
    print('NOTE: the report contains usernames and e-mail addresses - store it securely (reports/ is git-ignored).')


if __name__ == '__main__':
    main()
