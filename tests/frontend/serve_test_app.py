"""
Serve the real Flask app on an isolated temporary database with MOCKED e-mail
for the frontend (jsdom) test. Never uses database/hospital.db, never sends
real e-mail.

  python tests/frontend/serve_test_app.py <port> <workdir>

<workdir>/outbox.jsonl   - one JSON line per "sent" e-mail (mocked)
<workdir>/smtp_fail      - if this file exists, e-mail delivery "fails"
"""
import json
import os
import sys
import tempfile

port = int(sys.argv[1])
workdir = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix='medicore-fe-')
os.makedirs(workdir, exist_ok=True)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
os.environ['MEDICORE_DB_PATH'] = os.path.join(workdir, 'frontend-test.db')
os.environ.setdefault('FLASK_SECRET_KEY', 'frontend-test-only')
os.environ.setdefault('OTP_RESEND_COOLDOWN_SECONDS', '2')
os.environ.pop('GROQ_API_KEY', None)

from werkzeug.security import generate_password_hash  # noqa: E402
from database import db_setup  # noqa: E402

db_setup._seed_password_hash = lambda: generate_password_hash('x', method='pbkdf2:sha256:1000')
import app as app_module  # noqa: E402  (bootstraps the temp DB with seed data)
from qa_accounts import QA_ACCOUNTS, add_user  # noqa: E402

conn = db_setup.get_db_connection()
for username, role, email, name in QA_ACCOUNTS:
    if not conn.execute('SELECT 1 FROM users WHERE username = ?', (username,)).fetchone():
        add_user(conn, username, role, email, name)
conn.commit()
conn.close()

OUTBOX = os.path.join(workdir, 'outbox.jsonl')
FAIL_FLAG = os.path.join(workdir, 'smtp_fail')


def mock_send_email(to_email, subject, body, html_body=None):
    if os.path.exists(FAIL_FLAG):
        return {'success': False, 'message': 'Email delivery failed', 'error_type': 'SMTPAuthenticationError'}
    with open(OUTBOX, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps({'to': to_email, 'subject': subject, 'body': body}) + '\n')
    return {'success': True, 'message': 'Email sent successfully', 'error_type': None}


app_module.send_email = mock_send_email
print(f'READY port={port} workdir={workdir}', flush=True)
app_module.app.run(host='127.0.0.1', port=port, debug=False, use_reloader=False)
