# TEST REPORT — C362 Medicore

**Date:** 2026-12-04  **Branch:** `arena/562085c1-medicore`  **Base commit:** `d8a45ee`

Every result below comes from commands that were actually run in the development sandbox. Nothing is extrapolated.

## Environment

| Item | Value |
|---|---|
| OS | Linux sandbox (the client target is Windows; see "Not verified") |
| Python | 3.11.2, venv with `requirements_updated.txt` pins (Flask 3.1.3, Werkzeug 3.1.8) plus pytest 9.2.0 |
| Node (frontend test only) | 22.22.3, jsdom 24 (installed outside the repo) |
| Databases | **Isolated temporary SQLite files per test.** The repository has no `hospital.db`, and the client's production database was **not available and was not touched**. |
| E-mail | **MOCKED** in every automated test (see the legend). No real e-mail was sent. |

### Delivery legend

- **MOCKED-APP**: `app.send_email` is replaced by an in-memory mailbox. The OTP is read from the captured message body.
- **MOCKED-SMTP**: `smtplib.SMTP` / `SMTP_SSL` are replaced by a fake server. This tests the real `utils/email_sender.send_email` code (TLS context, login, error handling, log sanitising) without a network.
- **REAL SMTP**: **not performed.** There are no credentials, and the sandbox only allows outbound traffic to GitHub/PyPI/npm hosts.

---

## 1. Reproduction on the ORIGINAL code (before any change)

This used an isolated copy of commit `d8a45ee` on a temp DB, with the Groq client stubbed so the app could import.

| Check | Original result |
|---|---|
| `GET /api/auth/send-otp` | 405 |
| `POST` `admin` / `Administrator` | 200 |
| `POST` `Admin` / `Administrator` | **404 "User not found."** |
| `POST` `" admin "` / `Administrator` | **404** |
| `POST` `admin` / `Admin` | **404** |
| Sign up via the UI with role **Doctor** (`doctorm`) | stored role = **Patient** |
| `POST` `doctorm` / `Doctor` | **404** |
| First seeded doctor e-mail | `dr..rajesh.kumar@hospital.com` |
| Admin password column | 8-character plaintext, not hashed |
| `import app` without `GROQ_API_KEY` | **crash** (`GroqError`) |

---

## 2. Automated backend tests: `python -m pytest -v`

**Result: 139 passed, 0 failed, 0 skipped** (22.0 s). One deprecation warning comes from the third-party `anyio` pytest plugin and is unrelated.

| File | Passed |
|---|---|
| `tests/test_auth_otp.py` | 58 |
| `tests/test_email.py` | 29 |
| `tests/test_admin_and_passwords.py` | 16 |
| `tests/test_modules.py` | 13 |
| `tests/test_database.py` | 12 |
| `tests/test_admin_management.py` | 11 |
| **Total** | **139** |

### Coverage of the required scenarios

| Required scenario | Test(s) | Delivery | Result |
|---|---|---|---|
| Patient login | `test_login_each_role[qa_patient-Patient-/dashboard]` | MOCKED-APP | PASS |
| Doctor login | `test_login_each_role[QA_Doctor-Doctor-/doctor-dashboard]` | MOCKED-APP | PASS |
| Administrator login | `test_login_each_role[qa_admin-Administrator-/admin-dashboard]` | MOCKED-APP | PASS |
| Lab login | `test_login_each_role[qa_lab-Lab-/lab-dashboard]` | MOCKED-APP | PASS |
| Upper/lower-case usernames | `test_username_case_insensitive` ×4 (`qa_doctor`, `QA_DOCTOR`, `Qa_DoCtOr`, `QA_Doctor`) | MOCKED-APP | PASS |
| Leading/trailing spaces | `test_username_whitespace_trimmed` ×4 (spaces, tab/newline, mixed case) | MOCKED-APP | PASS |
| Role spelling (`Admin`, `admin`, …) | `test_role_representation_normalised` ×5 | MOCKED-APP | PASS |
| Case-insensitive duplicate usernames are never guessed | `test_case_insensitive_duplicates_are_never_guessed` | MOCKED-APP | PASS |
| Incorrect role selection | `test_wrong_role_gets_generic_response_and_no_email`, `test_patient_otp_cannot_open_doctor_or_admin_session`, `test_doctorm_stored_as_patient_cannot_login_as_doctor` | MOCKED-APP | PASS |
| Invalid / unsupported role | `test_invalid_role_rejected` ×6 | — | PASS |
| Nonexistent username (no enumeration) | `test_nonexistent_user_indistinguishable` (same status and JSON as a real account) | MOCKED-APP | PASS |
| Invalid e-mail address | `test_invalid_email_account_gets_no_otp`, `test_placeholder_email_blocked_unless_configured`, `test_invalid_emails` ×12, `test_valid_emails` ×4, `test_invalid_recipient_never_contacts_server` | MOCKED-APP / MOCKED-SMTP | PASS |
| SMTP failure | `test_smtp_failure_reports_error_and_invalidates_otp` (503, `success:false`, OTP invalidated), `test_auth_failure_logged_without_secrets`, `test_network_failures_handled` ×3, `test_missing_credentials` | MOCKED-APP / MOCKED-SMTP | PASS |
| TLS verification and Gmail App Password handling | `test_starttls_with_verified_context_and_app_password_spaces_removed`, `test_ssl_port_465`, `test_config_read_at_call_time`, `test_config_check_detects_problems` | MOCKED-SMTP | PASS |
| Correct OTP / incorrect OTP | `test_correct_and_incorrect_otp`, `test_malformed_otp_rejected` ×5 | MOCKED-APP | PASS |
| Expired OTP | `test_expired_otp`, `test_expiry_timestamp_parsing_handles_legacy_formats` | MOCKED-APP | PASS |
| Reused OTP | `test_reused_otp_rejected` | MOCKED-APP | PASS |
| OTP resend | `test_resend_cooldown_and_old_code_invalidated`, `test_cooldown_applies_to_nonexistent_accounts_too` | MOCKED-APP | PASS |
| Rate limiting / brute force | `test_otp_invalidated_after_max_wrong_attempts`, `test_verify_rate_limit_per_identifier`, `test_send_rate_limit_per_ip`, `test_hourly_send_cap_per_account` (incl. the DB backstop after a limiter reset) | MOCKED-APP | PASS |
| OTP secrecy | `test_otp_stored_hashed_not_plaintext`, `test_otp_not_written_to_logs` | MOCKED-APP | PASS |
| Unauthorized role access | `test_role_based_access_control` ×3, `test_unauthenticated_redirects`, `test_patient_cannot_upload_lab_reports`, `test_patient_cannot_read_other_patients_report`, `test_non_admin_cannot_update_emails` | MOCKED-APP | PASS |
| Session security | `test_session_fixation_prevented`, `test_session_revoked_when_role_changes`, `test_email_change_revokes_target_sessions` | MOCKED-APP | PASS |
| Admin e-mail correction (doctors) | `test_admin_lists_and_fixes_doctor_email`, `test_admin_email_update_validation` ×4 (invalid / placeholder / duplicate / empty), `test_admin_api_cannot_change_admin_email`, `test_update_user_email_list_is_read_only_and_cli_update_works` | MOCKED-APP | PASS |
| Administrator e-mail transfer | `test_admin_transfer_functions` (admin-only target, validation, verification code to the new address, code expiry, ID preserved, OTPs invalidated, sessions revoked, audit row, admin can log in afterwards with the OTP going to the new address), `test_admin_transfer_cli_end_to_end` (real script in a subprocess, backup created), `test_admin_transfer_cli_refuses_non_admin_and_mismatch` | MOCKED-APP (code e-mail) | PASS |
| Self-service admin management (`ADMIN_MANAGEMENT_GUIDE.txt`) | `test_interactive_transfer_with_emailed_code_then_new_admin_otp_login` (full interactive transfer: code e-mailed only to the new address, ID kept, backup, audit, then admin OTP login reaches only the new address), `test_interactive_transfer_wrong_code_or_cancel_changes_nothing`, `test_transfer_refuses_bad_addresses_before_sending_anything` ×3, `test_grant_admin_requires_username_confirmation_and_valid_email`, `test_granted_admin_logs_in_and_revoked_admin_is_signed_out`, `test_last_usable_admin_cannot_be_removed`, `test_list_users_is_read_only`, `test_guide_manual_sql_blocks_work_with_the_app` (runs the SQL **extracted from the guide**: old admin session signed out, new address receives OTP, granted admin can log in, revoked admin signed out, integrity ok), `test_guide_contains_no_real_email_addresses` | MOCKED-APP | PASS |
| Password hashing | `test_hash_and_verify_helpers`, `test_signup_stores_hashed_password_and_normalises`, `test_admin_created_doctor_and_lab_hashed`, `test_new_database_seed_has_no_plaintext_or_malformed_emails` | — | PASS |
| Password migration | `test_password_migration`: dry run, then `--apply` on the simulated 45-user DB. All 45 hashed, each verifies against its original, no other column changed, passwords never printed, idempotent re-run. | — | PASS |
| Signup rules | `test_signup_rejects_doctor_role_ci_duplicates_and_bad_input` | — | PASS |
| Existing dashboards and modules | `test_pages_render` ×4 roles (all dashboards/pages → 200), `test_module_apis` ×4 roles (appointments, inventory, beds, diagnostics, leaves, online doctors → 200 JSON), `test_patient_books_and_cancels_appointment`, `test_doctor_leave_and_admin_approval`, `test_admin_inventory_and_beds`, `test_lab_uploads_report`, `test_logout` | MOCKED-APP | PASS |
| DB path independent of the working directory | `test_db_path_independent_of_working_directory` (run from `/`, a temp dir and the project root), `test_db_path_env_override_relative_to_project` | — | PASS |
| DB integrity before and after migration | `test_bootstrap_migration_is_non_destructive[False/True]`: original-schema DB and a "very old" DB without `user_otps`, `last_active`, `report_content` or `reminder_sent`. Every original row and value is identical, IDs are unchanged, there are 45 users, new columns exist, `integrity_check = ok`, `foreign_key_check` is unchanged, a backup is created and equals the original, and a second start applies nothing. Also `test_restore_rolls_back`, `test_migrate_db_script_dry_run_then_apply`, `test_ci_duplicate_usernames_block_unique_index_but_not_startup` | — | PASS |
| Audit report | `test_audit_report_on_simulated_45_user_db`: read-only (file hash unchanged), 45 = 45 MATCH, `doctorm` flagged "do not change automatically", `dr..rajesh.kumar@hospital.com` flagged malformed, 45 plaintext passwords counted, no password values in the report, `doctorm` still Patient. Also `test_set_user_role_script_for_confirmed_change`. | — | PASS |

### Test effectiveness check (mutation testing, run manually)

To confirm the tests detect regressions, I temporarily re-introduced each original defect, ran the relevant tests, and restored the code:

| Re-introduced defect | Tests that failed |
|---|---|
| Exact-match username lookup (original behaviour) | 4 tests in `test_auth_otp.py` (case variations) |
| OTP not invalidated after an SMTP failure | `test_smtp_failure_reports_error_and_invalidates_otp` |
| No role check at `/login` | `test_patient_otp_cannot_open_doctor_or_admin_session` |
| `starttls()` without a verified SSL context (original) | `test_starttls_with_verified_context_and_app_password_spaces_removed` |
| No wrong-attempt cap | `test_otp_invalidated_after_max_wrong_attempts` |
| No last-administrator guard in `set_user_role.py` | `test_last_usable_admin_cannot_be_removed` |
| Admin grant confirmed with `YES` instead of the username | `test_grant_admin_requires_username_confirmation_and_valid_email` |
| No e-mail check when granting Administrator | `test_grant_admin_requires_username_confirmation_and_valid_email` |
| Guide SQL without the `session_version` bump | `test_guide_manual_sql_blocks_work_with_the_app` |
| Guide SQL with a table-name typo | `test_guide_manual_sql_blocks_work_with_the_app` |

After restoring, the full suite passed again (139/139).

---

## 3. Frontend test: `tests/frontend/login_page.test.js`

This runs the **real `login.html` JavaScript** in jsdom against the **real Flask app**, served by `tests/frontend/serve_test_app.py` on a temp DB. E-mail is **MOCKED-APP**: the "sent" messages go to a local outbox file.

**Result: 8 passed, 0 failed**

| Test | Result |
|---|---|
| Requires a role before sending (no request made) | PASS |
| Requires a username (no request made) | PASS |
| Loading spinner; a triple-click sends **one** request; trimmed username; success styling; resend countdown; 6-digit validation; wrong code shows an error; correct code shows "Signing you in" and redirects | PASS |
| Resend is disabled during the cooldown, then sends a new code | PASS |
| SMTP failure is shown as an error, the OTP field stays hidden, and the button is re-enabled (never "sent") | PASS |
| Network failure handled | PASS |
| Unsupported role value rejected client-side | PASS |
| "Use a different account" resets the form | PASS |

The server log for this run confirmed the expected HTTP sequence (one `send-otp` 200, `/login` 401 then 200, `send-otp` 503 under simulated SMTP failure). Logged addresses were masked (`q***@m***.dev`).

---

## 4. Manual runtime checks

| Check | Result |
|---|---|
| `python /path/to/app.py` started from `/tmp` with `FLASK_DEBUG=1`, new temp DB | Server started. `GET /login` → 200. The DB was created at the configured path. APScheduler "Scheduler started" appeared **once** (the original started it twice under the reloader). |
| `POST /api/auth/send-otp` for the seeded `admin` on a brand-new DB | Generic 200. The console showed `[AUTH] OTP not sent for user_id=1: registered email is placeholder domain` (expected: the new seed uses `medicore.example`). |
| `scripts/db_audit.py`, `migrate_db.py`, `migrate_passwords.py` (dry runs), `update_user_email.py --list`, `check_email_config.py` against the simulated 45-user DB | All ran. The dry runs and `--list` left the DB file hash unchanged. `check_email_config.py` correctly reported `SENDER_EMAIL` / `SENDER_PASSWORD` not set. |
| `import app` without `GROQ_API_KEY` | Works (it crashed before). |

The simulated audit output is saved in `docs/SAMPLE_DB_AUDIT_SIMULATED.md`, clearly labelled as simulated.

---

## 5. Not verified / unresolved limitations

1. **Real SMTP delivery: NOT verified.** No Gmail App Password was available, and the sandbox blocks outbound SMTP. The client must run `python scripts\check_email_config.py --send` and do one real OTP login per role.
2. **Production database: NOT available.** The 45-user count, `doctorm`'s record and the real malformed e-mails were verified only on a **simulated** database rebuilt from the original code. Run `python scripts\db_audit.py --expected-users 45` on the real DB.
3. **Administrator transfer: NOT executed** on any real data, as required. The hospital performs it itself with `ADMIN_MANAGEMENT_GUIDE.txt`. The guide's expected outputs come from runs on a simulated copy, with addresses replaced by placeholders. The `sqlite3.exe` dot-commands (`.headers`, `.mode`, `.quit`) and DB Browser steps were not run, because those tools are unavailable here. The SQL statements themselves were executed by the tests with the same SQLite engine.
4. **Windows / PowerShell: not executed.** The commands in `howtorun.txt` were written for PowerShell but run here on Linux. All paths use `os.path`, so they are platform-independent.
5. **Visual browser rendering was not screenshotted.** The Tailwind CDN can't be reached from the sandbox. Template changes were limited to a few functional elements reusing existing classes, and the page's JavaScript behaviour was tested in jsdom.
6. The in-memory rate limiter is per process (see CHANGES.md §5).
