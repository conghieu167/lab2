from fastapi.testclient import TestClient
from backend.app_main import app


def test_auth_requires_login_and_sets_host_only_cookie():
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    assert client.get('/api/v2/auth/me').status_code == 401
    response = client.post('/api/v2/auth/login', json={'email': 'patient_alice@medflow.test', 'password': 'MedFlow!2026'})
    assert response.status_code == 200
    assert response.json()['user']['patient_id'] == 1
    cookie = response.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=lax' in cookie and 'domain=' not in cookie
    assert client.get('/api/v2/auth/me').json()['user']['role'] == 'Patient'


def test_peer_ownership_controls():
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    assert client.post('/api/v2/auth/login', json={'email':'patient_bob@medflow.test','password':'MedFlow!2026'}).status_code == 200
    assert client.get('/api/v2/patients/1/records').status_code == 200
    assert client.get('/api/v2/patients/1/prescriptions').status_code == 403
    assert client.get('/api/v2/insurance-claims/6001').status_code == 200

def test_frontdesk_can_create_patient_with_only_intake_fields():
    client = TestClient(app, base_url='http://127.0.0.1:5000', raise_server_exceptions=False)
    client.post('/api/v2/auth/login', json={'email': 'reception_maya@medflow.test', 'password': 'MedFlow!2026'})
    response = client.post('/api/v2/patients', json={'full_name':'SAS-TEST Patient','branch_id':1})
    assert response.status_code == 201, response.text
    assert response.json()['code'].startswith('PAT-')


def test_sso_code_is_one_time():
    from backend.app_external import app as external
    idp = TestClient(external, base_url='http://127.0.0.1:5002', follow_redirects=False)
    response = idp.post('/sso/login', data={'email':'patient_alice@medflow.test','password':'MedFlow!2026'})
    assert response.status_code == 303
    code = response.headers['location'].split('code=')[1]
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    assert client.post('/api/v2/auth/sso-exchange', json={'code':code}).status_code == 200
    assert client.post('/api/v2/auth/sso-exchange', json={'code':code}).status_code == 400


def test_lab_results_and_signed_report_are_linked_to_order():
    client = TestClient(app, base_url='http://127.0.0.1:5000', raise_server_exceptions=False)
    client.post('/api/v2/auth/login', json={'email':'labtech_sara@medflow.test','password':'MedFlow!2026'})
    result = client.post('/api/v2/lab-orders/3003/results', files={'result_file':('results.txt',b'normal','text/plain')})
    assert result.status_code == 200, result.text
    assert client.post('/api/v2/lab-orders/3003/sign-report', json={}).status_code == 200
    assert client.post('/api/v2/lab-orders/3003/sign-report', json={}).status_code == 409
    report = client.get('/api/v2/lab-orders/3003/report.pdf')
    assert report.status_code == 200 and len(report.content) > 520 * 1024
    assert b'LAB-3003' in report.content


def test_specialist_can_complete_otp_login():
    import pyotp
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    response = client.post('/api/v2/auth/login', json={'email':'doctor_otp@medflow.test','password':'MedFlow!2026'})
    assert response.json()['otp_required'] is True
    response = client.post('/api/v2/auth/otp/verify', json={'code':pyotp.TOTP('JBSWY3DPEHPK3PXP').now()})
    assert response.status_code == 200
    assert client.get('/api/v2/auth/me').json()['user']['role'] == 'Specialist'


def test_encounter_certificate_is_not_a_lab_report():
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    client.post('/api/v2/auth/login', json={'email':'doctor_chen@medflow.test','password':'MedFlow!2026'})
    response = client.get('/api/v2/encounters/1/certificate.pdf')
    assert response.status_code == 200
    assert b'Medical certificate CERT-1' in response.content


def test_lab_raw_export_contains_instrument_telemetry():
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    client.post('/api/v2/auth/login', json={'email':'labtech_sara@medflow.test','password':'MedFlow!2026'})
    data = client.get('/api/v2/lab-orders/3001/raw-export').json()
    assert data['order']['id'] == 3001
    assert data['instrument']['status'] == 'ready'
    assert data['results']


def test_telemedicine_token_connects_to_appointment_room():
    client = TestClient(app, base_url='http://127.0.0.1:5000')
    client.post('/api/v2/auth/login', json={'email':'doctor_chen@medflow.test','password':'MedFlow!2026'})
    token = client.post('/api/v2/telemed/1001/token', json={}).json()
    with client.websocket_connect('ws://127.0.0.1:5000/ws/consult/' + token['room_id'] + '?token=' + token['token']) as socket:
        socket.send_text('Ready')
        assert socket.receive_json()['message'] == 'Ready'
