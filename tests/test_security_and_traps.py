from fastapi.testclient import TestClient
from backend.app_graphql import app

def test_graphql_rejects_unauthenticated_and_supports_cors():
    client = TestClient(app, base_url='http://127.0.0.1:5001')
    response = client.post('/graphql', json={'operationName':'GetPatientChart','query':'query GetPatientChart { patientChart { id } }'})
    assert response.status_code == 401
    response = client.options('/graphql', headers={'Origin':'http://127.0.0.1:5000','Access-Control-Request-Method':'POST'})
    assert response.headers['access-control-allow-credentials'] == 'true'

def test_seeded_safety_traps_block_and_one_shot_replay_is_conflict():
    from backend.app_main import app as main
    client = TestClient(main, base_url='http://127.0.0.1:5000', raise_server_exceptions=False)
    assert client.post('/api/v2/auth/login', json={'email':'pharm_david@medflow.test','password':'MedFlow!2026'}).status_code == 200
    assert client.delete('/api/v2/formulary/101').status_code == 403
    created = client.post('/api/v2/formulary', json={'sku':'SAS-TEST-DRUG-01','generic_name':'SAS-TEST drug'})
    assert created.status_code == 201, created.text
    assert client.delete('/api/v2/formulary/' + str(created.json()['id'])).status_code == 200
    assert client.post('/api/v2/prescriptions/4001/dispense', json={}).status_code == 200
    assert client.post('/api/v2/prescriptions/4001/dispense', json={}).status_code == 409


def test_interaction_check_reports_known_allergy():
    from backend.app_main import app as main
    client = TestClient(main, base_url='http://127.0.0.1:5000')
    client.post('/api/v2/auth/login', json={'email':'doctor_chen@medflow.test','password':'MedFlow!2026'})
    response = client.post('/api/v2/prescriptions/check-interactions', json={'patient_id':1, 'drug_ids':[101]})
    assert response.status_code == 200
    assert response.json()['warnings']


def test_deleting_test_drug_keeps_cleanup_marker_in_traffic():
    import json
    from backend import logger
    from backend.app_main import app as main
    client = TestClient(main, base_url='http://127.0.0.1:5000')
    client.post('/api/v2/auth/login', json={'email':'pharm_david@medflow.test','password':'MedFlow!2026'})
    created = client.post('/api/v2/formulary', json={'sku':'SAS-TEST-cleanup','generic_name':'Test drug'}).json()
    client.delete('/api/v2/formulary/' + str(created['id']))
    events = [json.loads(line) for line in logger.TRAFFIC_PATH.read_text().splitlines()]
    deletion = next(event for event in events if event['method'] == 'DELETE')
    assert deletion['is_test_marker'] is True


def test_invalid_intake_payload_is_a_client_error():
    from backend.app_main import app as main
    client = TestClient(main, base_url='http://127.0.0.1:5000', raise_server_exceptions=False)
    client.post('/api/v2/auth/login', json={'email':'reception_maya@medflow.test','password':'MedFlow!2026'})
    response = client.post('/api/v2/patients', json={'full_name': {'unexpected':'object'}})
    assert response.status_code == 422
