"""Regression tests: existing dashboards and module APIs still work after the auth changes.
Users sign in through the real OTP flow (e-mail MOCKED)."""
import pytest

from conftest import full_login

PAGES = {
    ('qa_patient', 'Patient'): ['/', '/login', '/signup', '/dashboard', '/appointment', '/diagnostics', '/medical-history'],
    ('QA_Doctor', 'Doctor'): ['/doctor-dashboard', '/appointment', '/inventory', '/patient-flow', '/diagnostics'],
    ('qa_admin', 'Administrator'): ['/admin-dashboard', '/lab-dashboard', '/appointment', '/inventory',
                                    '/patient-flow', '/diagnostics'],
    ('qa_lab', 'Lab'): ['/lab-dashboard', '/diagnostics'],
}

APIS = {
    ('qa_patient', 'Patient'): ['/api/appointments', '/api/appointments/stats', '/api/appointments/doctors',
                                '/api/diagnostics/tests', '/api/diagnostics/stats', '/api/user-role'],
    ('QA_Doctor', 'Doctor'): ['/api/appointments', '/api/appointments/stats', '/api/inventory', '/api/inventory/stats',
                              '/api/patient-flow/beds', '/api/patient-flow/stats', '/api/patient-flow/ward-summary',
                              '/api/diagnostics/tests', '/api/diagnostics/stats', '/api/doctor/leaves'],
    ('qa_admin', 'Administrator'): ['/api/appointments', '/api/inventory', '/api/inventory/stats',
                                    '/api/patient-flow/beds', '/api/patient-flow/stats', '/api/admin/online-doctors',
                                    '/api/admin/leaves', '/api/admin/email-issues', '/api/diagnostics/tests'],
    ('qa_lab', 'Lab'): ['/api/diagnostics/tests', '/api/diagnostics/stats', '/api/user-role'],
}


@pytest.mark.parametrize('account', list(PAGES))
def test_pages_render(seeded_client, mailbox, account):
    full_login(seeded_client, mailbox, *account)
    for path in PAGES[account]:
        assert seeded_client.get(path).status_code == 200, path


@pytest.mark.parametrize('account', list(APIS))
def test_module_apis(seeded_client, mailbox, account):
    full_login(seeded_client, mailbox, *account)
    for path in APIS[account]:
        rv = seeded_client.get(path)
        assert rv.status_code == 200, path
        assert rv.is_json, path


def test_patient_books_and_cancels_appointment(seeded_client, mailbox):
    full_login(seeded_client, mailbox, 'qa_patient', 'Patient')
    doctor = seeded_client.get('/api/appointments/doctors').get_json()[0]
    rv = seeded_client.post('/api/appointments/create', json={
        'patient_id': 0, 'doctor_id': doctor['id'], 'appointment_date': '2026-12-20',
        'appointment_time': '10:00 AM', 'patient_name': 'QA Patient'})
    assert rv.status_code == 200
    appts = seeded_client.get('/api/appointments').get_json()
    assert appts
    assert seeded_client.delete(f"/api/appointments/{appts[0]['id']}").status_code == 200


def test_doctor_leave_and_admin_approval(seeded_client, mailbox):
    from app import app
    full_login(seeded_client, mailbox, 'QA_Doctor', 'Doctor')
    rv = seeded_client.post('/api/doctor/leave/apply', json={'start_date': '2026-12-24', 'end_date': '2026-12-26',
                                                             'reason': 'QA'})
    assert rv.status_code == 200 and rv.get_json()['success']
    admin = app.test_client()
    full_login(admin, mailbox, 'qa_admin', 'Administrator')
    leaves = admin.get('/api/admin/leaves').get_json()
    rv = admin.post('/api/admin/leave/approve', json={'leave_id': leaves[0]['id'], 'status': 'Approved'})
    assert rv.status_code == 200 and rv.get_json()['success']


def test_admin_inventory_and_beds(seeded_client, mailbox):
    full_login(seeded_client, mailbox, 'qa_admin', 'Administrator')
    rv = seeded_client.post('/api/admin/add-bed', json={'ward_name': 'ICU', 'bed_number': 'I-QA'})
    assert rv.status_code == 200 and rv.get_json()['success']
    rv = seeded_client.post('/api/inventory/create', json={'item_name': 'QA Item', 'category': 'Supplies',
                                                           'stock_level': 5, 'unit': 'Box', 'supplier': 'QA'})
    assert rv.status_code == 200


def test_lab_uploads_report(seeded_client, mailbox, seeded_db):
    import sqlite3
    full_login(seeded_client, mailbox, 'qa_lab', 'Lab')
    test_id = sqlite3.connect(seeded_db['path']).execute('SELECT id FROM lab_tests LIMIT 1').fetchone()[0]
    rv = seeded_client.post('/api/diagnostics/upload', json={'test_id': test_id, 'report_content': 'All normal.'})
    assert rv.status_code == 200   # AI analysis falls back gracefully without GROQ_API_KEY
    assert seeded_client.get(f'/api/diagnostics/report/{test_id}').status_code == 200


def test_logout(seeded_client, mailbox):
    full_login(seeded_client, mailbox, 'qa_patient', 'Patient')
    assert seeded_client.get('/logout').status_code == 302
    assert seeded_client.get('/dashboard').status_code == 302
