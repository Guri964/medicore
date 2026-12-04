# Demo Video Script: C362 Medicore (shown entirely in the browser)

**Length:** about 12–15 minutes. Record it as one video, or as short clips (one per scene).
**What's on screen:** only the website and your Gmail inbox. No documents, no code.

Each scene has three parts:
- 🖱️ **DO**: what you click or type
- 👀 **VIEWER SEES**: what appears on screen
- 🎙️ **SAY**: what you speak

Every message quoted below is the exact text the app shows. All of it was checked on the demo database before writing this script.

---

## PART A: Preparation (off camera, about 15 minutes)

### A1. Rules
- **Record on a separate demo database**, never on the client's real `hospital.db`.
- **All login codes go to your own inbox.** Never send codes to doctors, patients or Manish.
- **Never show** the `.env` file, the App Password, or the PowerShell window.

### A2. Create the demo database (one command)
Open PowerShell in the project folder:
```powershell
cd "C:\path\to\medicore"
.\.venv\Scripts\Activate.ps1
python scripts\check_email_config.py --send        # must say: RESULT: SUCCESS
python scripts\prepare_demo_db.py                   # type YOUR e-mail address when asked
```
It prints the demo accounts. Every code goes to your inbox through "plus" addresses: Gmail delivers `you+doctor@gmail.com` to `you@gmail.com`.

| Username | Role | Receives code at | Used in |
|---|---|---|---|
| `dr.rajesh1` | Doctor | you+doctor@… | Scene 1 |
| `lab_tech` | Lab | you+lab@… | Scenes 2, 4, 10 |
| `patient1` | Patient | you+patient@… | Scenes 2, 3, 4, 9, 10 |
| `admin` | Administrator | you+admin@… | Scenes 2, 6, 7 |
| `doctorm` | **Patient** (copy of the client's case) | you+doctorm@… | Scene 5 |
| `dr.priya2` | Doctor with the **broken e-mail** `dr..priya.sharma@hospital.com` | nothing until fixed | Scene 6 |

If you want to record again from the start: `python scripts\prepare_demo_db.py --force`

### A3. Start the app on the demo database
```powershell
$env:MEDICORE_DB_PATH = "database\demo.db"; python app.py
```
Minimise this window. It must keep running.

### A4. Browser setup
- **Window 1 (normal):** tab 1 `http://127.0.0.1:5000/login`, tab 2 your Gmail inbox.
- **Window 2 (Incognito, Ctrl+Shift+N):** used when two people must be logged in at once (Scene 6).
- Zoom the browser to 110–125% (Ctrl +). Hide the bookmarks bar (Ctrl+Shift+B).
- Turn off Windows notifications (Focus Assist). Close WhatsApp and Slack.
- In Gmail, search `MediCore` so only demo e-mails are visible.
- Recorder: OBS Studio, Loom, or Windows `Win + Alt + R`.

> ⏱️ **60-second rule:** each account can request a new code only once every 60 seconds. If the page says *"Please wait N seconds before requesting another code."*, wait, or pause the recording and cut the wait later.

---

## PART B: The video

### Scene 0: Introduction (≈ 30 s)
👀 **VIEWER SEES** The login page.
🎙️ **SAY**
> "Hello. In this video I'll show you, directly in the application, the fixes we made in C362 Medicore. We'll cover the OTP login for all four roles, the security improvements, the doctor e-mail correction, the 'doctorm' account, and sign-up. Then I'll show that all existing modules still work. The design is the same as before; we fixed the existing project without rebuilding it."

---

### Scene 1: The OTP "User not found" problem is fixed (≈ 2 min)
🖱️ **DO** Click the **Doctor** card. In the username box type `  DR.Rajesh1  ` (spaces before and after, mixed capitals). Click **Send OTP** quickly two or three times.

👀 **VIEWER SEES**
- The button shows a spinner and only one request is made.
- Green message: *"If the username and role match an account with a valid registered email address, a 6-digit code has been sent to it. The code expires in 10 minutes."*
- The OTP box appears, with **"Resend OTP in 60s"** counting down.

🎙️ **SAY**
> "Before the fix, Send OTP returned 'User not found' whenever the username wasn't typed exactly as stored: a capital letter, or a space at the start or end. I'm typing it with mixed capitals and spaces on purpose. Notice the loading spinner, and even if I click several times, only one code is sent."

🖱️ **DO** Switch to the Gmail tab and open **"Your MediCore AI Login OTP"**. Go back and type the 6 digits. Click **Verify**.

👀 **VIEWER SEES** *"Verified. Signing you in..."*, then the **Doctor dashboard**.

🎙️ **SAY**
> "The code arrives by real e-mail. It is valid for 10 minutes and works only once. And we're in the Doctor dashboard."

🖱️ **DO** Click **Logout**.

---

### Scene 2: Every role logs in (≈ 2 min)
🖱️ **DO** Repeat the login three times, faster:
1. **Lab** card, username `LAB_TECH`, then the Lab dashboard. Logout.
2. **Patient** card, username `Patient1`, then the Patient dashboard. Logout.
3. **Admin** card, username `ADMIN`, then the Admin dashboard. *Stay logged in.*

🎙️ **SAY**
> "The same works for the Lab role in capital letters… the Patient role… and the Administrator. All four roles now log in correctly, however the username is typed."

🖱️ **DO** Click **Logout**.

---

### Scene 3: Clear messages on the login page (≈ 2 min)
🖱️ **DO** and 👀 **VIEWER SEES**, one step at a time:

| You do | Message on screen |
|---|---|
| Click **Send OTP** with no card selected | *"Please select a role (Patient/Doctor/Admin/Lab)"* |
| Select **Patient**, leave the username empty, click **Send OTP** | *"Please enter your username."* |
| Type `patient1`, click **Send OTP**, then type `12ab` in the code box and click **Verify** | *"Please enter the 6-digit code from your email."* |
| Type `111111` and click **Verify** | *"Invalid or expired code. Please check the code or request a new one."* |
| Point at the greyed **Resend OTP in …s** link. When it turns active, click it | New code in Gmail; the countdown restarts |
| Log in with the **new** code, then Logout | Patient dashboard |

🎙️ **SAY**
> "The login page now explains every problem clearly: no role selected, empty username, a code that isn't six digits, or a wrong code. After five wrong codes, the code is cancelled to stop guessing. Resend becomes available after 60 seconds, and a new code cancels the old one."

---

### Scene 4: Wrong role and unauthorised access are blocked (≈ 1.5 min)
🖱️ **DO** Click the **Doctor** card, type `patient1`, click **Send OTP**. Show Gmail: **no new e-mail arrives**.
🎙️ **SAY**
> "Here a patient tries to log in with the Doctor card. The page shows the same neutral message, but no code is sent. Nobody can enter with the wrong role. We deliberately don't say 'user not found', so outsiders can't find out which usernames exist."

🖱️ **DO** Click **Use a different account**. Log in as **Lab** `lab_tech`. In the address bar, change the URL to `http://127.0.0.1:5000/admin-dashboard` and press Enter.
👀 **VIEWER SEES** `{"message":"Access denied","success":false}`
🎙️ **SAY**
> "Even if a logged-in lab user (or any non-admin) types the admin address directly, access is denied."

🖱️ **DO** Logout. Type `http://127.0.0.1:5000/doctor-dashboard` in the address bar.
👀 **VIEWER SEES** You are sent back to the login page.
🎙️ **SAY**
> "And when nobody is logged in, every dashboard sends you back to the login page."

---

### Scene 5: The "doctorm" account (≈ 2 min)
🖱️ **DO** Click the **Doctor** card, type `doctorm`, click **Send OTP**. Show Gmail: no e-mail.
🎙️ **SAY**
> "This is the 'doctorm' case you reported. With the Doctor card, no code arrives."

🖱️ **DO** Click **Use a different account**, then the **Patient** card, then `doctorm`, then Send OTP. Use the code from Gmail. The **Patient dashboard** opens. Logout.
🎙️ **SAY**
> "With the Patient card it works. The account is stored as a Patient. The cause was in the old sign-up page: it offered a Doctor option, but silently saved every new account as a Patient. We have *not* changed this account's role automatically. That needs your confirmation first, and then it's a single command."

🖱️ **DO** Open `http://127.0.0.1:5000/signup` and click the **Doctor** card.
👀 **VIEWER SEES** Red notice: *"Doctor accounts are created by the hospital administrator. Please ask your administrator to create your account, or choose Patient to register as a patient."*
🎙️ **SAY**
> "Now the sign-up page tells doctors clearly that their account is created by the administrator. This can't happen again. I'll show the administrator creating a doctor in a moment."

---

### Scene 6: Fixing invalid doctor e-mails from the admin dashboard (≈ 3 min)
🖱️ **DO** Go to `/login`. Click the **Doctor** card, type `dr.priya2`, click **Send OTP**. Show Gmail: nothing arrives.
🎙️ **SAY**
> "Dr. Priya's account has the broken address 'dr..priya.sharma@hospital.com', with two dots. Addresses like that can't receive e-mail, so she can't log in."

🖱️ **DO** Click **Use a different account**. Log in as **Admin** `admin` and scroll to the card **"Accounts Needing Email Correction"**.
👀 **VIEWER SEES** A table with a count badge. Find **Dr. Priya Sharma (dr.priya2)** and the issue text *"malformed (consecutive dots in local part)"*.
🎙️ **SAY**
> "The admin dashboard now lists every account whose e-mail is broken or a dummy address, with the reason."

🖱️ **DO** Click **Update** next to Dr. Priya Sharma and try these addresses. Each one is entered twice in the pop-ups:

| Type | Alert shown |
|---|---|
| `priya..sharma@gmail.com` | *"Error: Invalid email address: consecutive dots in local part"* |
| `priya@hospital.com` | *"Error: Placeholder/reserved email domains cannot receive login codes; please provide a real address"* |
| your **+doctor** address (already used by Dr. Rajesh) | *"Error: Another account already uses this email address"* |
| your **+priya** address, e.g. `you+priya@gmail.com` | *"Email address updated. The user must sign in again."* The row disappears and the counter goes down by one. |

🎙️ **SAY**
> "The system rejects invalid addresses, dummy domains and addresses that belong to someone else. The administrator should enter only the address the doctor has confirmed; we never guess or invent e-mails. Now the correct address is saved."

🖱️ **DO** In the **Incognito window**, open `/login`. Click the **Doctor** card, type `dr.priya2`, click **Send OTP**, enter the code from Gmail, and the Doctor dashboard opens.
🎙️ **SAY**
> "And now Dr. Priya receives her code and can log in."

> ⏱️ If you see *"Please wait N seconds…"*, it's the 60-second rule from her first attempt. Just wait.

---

### Scene 7: The administrator creates a doctor account (≈ 1.5 min)
🖱️ **DO** Back in the normal window (Admin), click **+ Add Doctor**. Fill in:
- Full Name: `Dr. Demo Mehta`
- Department and Specialization: `Cardiology`
- Username: `dr.mehta`
- Password: `Demo@1234`
- License: `IMC-0001`
- Email: first `mehta..demo@gmail.com`, then click **Create Account**.

👀 **VIEWER SEES** *"Error: Invalid email address: consecutive dots in local part"*

🖱️ **DO** Change the e-mail to your **+mehta** address and click **Create Account**.
👀 **VIEWER SEES** *"Doctor Created Successfully"*

🖱️ **DO** In the Incognito window, click **Logout**. Then click the **Doctor** card, type `Dr.Mehta`, Send OTP, enter the code, and the Doctor dashboard opens.

🎙️ **SAY**
> "This is the correct way to add doctors. The administrator creates the account with a valid e-mail. Passwords are now stored securely encrypted, never as plain text. The new doctor logs in straight away with the Doctor card."

---

### Scene 8: Patient sign-up with proper validation (≈ 1.5 min)
🖱️ **DO** Open `/signup` and click **Patient**. Fill in: name `Riya Demo`, username `riya_demo`, contact `9876543210`, password and confirm password `Demo@1234`. Try these e-mails/usernames and click **Create Account** after each:

| Change | Message |
|---|---|
| E-mail `riya..demo@gmail.com` | *"Please enter a valid email address"* |
| E-mail `riya@email.com` | *"Please use a real email address you can access - login codes are sent there."* |
| Username `PATIENT1` (exists as patient1) | *"Username already exists"* |
| Username `riya_demo`, e-mail your **+riya** address | *"Account created successfully! Redirecting to login..."* |

🖱️ **DO** On the login page: click **Patient**, type ` Riya_Demo `, enter the code, and the Patient dashboard opens.

🎙️ **SAY**
> "Sign-up now checks the e-mail properly, rejects dummy addresses, and treats usernames case-insensitively, so 'PATIENT1' and 'patient1' can't both exist. The new patient logs in immediately."

---

### Scene 9: Errors are reported honestly (≈ 1 min)
🖱️ **DO** Logout. On the login page, select **Patient** and type `patient1`. *Now (off camera) stop the server: click the PowerShell window and press Ctrl+C.* Back in the browser, click **Send OTP**.
👀 **VIEWER SEES** *"Network error. Please try again."* The button becomes clickable again.
🎙️ **SAY**
> "If the server or the internet connection is down, the page now shows an error. Before, failures could look like success. The same applies to e-mail problems: if the code can't be sent, the page says *'We could not send the verification code right now'* instead of pretending it was sent."

🖱️ **DO (off camera)** Start the server again with the A3 command.

---

### Scene 10: Existing modules still work (≈ 1.5 min)
🖱️ **DO** Quick tour:
- **Patient** `patient1`: book an appointment, and it appears in the list.
- **Doctor** `dr.rajesh1`: the dashboard with appointments.
- **Lab** `lab_tech`: the test list.
- **Admin**: inventory, beds, leave requests.

🎙️ **SAY**
> "All the existing features (appointments, the doctor and lab modules, inventory, beds and leave approvals) work as before. We fixed the problems without removing or redesigning anything."

---

### Scene 11: Closing (≈ 45 s)
👀 **VIEWER SEES** The Admin dashboard or the login page.
🎙️ **SAY**
> "To summarise:
> - Login works for all roles.
> - Codes are secure, with expiry, single use and attempt limits.
> - Broken doctor e-mails can be fixed from the admin dashboard.
> - Sign-up is validated.
> - Every error is shown clearly.
>
> You can also hand over the administrator e-mail yourselves at any time, using the step-by-step administrator guide included with the project. The remaining items for you are:
> - setting up the hospital's sending Gmail;
> - confirming doctorm's role;
> - collecting real e-mail addresses for the doctors.
>
> Thank you!"

---

## PART C: After recording
1. Stop the server (Ctrl+C in PowerShell).
2. Delete the demo data:
   ```powershell
   Remove-Item database\demo.db
   Remove-Item Env:MEDICORE_DB_PATH
   ```
3. Watch the video once before sending it. Make sure no `.env`, password or private e-mail is visible, and blur anything that is.

## PART D: If something goes wrong

| Problem | Fix |
|---|---|
| No code arrives | Check Gmail's spam/Promotions tab. Make sure the right **role card** is selected (e.g. `patient1` only works with Patient). Make sure the server was started with `$env:MEDICORE_DB_PATH = "database\demo.db"`. |
| *"Please wait N seconds…"* | The 60-second rule. Wait, or cut the pause in editing. |
| *"Too many codes requested. Please try again later."* | Limit of 5 codes per account per hour. Use another demo account, or re-create the demo with `python scripts\prepare_demo_db.py --force`, restart the server and continue. |
| `prepare_demo_db.py` says *"already exists"* | Add `--force` to re-create it. |
| Page shows *"Network error"* unexpectedly | The server window was closed. Start it again (A3). |
