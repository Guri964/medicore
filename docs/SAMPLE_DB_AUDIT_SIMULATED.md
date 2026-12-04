> **SIMULATED SAMPLE - NOT THE CLIENT DATABASE.** The production `hospital.db` is not in the repository.
> This report was generated from `tests/legacy_db.py`, which rebuilds a 45-user database exactly as the
> original code would have created it (original schema and seed logic + 11 self-registered users, including `doctorm`).
> Run `python scripts/db_audit.py --expected-users 45` on the real database to get the real report.

# MediCore Database Audit

- Generated: 2026-12-04 12:41:52
- Database: `<simulated legacy database>`
- Mode: read-only (no records were modified)

## 1. Record counts

| Table | Rows |
|---|---|
| appointments | 30 |
| beds | 10 |
| clinical_notes | 0 |
| doctor_leaves | 1 |
| doctors | 20 |
| inventory | 1 |
| lab_tests | 20 |
| patients | 23 |
| prescriptions | 0 |
| soap_notes | 0 |
| user_otps | 1 |
| users | 45 |


Users found: **45**, expected: **45** -> **MATCH**


### Role distribution

| Stored role | Users |
|---|---|
| Administrator | 1 |
| Doctor | 20 |
| Lab | 1 |
| Patient | 23 |


## 2. Role consistency (requires client confirmation - nothing changed)

| User ID | Username | Stored role | Finding | Action |
|---|---|---|---|---|
| 35 | doctorm | Patient | Username suggests Doctor but stored as Patient | CONFIRM with client - do not change automatically |


## 3. Username normalisation

### Leading/trailing whitespace

_None found._


### Case-insensitive duplicates (block the unique index; must be resolved by the client)

_None found._


## 4. E-mail addresses requiring a valid address

Placeholder / malformed addresses cannot receive OTPs; the app will not send codes to them. Do **not** invent replacements - collect real addresses from each person.

| User ID | Username | Role | Name | Field | Current value | Issue |
|---|---|---|---|---|---|---|
| 2 | lab_tech | Lab | Lab Technician | users.email | lab@hospital.com | placeholder domain (needs real address) |
| 3 | dr.rajesh1 | Doctor | Dr. Rajesh Kumar | users.email | dr..rajesh.kumar@hospital.com | malformed (consecutive dots in local part) |
| 3 | dr.rajesh1 | Doctor | Dr. Rajesh Kumar | doctors.email (doctor id 1) | dr..rajesh.kumar@hospital.com | malformed (consecutive dots in local part) |
| 4 | dr.priya2 | Doctor | Dr. Priya Sharma | users.email | dr..priya.sharma@hospital.com | malformed (consecutive dots in local part) |
| 4 | dr.priya2 | Doctor | Dr. Priya Sharma | doctors.email (doctor id 2) | dr..priya.sharma@hospital.com | malformed (consecutive dots in local part) |
| 5 | dr.amit3 | Doctor | Dr. Amit Patel | users.email | dr..amit.patel@hospital.com | malformed (consecutive dots in local part) |
| 5 | dr.amit3 | Doctor | Dr. Amit Patel | doctors.email (doctor id 3) | dr..amit.patel@hospital.com | malformed (consecutive dots in local part) |
| 6 | dr.sneha4 | Doctor | Dr. Sneha Gupta | users.email | dr..sneha.gupta@hospital.com | malformed (consecutive dots in local part) |
| 6 | dr.sneha4 | Doctor | Dr. Sneha Gupta | doctors.email (doctor id 4) | dr..sneha.gupta@hospital.com | malformed (consecutive dots in local part) |
| 7 | dr.vikram5 | Doctor | Dr. Vikram Singh | users.email | dr..vikram.singh@hospital.com | malformed (consecutive dots in local part) |
| 7 | dr.vikram5 | Doctor | Dr. Vikram Singh | doctors.email (doctor id 5) | dr..vikram.singh@hospital.com | malformed (consecutive dots in local part) |
| 8 | dr.anjali6 | Doctor | Dr. Anjali Mehta | users.email | dr..anjali.mehta@hospital.com | malformed (consecutive dots in local part) |
| 8 | dr.anjali6 | Doctor | Dr. Anjali Mehta | doctors.email (doctor id 6) | dr..anjali.mehta@hospital.com | malformed (consecutive dots in local part) |
| 9 | dr.suresh7 | Doctor | Dr. Suresh Reddy | users.email | dr..suresh.reddy@hospital.com | malformed (consecutive dots in local part) |
| 9 | dr.suresh7 | Doctor | Dr. Suresh Reddy | doctors.email (doctor id 7) | dr..suresh.reddy@hospital.com | malformed (consecutive dots in local part) |
| 10 | dr.kavita8 | Doctor | Dr. Kavita Joshi | users.email | dr..kavita.joshi@hospital.com | malformed (consecutive dots in local part) |
| 10 | dr.kavita8 | Doctor | Dr. Kavita Joshi | doctors.email (doctor id 8) | dr..kavita.joshi@hospital.com | malformed (consecutive dots in local part) |
| 11 | dr.arjun9 | Doctor | Dr. Arjun Nair | users.email | dr..arjun.nair@hospital.com | malformed (consecutive dots in local part) |
| 11 | dr.arjun9 | Doctor | Dr. Arjun Nair | doctors.email (doctor id 9) | dr..arjun.nair@hospital.com | malformed (consecutive dots in local part) |
| 12 | dr.meera10 | Doctor | Dr. Meera Iyer | users.email | dr..meera.iyer@hospital.com | malformed (consecutive dots in local part) |
| 12 | dr.meera10 | Doctor | Dr. Meera Iyer | doctors.email (doctor id 10) | dr..meera.iyer@hospital.com | malformed (consecutive dots in local part) |
| 13 | dr.manoj11 | Doctor | Dr. Manoj Verma | users.email | dr..manoj.verma@hospital.com | malformed (consecutive dots in local part) |
| 13 | dr.manoj11 | Doctor | Dr. Manoj Verma | doctors.email (doctor id 11) | dr..manoj.verma@hospital.com | malformed (consecutive dots in local part) |
| 14 | dr.ritu12 | Doctor | Dr. Ritu Malhotra | users.email | dr..ritu.malhotra@hospital.com | malformed (consecutive dots in local part) |
| 14 | dr.ritu12 | Doctor | Dr. Ritu Malhotra | doctors.email (doctor id 12) | dr..ritu.malhotra@hospital.com | malformed (consecutive dots in local part) |
| 15 | dr.sanjay13 | Doctor | Dr. Sanjay Kapoor | users.email | dr..sanjay.kapoor@hospital.com | malformed (consecutive dots in local part) |
| 15 | dr.sanjay13 | Doctor | Dr. Sanjay Kapoor | doctors.email (doctor id 13) | dr..sanjay.kapoor@hospital.com | malformed (consecutive dots in local part) |
| 16 | dr.anita14 | Doctor | Dr. Anita Desai | users.email | dr..anita.desai@hospital.com | malformed (consecutive dots in local part) |
| 16 | dr.anita14 | Doctor | Dr. Anita Desai | doctors.email (doctor id 14) | dr..anita.desai@hospital.com | malformed (consecutive dots in local part) |
| 17 | dr.rahul15 | Doctor | Dr. Rahul Saxena | users.email | dr..rahul.saxena@hospital.com | malformed (consecutive dots in local part) |
| 17 | dr.rahul15 | Doctor | Dr. Rahul Saxena | doctors.email (doctor id 15) | dr..rahul.saxena@hospital.com | malformed (consecutive dots in local part) |
| 18 | dr.pooja16 | Doctor | Dr. Pooja Chopra | users.email | dr..pooja.chopra@hospital.com | malformed (consecutive dots in local part) |
| 18 | dr.pooja16 | Doctor | Dr. Pooja Chopra | doctors.email (doctor id 16) | dr..pooja.chopra@hospital.com | malformed (consecutive dots in local part) |
| 19 | dr.deepak17 | Doctor | Dr. Deepak Mishra | users.email | dr..deepak.mishra@hospital.com | malformed (consecutive dots in local part) |
| 19 | dr.deepak17 | Doctor | Dr. Deepak Mishra | doctors.email (doctor id 17) | dr..deepak.mishra@hospital.com | malformed (consecutive dots in local part) |
| 20 | dr.neha18 | Doctor | Dr. Neha Agarwal | users.email | dr..neha.agarwal@hospital.com | malformed (consecutive dots in local part) |
| 20 | dr.neha18 | Doctor | Dr. Neha Agarwal | doctors.email (doctor id 18) | dr..neha.agarwal@hospital.com | malformed (consecutive dots in local part) |
| 21 | dr.vivek19 | Doctor | Dr. Vivek Choudhary | users.email | dr..vivek.choudhary@hospital.com | malformed (consecutive dots in local part) |
| 21 | dr.vivek19 | Doctor | Dr. Vivek Choudhary | doctors.email (doctor id 19) | dr..vivek.choudhary@hospital.com | malformed (consecutive dots in local part) |
| 22 | dr.shilpa20 | Doctor | Dr. Shilpa Rao | users.email | dr..shilpa.rao@hospital.com | malformed (consecutive dots in local part) |
| 22 | dr.shilpa20 | Doctor | Dr. Shilpa Rao | doctors.email (doctor id 20) | dr..shilpa.rao@hospital.com | malformed (consecutive dots in local part) |
| 23 | patient1 | Patient | Aarav Patel | users.email | aarav.patel@email.com | placeholder domain (needs real address) |
| 24 | patient2 | Patient | Vihaan Sharma | users.email | vihaan.sharma@email.com | placeholder domain (needs real address) |
| 25 | patient3 | Patient | Aditya Verma | users.email | aditya.verma@email.com | placeholder domain (needs real address) |
| 26 | patient4 | Patient | Sai Kumar | users.email | sai.kumar@email.com | placeholder domain (needs real address) |
| 27 | patient5 | Patient | Reyansh Gupta | users.email | reyansh.gupta@email.com | placeholder domain (needs real address) |
| 28 | patient6 | Patient | Ishaan Reddy | users.email | ishaan.reddy@email.com | placeholder domain (needs real address) |
| 29 | patient7 | Patient | Kiara Malhotra | users.email | kiara.malhotra@email.com | placeholder domain (needs real address) |
| 30 | patient8 | Patient | Anaya Singh | users.email | anaya.singh@email.com | placeholder domain (needs real address) |
| 31 | patient9 | Patient | Diya Shah | users.email | diya.shah@email.com | placeholder domain (needs real address) |
| 32 | patient10 | Patient | Myra Khan | users.email | myra.khan@email.com | placeholder domain (needs real address) |
| 33 | patient11 | Patient | Arjun Das | users.email | arjun.das@email.com | placeholder domain (needs real address) |
| 34 | patient12 | Patient | Saanvi Nair | users.email | saanvi.nair@email.com | placeholder domain (needs real address) |


### Duplicate e-mail addresses (shared inbox receives several accounts' OTPs)

_None found._


## 5. Password storage

- Hashed: **0**
- Plaintext (legacy, needs migration): **45**


Password values are never displayed. Run `scripts/migrate_passwords.py` to hash plaintext values.


## 6. Administrator accounts

| User ID | Username | E-mail (masked) | E-mail status |
|---|---|---|---|
| 1 | admin | a***@q***.dev | ok |


## 7. Relational integrity

_None found._


- `PRAGMA integrity_check`: **ok**
- `PRAGMA foreign_key_check` violations: **0**
