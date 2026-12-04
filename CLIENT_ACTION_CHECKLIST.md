# Client Action Checklist — C362 Medicore

Items that need **your decision, information, or authorisation**. The developer cannot (and must not) complete them on your behalf. Step-by-step commands are in `howtorun.txt` and, for administrator management, `ADMIN_MANAGEMENT_GUIDE.txt`.

## A. Before deployment

- [ ] **Back up the production database** (`database\hospital.db`). Make a manual copy *and* run `python scripts\db_backup.py backup --label before-upgrade`.
- [ ] **Run the read-only audit** on the real database: `python scripts\db_audit.py --expected-users 45`.
  - [ ] Confirm the reported user count. The client reported 45; the tool prints MATCH or MISMATCH.
  - [ ] Review the audit report (`reports\db_audit-*.md`) and keep it private, because it contains personal data.

## B. E-mail (OTP delivery) configuration

- [ ] Choose the mailbox that will **send** OTPs, for example a hospital Gmail or Google Workspace account.
- [ ] On that Google account, turn on **2-Step Verification**, then create an **App Password**.
- [ ] Put `SENDER_EMAIL` and `SENDER_PASSWORD` (the App Password) in `.env`. Do not send these values by chat or e-mail.
- [ ] Generate and set `FLASK_SECRET_KEY` in `.env`.
- [ ] Run `python scripts\check_email_config.py --send`. This sends one test message to the sender's own mailbox. Confirm it arrives (also check spam).
- [ ] *(Optional)* Review `PLACEHOLDER_EMAIL_DOMAINS`. By default the app never sends codes to `hospital.com`, `email.com`, `example.*` or `test.com`. **If your real staff domain is one of these, tell us before go-live.**

## C. Doctor and staff e-mail corrections

The audit lists every account with a missing, malformed, or placeholder address. Examples: `dr..rajesh.kumar@hospital.com` (malformed: two dots in a row), `lab@hospital.com`, and patient seed addresses at `@email.com`. **Until these are fixed, those accounts cannot log in**, because OTPs are only sent to valid, non-placeholder addresses.

- [ ] For each listed doctor, lab user, or patient, collect a **real address confirmed by that person**.
- [ ] Enter it from Admin dashboard → **Accounts Needing Email Correction** → *Update*, or with `python scripts\update_user_email.py --user-id N`.
- [ ] Do **not** guess addresses or invent new ones from people's names.

## D. Role confirmations (nothing is changed automatically)

- [ ] **`doctorm`**: stored as **Patient**. The original Sign Up page offered a "Doctor" option, but the backend silently saved every sign-up as Patient. That is the most likely reason this person got "User not found" when using the Doctor card. Please confirm one of these:
  - [ ] This person is a real doctor at the hospital → we run `scripts\set_user_role.py` with the department, specialisation and licence number you provide. Their existing patient record is kept.
  - [ ] This person is a patient → no change. They log in with the **Patient** card.
- [ ] Confirm every other row in section 2 ("Role consistency") of the audit report.
- [ ] Note: doctors can no longer self-register. The administrator creates doctor accounts (Admin dashboard → **+ Add Doctor**).

## E. Administrator handover (self-service)

The built-in administrator (user ID 1, `admin`) currently receives OTPs at Manish's company address. Your own staff can change this at any time with `ADMIN_MANAGEMENT_GUIDE.txt`. No developer involvement is needed, and you don't need to share the new address with anyone.

- [ ] Set up e-mail sending first (section B). The transfer e-mails a confirmation code to the new address.
- [ ] Follow **Part 2** of the guide: `python scripts\transfer_admin_email.py --authorized-by "<your name> - <reason> - <date>"`.
- [ ] Verify the new administrator's OTP login (**Part 5**).
- [ ] Confirm that the previous address no longer receives admin codes. Earlier admin sessions are signed out automatically.
- [ ] *(Optional)* Give additional staff their own administrator login (**Part 3**). Remove admin rights when they are no longer needed (**Part 4**).

## F. Passwords

- [ ] Approve running `python scripts\migrate_passwords.py --apply`. It replaces plaintext passwords with secure hashes and leaves accounts and IDs unchanged.
- [ ] After checking that everything works, **securely delete the pre-migration backup**. It still contains the old plaintext passwords.
- [ ] **Recommended:** the old passwords were stored in plaintext and were also hardcoded in the original seed script (`admin123`, `doctor123`, `patient123`, `lab123`). Treat them as exposed:
  - [ ] Ask users not to reuse those passwords anywhere else.
  - [ ] If password-based features are added later, require every user to set a new password first.
  - Note: the current login is OTP-only, so the old passwords alone do not let anyone log in.
- [ ] The session-signing key was also hardcoded in the original source code. It is now read from `FLASK_SECRET_KEY`. Make sure that value is set, and kept secret.

## G. Go-live verification (please test with real accounts)

- [ ] Patient, Doctor, Admin and Lab users can each log in with their own card.
- [ ] A wrong role card or an unknown username does **not** log anyone in.
- [ ] Turning off Wi-Fi or entering a wrong SMTP password shows an error on the login page, never "sent".
- [ ] Appointments, inventory, beds, diagnostics, leave requests and the dashboards still behave as before.
