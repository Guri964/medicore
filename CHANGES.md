# CHANGES — C362 Medicore bug fixes and client requirements

Base commit: `d8a45ee` ("Initial existing Medicore project"). The stack is unchanged: Flask, SQLite, Jinja templates, Tailwind CDN and vanilla JS. No framework was added. No routes, templates or modules were removed. No new runtime dependency was added (password hashing uses Werkzeug, which Flask already installs).

---

## 1. Root-cause analysis (verified independently)

I reproduced every symptom on the original code (with an isolated copy and a temp DB) before changing anything.

| Reported symptom | Verified root cause |
|---|---|
| `POST /api/auth/send-otp` → **404**, while `GET` → 405 | The route exists. The 404 is the app's **own** `"User not found."` response. `send_login_otp` ran `WHERE username = ? AND role = ?` with **exact** matching. It failed for `Admin`, `" admin "`, or any case/whitespace difference. |
| `doctorm` stored as **Patient** | The **Sign Up page offers a "Doctor" card**, but `/signup` hard-coded `role = 'Patient'` and silently created a patients row. A doctor who registered this way then picked the Doctor card at login, and the lookup `role='Doctor'` returned 404. |
| Doctor e-mails like `dr..rajesh.kumar@hospital.com` | Seed code: `name.replace(' ', '.')` on `"Dr. Rajesh Kumar"` produces `Dr..Rajesh.Kumar` (two dots in a row, which is invalid). `hospital.com` is also a real third-party domain. |
| Plaintext passwords | Seed and `/signup`, `/api/admin/create-doctor` and `/api/admin/create-lab` inserted the raw password. |
| OTP e-mail problems (found during inspection) | (a) `starttls()` was called **without an SSL context**, so the server certificate was **not verified**. (b) `verify_otp` parsed expiry with `'%Y-%m-%d %H:%M:%S.%f'`, so any code created when microseconds were exactly 0 crashed as "Internal error". (c) No attempt limit, resend cooldown or rate limit. (d) An OTP whose e-mail failed stayed valid. (e) Unsalted SHA-256 of a 6-digit code (brute-forceable offline). (f) No recipient validation. (g) Expiry used local time while `created_at` used UTC. |
| Additional critical findings | **Hardcoded `app.secret_key`**: anyone with the source code could forge an Administrator session cookie. **App crashed at import if `GROQ_API_KEY` was missing**, so login could not work at all without an AI key. `if not os.path.exists('database/hospital.db')` depended on the **working directory**. Existing DBs never received new tables (e.g. `user_otps`), because `initialize_database()` only ran when the file was missing. `app.run(debug=True)` was hard-coded, which also made the reminder scheduler start **twice** under the reloader. Patients could call `/api/diagnostics/upload` and read **other patients'** lab reports via `/api/diagnostics/report/<id>`. |

---

## 2. File-by-file changes

### `app.py`
- **Config**: `.env` is loaded from the project folder explicitly. `FLASK_SECRET_KEY` comes from the environment (a random key plus a warning if unset). Cookies are set `HttpOnly` and `SameSite=Lax`; `SESSION_COOKIE_SECURE` and `TRUST_PROXY` (ProxyFix) are optional.
- **Database bootstrap at import**: `bootstrap_database()` creates and seeds a new DB, or applies additive migrations to an existing one **after taking a backup**.
- **`before_request`**: alongside the existing `last_active` update, it now revokes the session if the user was deleted, the role changed, or `session_version` changed (e-mail transfer). It fails closed.
- **`/login` (OTP verify)**:
  - Uses the same normalisation as send-otp: username trimmed and case-insensitive, role validated and canonicalised.
  - The OTP must be 6 digits.
  - The stored role must equal the selected role.
  - Every failure returns one generic 401 message.
  - The session is cleared before login (prevents session fixation).
  - `session_version` is stored in the session.
  - Per-IP and per-identifier rate limits apply.
- **`/api/auth/send-otp`**:
  - Same normalisation. An invalid role returns 400.
  - Unknown user, wrong role, or an invalid/placeholder e-mail all return the **same generic 200 response** (no account enumeration), and the reason is logged server-side.
  - Rate limits: resend cooldown (60 s), 5 per account per hour, and a per-IP limit. These are applied identically to existing and non-existing accounts. There is also a persistent DB backstop.
  - When SMTP fails, the generated OTP is **invalidated** and the endpoint returns **503** with an honest error. It is never reported as success.
  - The response includes `resend_after` and `expires_in`.
- **`/signup`**:
  - Self-registration as Doctor is **explicitly refused (403, clear message)** instead of silently creating a Patient.
  - Username format is validated, with a case-insensitive duplicate check.
  - E-mail is validated and placeholder domains are refused. Minimum password length is enforced server-side.
  - The **password is hashed**. Missing fields return 400 instead of a 500.
- **`/api/admin/create-doctor`, `/api/admin/create-lab`**: same validation. Duplicate e-mail check. Hashed passwords. Internal exception text is no longer returned.
- **New** `GET /api/admin/email-issues` and `POST /api/admin/users/<id>/email` (Administrator only): list and correct invalid e-mails. Administrator accounts are refused here; they must use the verified transfer script.
- `/api/diagnostics/upload` now requires the Lab, Doctor or Administrator role. `/api/diagnostics/report/<id>` lets patients read only their own reports.
- `__main__`: `FLASK_DEBUG` (default off), `FLASK_RUN_HOST` and `PORT` come from the environment. `app.debug` is set before `init_scheduler` so the scheduler starts once.

### `database/db_setup.py`
- `DB_PATH` is absolute, based on the file's location. `MEDICORE_DB_PATH` can override it (relative paths resolve against the project root); tests use this.
- `get_db_connection()` adds a 15 s busy timeout.
- New `backup_database()` / `restore_database()` use the SQLite online-backup API. Backups go next to the DB in `backups/`.
- New `ensure_schema()` / `pending_schema_changes()` make **additive-only** migrations:
  - add `users.session_version` and `user_otps.attempts`;
  - add `users.last_active`, `appointments.reminder_sent` and `lab_tests.report_content` if an old DB lacks them;
  - create tables `auth_audit_log` and `user_otps` if missing;
  - create index `idx_user_otps_user`;
  - create the case-insensitive unique index `idx_users_username_ci`, but **only if no case-insensitive duplicates exist** (otherwise it warns).
  - Outstanding OTPs from the old implementation are marked used once. No rows, columns or tables are ever dropped.
- New `bootstrap_database()`.
- Seed data (only used for a **brand-new** DB):
  - random per-account passwords, stored hashed (no hardcoded `admin123` etc.);
  - valid e-mails on the reserved `medicore.example` domain (no `dr..` artefact, no real third-party domain);
  - the admin e-mail comes from `SEED_ADMIN_EMAIL` instead of a hardcoded personal Gmail address.
  - Usernames, roles, departments and all other demo data are unchanged.

### `otp_service.py` (same public function names)
- Stores HMAC-SHA256 of `user_id:otp`, keyed with `OTP_SECRET` or `FLASK_SECRET_KEY`.
- Timestamps are UTC, and older formats parse robustly.
- Comparison is constant-time.
- Codes are single-use (atomic `used=0→1`). A code is invalidated after `OTP_MAX_VERIFY_ATTEMPTS` (5) wrong tries.
- New `invalidate_user_otps()` and `recent_otp_count()`. Expiry is configurable (`OTP_EXPIRY_MINUTES`).

### `utils/email_sender.py` (same public API)
- Configuration is read **at call time**: `SMTP_HOST`/`SMTP_SERVER`, `SMTP_PORT`, `SMTP_SECURITY` (`starttls`/`ssl`), `SMTP_TIMEOUT`, `SENDER_NAME`.
- **TLS certificate verification** (`ssl.create_default_context()`). Port 465 uses SMTP_SSL. Connection timeout. Context-manager cleanup.
- Spaces in Gmail App Passwords are removed automatically.
- The recipient is validated before connecting.
- Specific handling for authentication, recipient, connection, TLS, DNS and timeout errors, with an actionable hint.
- `[EMAIL ERROR] <Type>: <sanitised message>` logs scrub passwords and mask addresses (`j***@g***.com`). OTPs and full addresses are never logged.
- New `check_email_configuration()`.
- `send_notification_email()` skips malformed or placeholder recipients (e.g. the `patient@hospital.com` fallback in `appointment_agent`).

### New `utils/auth_utils.py`
- `SUPPORTED_ROLES`, role aliases (`Admin`→`Administrator`), `normalize_role/username`.
- `resolve_login_user()`: case-insensitive lookup. It **never guesses** between case-insensitive duplicates; only an exact match is accepted in that case.
- E-mail validation (dot-atom rules), placeholder detection (configurable `PLACEHOLDER_EMAIL_DOMAINS`, `BLOCK_PLACEHOLDER_EMAILS`).
- Werkzeug password hashing (scrypt, with a pbkdf2 fallback).
- `verify_password()`, with legacy-plaintext support plus a `needs_rehash` flag.
- Log masking helpers.

### New `utils/rate_limiter.py`
Thread-safe in-memory sliding-window limiter. No dependency.

### New `utils/account_service.py`
- `change_user_email()`, shared by the admin API and scripts:
  - validates format, placeholder status and duplicates;
  - updates `users.email` and `doctors.email` and keeps the ID;
  - invalidates OTPs, bumps `session_version`, and writes a masked audit record.
- `list_email_issues()`, `audit()`.

### `utils/gemini_chatbot.py`
The Groq client is created lazily, so the app (and login) starts without `GROQ_API_KEY`. AI features use their existing error fallbacks.

### `utils/scheduler.py`
Reminder e-mails are skipped for malformed or placeholder addresses.

### `templates/login.html`
Functional changes only; the layout and classes are unchanged.
- Working spinner: Font Awesome was never loaded, so the old `fa-spinner` icon was invisible.
- Duplicate-submit guard. Client-side role/username/6-digit validation. Trimmed username.
- The username and role used for the OTP are locked for verification, and the role cards are locked after sending.
- **Resend OTP** button with a countdown from the server's `resend_after`, plus a "Use a different account" reset link.
- 429 / 503 / validation / non-JSON / timeout / offline errors are shown in the existing message box. Success is only shown on a real 200.
- Redirect after successful verification.
- `inputmode="numeric"` and `autocomplete="one-time-code"`.

### `templates/admin.html`
Adds one card in the existing style, **"Accounts Needing Email Correction"**. It lists accounts with bad e-mails and has an *Update* button (address entered twice). Output is HTML-escaped. Nothing else changed.

### New scripts (`scripts/`; all accept `--db PATH` and back up before writing)
| Script | Purpose |
|---|---|
| `db_audit.py` | **Read-only** Markdown report covering user count vs `--expected-users`, role inconsistencies (incl. username-suggests-role such as `doctorm`, reported only), username whitespace and case-insensitive duplicates, malformed/placeholder/duplicate e-mails (users and doctors), plaintext password count (values never shown), orphaned foreign keys, and `integrity_check`. |
| `migrate_db.py` | Dry-run or `--apply` of the additive schema migrations. Lists each change actually applied. |
| `migrate_passwords.py` | Dry-run or `--apply`. Hashes plaintext passwords in one transaction, verifies each hash first, and is idempotent. |
| `transfer_admin_email.py` | Verified administrator e-mail transfer (see section 4). |
| `update_user_email.py` | CLI equivalent of the admin e-mail correction panel. `--list` is read-only. |
| `set_user_role.py` | Applies a confirmed role change, including granting or removing Administrator. Granting requires a valid e-mail and typing the username. Removing the last usable administrator is refused. Creates the doctor/patient profile if needed and keeps existing profiles. |
| `list_users.py` | **Read-only** user listing (by role, search or ID) with e-mail deliverability status, plus recent audit events. |
| `db_backup.py` | `backup` / `list` / `restore` (integrity check plus a safety copy). |
| `check_email_config.py` | Static SMTP checks. `--send` sends a real test mail to the sender's own mailbox. |

### Other files
- `.env.example` (new): every configuration variable, sanitised and documented.
- `.gitignore`: adds `database/backups/` and `reports/`, which contain personal data.
- `requirements_updated.txt`: re-encoded from UTF-16 to UTF-8, with the **same pins**.
- `requirements-dev.txt` (new): `pytest`.
- `howtorun.txt` (new): full PowerShell guide. `how_to_run.txt` keeps its content plus a pointer.
- `CLIENT_ACTION_CHECKLIST.md`, `TEST_REPORT.md`, `docs/SAMPLE_DB_AUDIT_SIMULATED.md` (new).
- `ADMIN_MANAGEMENT_GUIDE.txt` (new): self-service administrator management for the hospital. Covers changing the admin e-mail, granting/removing admin rights, manual SQL with safety steps, OTP login verification, backups and troubleshooting, with example commands and expected outputs.
- `tests/` (new): see `TEST_REPORT.md`.

---

## 3. Behaviour changes the client should know about

1. **Generic OTP response.** The page no longer says "User not found". It always says *"If the username and role match an account with a valid registered email address, a 6-digit code has been sent…"*. The real reason is in the server console.
2. **Placeholder addresses never receive mail.** By default this covers `hospital.com`, `email.com`, `example.*`, `test.com` and `*.example`. All seeded accounts in the existing database use such addresses, so they **cannot log in until real addresses are entered**. This is intentional: those mailboxes don't belong to the users.
3. **Doctor self-registration is refused** with a message to contact the administrator.
4. **Debug mode is off by default.** Set `FLASK_DEBUG=1` for development.
5. Existing users are signed out once after the upgrade, because the session key changed.

## 4. Administrator transfer design

The script `scripts/transfer_admin_email.py` works as follows:
- It requires `--authorized-by`.
- It checks that the target is an Administrator (default ID 1).
- The address is entered twice interactively, or read from an environment variable; it is never a CLI argument.
- It validates the address: syntax, not a placeholder, not the same as the current one, not used by another account.
- It **e-mails a one-off code to the new address** and requires it back. This guarantees the client receives admin OTPs, so the admin cannot be locked out.
- It needs a typed `TRANSFER` confirmation, then takes a backup.
- It updates only `users.email`, in one transaction, keeping the ID, username, role and relationships.
- It invalidates OTPs, revokes all admin sessions (`session_version + 1`) and writes an audit row.

**It has not been run against any real database.** The hospital runs it itself, following `ADMIN_MANAGEMENT_GUIDE.txt`.

## 5. Known limitations / not done

- **The production database (45 users) is not in the repository.** Everything was verified on isolated test databases, including a *simulated* 45-user DB built with the original schema and seed logic. The real audit must be run by the operator (`scripts/db_audit.py`).
- **Real SMTP delivery has not been verified.** There are no credentials, and the sandbox has no outbound SMTP. All OTP e-mail tests use mocked delivery or a mocked `smtplib`.
- The rate limiter is in-memory, which is fine for a single `python app.py` process. Multi-worker deployments need a shared store (Redis / Flask-Limiter). The per-account hourly cap also has a persistent DB backstop.
- Response timing still differs slightly between "e-mail sent" and "no such account" (an SMTP round-trip). Practical enumeration through the response body and status codes is prevented. During an SMTP outage, the 503 for real accounts reveals that they exist; this is the deliberate trade-off for not falsely claiming delivery.
- Login is OTP-only (as before). Passwords are collected at registration and now hashed, but no login step checks them. `verify_password()` is ready if a password factor is added later.
- The `/signup` "Username already exists" message inherently reveals that a username exists (standard signup UX).
- Other pre-existing endpoints outside the authentication scope (e.g. some doctor/admin APIs returning `str(e)`) were left unchanged to avoid unrelated behaviour changes.
