# Demo Video Script — C362 Medicore Fixes

**Target length:** about 15 minutes. You can record it as one video or as short clips, one per scene.
**Format of each scene:** 🖥️ **SHOW** (what is on screen) · 🖱️ **DO** (your actions) · 🎙️ **SAY** (what to speak).

Every command and result in this script was tested on a demo database. If you follow the preparation steps, what appears on your screen will match.

---

## PART A — Preparation (off camera, about 20 minutes)

### A1. Golden rules for the recording

| ✅ Do | ❌ Never |
|---|---|
| Use a **separate demo database** (`database\demo.db`) | Run the live demo on the client's real `hospital.db` |
| Use **your own Gmail inbox** for all demo logins | Send codes to doctors, patients, or Manish |
| Keep `.env` closed | Show `.env`, the App Password, or `FLASK_SECRET_KEY` on screen |
| Show summaries and counts from the real DB | Scroll through real patient names or e-mails |
| Say "email is mocked in the automated tests" | Claim the tests sent real e-mails |

### A2. Gmail trick: one inbox for all four roles

Gmail delivers `yourname+anything@gmail.com` to `yourname@gmail.com`, so you can give each demo account its own address and still read every code in a single inbox:

| Demo account | Role | Address to give it |
|---|---|---|
| `dr.rajesh1` | Doctor | `yourname+doctor@gmail.com` |
| `lab_tech` | Lab | `yourname+lab@gmail.com` |
| `patient1` | Patient | `yourname+patient@gmail.com` |
| `admin` | Administrator | set **on camera** in Scene 6 → `yourname+admin@gmail.com` |

(Replace `yourname@gmail.com` with your own address. Use an address that is not the sender mailbox in `.env`, so the e-mails look realistic.)

### A3. One-time setup commands (PowerShell, project folder)

```powershell
cd "C:\path\to\medicore"
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt          # app + pytest

# 1) e-mail must really work (your Gmail + App Password are already in .env)
python scripts\check_email_config.py --send   # expect: RESULT: SUCCESS

# 2) create the DEMO database (the real hospital.db is not touched)
$env:MEDICORE_DB_PATH = "database\demo.db"
python -c "from database import db_setup; db_setup.bootstrap_database()"

# 3) give three demo accounts your plus-addresses (type the address twice when asked)
python scripts\update_user_email.py --db database\demo.db --user-id 3  --yes   # dr.rajesh1 -> yourname+doctor@gmail.com
python scripts\update_user_email.py --db database\demo.db --user-id 2  --yes   # lab_tech   -> yourname+lab@gmail.com
python scripts\update_user_email.py --db database\demo.db --user-id 23 --yes   # patient1   -> yourname+patient@gmail.com

# 4) check
python scripts\list_users.py --db database\demo.db --search yourname
```

Leave the `admin` e-mail as it is. You will change it on camera.

**Copy of the real database for the read-only scenes** (only if you have the client's `hospital.db`):
```powershell
Copy-Item database\hospital.db "$env:TEMP\medicore-copy.db"
```

### A4. Screen layout before pressing Record

- **PowerShell window 1 — "Server":**
  ```powershell
  $env:MEDICORE_DB_PATH = "database\demo.db"; python app.py
  ```
  Keep it visible. Its log lines prove what happens behind the scenes.
- **PowerShell window 2 — "Commands":** project folder, venv activated. Font size 16 or larger (right-click the title bar → Properties → Font).
- **Browser tab 1:** `http://127.0.0.1:5000/login`
- **Browser tab 2:** your Gmail inbox. Turn **off** the inbox preview of other mail if it is private.
- **VS Code / Notepad:** `CHANGES.md` and `ADMIN_MANAGEMENT_GUIDE.txt` open.
- Turn off Windows notifications (Focus Assist). Close WhatsApp and Slack.
- Recorder: OBS Studio, or Windows `Win + Alt + R` (Xbox Game Bar), or Loom.

---

## PART B — The video, scene by scene

### Scene 0 — Introduction (≈ 30 s)
🖥️ **SHOW** Login page of the app.
🎙️ **SAY**
> "Hello, this video shows the fixes done in C362 Medicore. I'll show the login and OTP problem being fixed for all four roles. Then the security improvements, the database checks, and how you can change the administrator e-mail yourselves. Finally, the automated tests. The design and all existing modules are unchanged. Everything was fixed inside the existing project."

---

### Scene 1 — What was wrong (≈ 1 min)
🖥️ **SHOW** `CHANGES.md` → section **"1. Root-cause analysis"** table.
🖱️ **DO** Scroll slowly through the first three rows.
🎙️ **SAY**
> "First, the root cause. The Send OTP request was reaching the server — the 404 was the application's own 'User not found' message. The lookup required the username and role to match exactly. So 'Admin' with a capital A, or a username with an extra space, failed.
>
> Second, the 'doctorm' case. The old sign-up page showed a Doctor option, but the backend silently saved every new account as Patient. So that user is stored as a Patient, and the Doctor login could never find him.
>
> Third, doctor e-mails like 'dr..rajesh.kumar' — with two dots — came from a bug in the sample-data code. Those addresses are invalid and cannot receive e-mail."

---

### Scene 2 — Login works for all roles, any capitalisation (≈ 3 min)

**2a. Doctor, with messy input**
🖱️ **DO** Click the **Doctor** card → type `  DR.Rajesh1  ` (spaces before and after, mixed case) → **Send OTP**.
🖥️ **SHOW** Spinner on the button → green message → OTP box appears → "Resend OTP" countdown.
🎙️ **SAY**
> "I'm logging in as a doctor. I'll deliberately type the username in mixed capitals with spaces around it — exactly what used to give 'User not found'. Notice the loading spinner, and the button cannot be clicked twice."

🖱️ **DO** Switch to Gmail → open **"Your MediCore AI Login OTP"** → read the 6-digit code → back to the app, type it → **Verify**.
🎙️ **SAY**
> "The code arrived in the inbox through real Gmail SMTP. It is valid for ten minutes and can be used only once." *(after verify)* "And we're on the Doctor dashboard."

🖱️ **DO** Point at the **Server** window.
🎙️ **SAY**
> "In the server log you can see 'OTP emailed' and 'Login successful'. The e-mail address is masked and the code itself is never written to the log."

🖱️ **DO** Logout.

**2b. Lab and Patient (faster)**
🖱️ **DO** Lab card → `LAB_TECH` → code → Lab dashboard → logout. Patient card → `Patient1` → code → Patient dashboard → logout.
🎙️ **SAY**
> "Same for the Lab role, in capitals… and the Patient role. All four dashboards open normally — I'll show the Administrator after changing its e-mail, later in the video."

---

### Scene 3 — Security behaviour (≈ 2.5 min)

**3a. Wrong role card**
🖱️ **DO** Click **Doctor** card → type `patient1` → **Send OTP**. Show Gmail: **no new e-mail**. Point at the server log line `OTP requested for unknown identifier/role … no email sent`.
🎙️ **SAY**
> "Now a patient tries the Doctor card. The page shows the same neutral message as always, but no e-mail is sent and nobody can log in with the wrong role. We deliberately don't say 'user not found', so an outsider cannot discover which usernames exist. The real reason is in the server log for the administrator."

**3b. Wrong code**
> ⏱️ Tip: an account can get a new code only once every 60 seconds. If you see "Please wait N seconds…", just wait a moment, or pause the recording and cut the wait later.

🖱️ **DO** Patient card → `patient1` → Send OTP → type `111111` → Verify.
🖥️ **SHOW** Red message *"Invalid or expired code…"*.
🎙️ **SAY**
> "A wrong code is rejected. After five wrong attempts the code is cancelled completely, which stops guessing attacks. There are also limits per account and per network address."

**3c. Resend cooldown**
🖱️ **DO** Point at the greyed **"Resend OTP in 5xs"** countdown button. Wait until it becomes active → click it → show the new e-mail.
🎙️ **SAY**
> "Resend is available after 60 seconds. When a new code is sent, the previous code stops working."

**3d. Code reuse (optional)**
🖱️ **DO** Log in with the new code → logout → go back, try the same code again → rejected.
🎙️ **SAY**
> "And a code that was already used cannot be used a second time."

---

### Scene 4 — Doctor self-signup (≈ 45 s)
🖱️ **DO** Open `/signup` → click the **Doctor** card.
🖥️ **SHOW** The notice: *"Doctor accounts are created by the hospital administrator…"*
🎙️ **SAY**
> "This is what caused the 'doctorm' problem. Now, when someone selects Doctor on the sign-up page, they're told clearly that doctor accounts are created by the administrator. If the form is submitted anyway, the server refuses instead of silently creating a patient. We have **not** changed doctorm's role automatically. That needs your confirmation, and it's in the client checklist."

---

### Scene 5 — E-mail failure is reported honestly (optional, ≈ 1 min)
🖱️ **DO (off camera)** In `.env`, change one letter of `SENDER_PASSWORD` → restart the server.
🖱️ **DO (on camera)** Patient card → `patient1` → Send OTP.
🖥️ **SHOW** Red message *"We could not send the verification code right now…"*. Server log: `[EMAIL ERROR] SMTPAuthenticationError: …` (no password shown).
🎙️ **SAY**
> "If e-mail sending fails — for example a wrong App Password — the page now shows an error instead of claiming the code was sent. The log shows the exact reason, without revealing any password or code. The unsent code is cancelled."

🖱️ **DO (off camera)** Fix `.env` again → restart the server. **Do not show `.env`.**

---

### Scene 6 — Administrator e-mail handover by the hospital itself (≈ 2.5 min)
🖥️ **SHOW** `ADMIN_MANAGEMENT_GUIDE.txt` → table of contents (Parts 1–8).
🎙️ **SAY**
> "The administrator account currently receives codes at Manish's address. You can hand it over yourselves at any time, using this guide. No developer is needed and no code changes. I'll do it on the demo database now."

🖱️ **DO** In the **Commands** window:
```powershell
python scripts\list_users.py --db database\demo.db --role Administrator
python scripts\transfer_admin_email.py --db database\demo.db --authorized-by "Demo - admin handover - <today's date>"
```
- Type `yourname+admin@gmail.com` twice.
- Open Gmail → e-mail **"MediCore AI - confirm administrator e-mail transfer"** → type the code.
- Type `TRANSFER`.

🖥️ **SHOW** Output: `Address verified.` … `Backup created` … `user id preserved : 1` … `sessions revoked : yes`.
🎙️ **SAY**
> "The script shows which account it will change, asks for the new address twice, and e-mails a confirmation code to the **new** address. That proves the new owner really receives mail before anything changes, so you can never lock yourselves out. It takes a backup automatically, keeps the same user ID and all records, cancels old codes, and signs out every existing admin session. The change is recorded in an audit log."

🖱️ **DO** Browser → **Admin** card → `admin` → code arrives at `+admin` → Admin dashboard opens.
🎙️ **SAY**
> "Now the admin login code goes to the new address, and the Admin dashboard opens. The previous address no longer receives anything for this account."

**Optional, 30 s — add a second admin safely**
```powershell
python scripts\set_user_role.py --db database\demo.db --user-id 1 --role Patient --authorized-by "demo"
```
🖥️ **SHOW** `ERROR: Refusing to remove the last administrator…`
🎙️ **SAY**
> "The tools also protect you from mistakes. For example, you cannot remove the last administrator, and you cannot make someone admin if their e-mail can't receive codes. All of this is in the guide, with example outputs."

---

### Scene 7 — Fix invalid staff e-mails from the dashboard (≈ 1 min)
🖥️ **SHOW** Admin dashboard → scroll to the **"Accounts Needing Email Correction"** card.
🎙️ **SAY**
> "The admin dashboard now lists every account whose e-mail is malformed or a placeholder — like the 'dr..rajesh.kumar' addresses. Those users can't receive codes until a real address is entered."

🖱️ **DO** Click **Update** on one demo doctor (e.g. `dr.priya2`) → enter `yourname+priya@gmail.com` in both pop-ups → click OK on the "Email updated" message → the row disappears from the list.
🎙️ **SAY**
> "The administrator enters the address confirmed by the doctor. The system checks the format and duplicates, and updates the doctor profile too. Please only enter addresses the person has confirmed — we never guess or invent e-mails."

---

### Scene 8 — Database checks on the real data (read-only) (≈ 1.5 min)
*Skip this scene if you don't have the client's `hospital.db`. Instead, show `docs\SAMPLE_DB_AUDIT_SIMULATED.md` and say it is a simulated sample.*

🖱️ **DO**
```powershell
python scripts\db_audit.py --db "$env:TEMP\medicore-copy.db" --expected-users 45
```
🖥️ **SHOW** Terminal summary only: `users: 45`, `expected_users_match: True`, `role_findings`, `malformed_emails`, `plaintext_passwords`, `integrity: ok`. *Do not open the report file on camera — it contains personal data.*
🎙️ **SAY**
> "This audit is read-only — it never changes the database. It confirms the user count, flags role inconsistencies like doctorm for your confirmation, lists invalid e-mails, counts passwords still stored in plain text, and runs an integrity check. The full report is saved privately in the reports folder for you to review."

🖱️ **DO** Password hashing, on the **copy**:
```powershell
python scripts\migrate_passwords.py --db "$env:TEMP\medicore-copy.db"           # dry run
python scripts\migrate_passwords.py --db "$env:TEMP\medicore-copy.db" --apply
python scripts\migrate_passwords.py --db "$env:TEMP\medicore-copy.db"           # check again
```
🖥️ **SHOW** `plaintext: 45` → `Backup created…` → `already hashed: 45 | plaintext: 0`.
🎙️ **SAY**
> "Passwords were stored in plain text. This migration converts them into secure hashes, after taking a backup. New accounts are always hashed now. I ran it on a copy; on your server you run the same command once. The steps are in howtorun.txt."

🖱️ **DO (after recording)** `Remove-Item "$env:TEMP\medicore-copy.db*"`; also delete its `backups` folder in `%TEMP%`.

---

### Scene 9 — Automated tests (≈ 1 min)
🖱️ **DO**
```powershell
python -m pytest -v
```
🖥️ **SHOW** The test names scrolling, then **`139 passed`**.
🎙️ **SAY**
> "Finally, the automated test suite: 139 tests covering:
> - login for all four roles, capital letters and spaces, wrong roles and unknown users;
> - wrong, expired and reused codes, resend and rate limits;
> - e-mail failures, the admin e-mail change, password hashing, database migrations;
> - all the existing dashboards and modules.
>
> The tests use a temporary database and simulated e-mail, so they never touch real data or send real mail. Real e-mail delivery is what you just saw live in this video."

---

### Scene 10 — Documents and closing (≈ 45 s)
🖥️ **SHOW** File explorer with: `howtorun.txt`, `ADMIN_MANAGEMENT_GUIDE.txt`, `CLIENT_ACTION_CHECKLIST.md`, `CHANGES.md`, `TEST_REPORT.md`, `.env.example`.
🎙️ **SAY**
> "Everything is documented:
> - **howtorun.txt** has the Windows setup steps;
> - **ADMIN_MANAGEMENT_GUIDE** covers administrator changes;
> - **CHANGES** lists every change;
> - **TEST_REPORT** has the actual test results;
> - **.env.example** shows the settings.
>
> The **Client Action Checklist** lists the items that need your input:
> - setting up the sending Gmail with an App Password;
> - confirming doctorm's role;
> - providing real e-mail addresses for the doctors;
> - running the password migration on your server.
>
> Thank you — I'm happy to help with any of these steps."

---

## PART C — After recording

1. Stop the server (Ctrl+C).
2. Delete the demo data:
   ```powershell
   Remove-Item database\demo.db
   Remove-Item database\backups\demo-*.db
   Remove-Item Env:MEDICORE_DB_PATH
   ```
3. Watch the video once before sending it. Pause on every frame that shows a terminal or inbox, and check that no password, `.env` content, or real patient data is visible. Blur anything that is.

## PART D — If something goes wrong while recording

| Problem | Fix |
|---|---|
| No code arrives | Look at the Server window. `OTP requested for unknown identifier/role` means the wrong card or username. Also check the Gmail spam/Promotions tab. |
| "Please wait N seconds…" | Resend cooldown (60 s). Wait, or cut the clip. |
| "Too many codes requested" | Limit of 5 codes per account per hour (also stored in the database, so restarting does not reset it). Use another demo account, e.g. `patient2` (give it a `+patient2` address with `update_user_email.py`), or wait. |
| `RESULT: FAILED (SMTPAuthenticationError)` | `SENDER_PASSWORD` must be a Gmail **App Password** with 2-Step Verification on. |
| Admin login code goes to the old address | The transfer in Scene 6 was run without `--db database\demo.db`, or the server window doesn't have `MEDICORE_DB_PATH` set. |
| Scene 8 shows "database not found" | The copy wasn't made. Run the `Copy-Item` line from A3. |
