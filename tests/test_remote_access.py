from pathlib import Path
import shutil

import pytest
from fastapi.testclient import TestClient
from backend import config, logger
from backend.app_main import app
from backend.seed import seed_lab

@pytest.fixture
def remote_client(tmp_path, monkeypatch):
    ground = tmp_path / 'ground-truth'
    ground.mkdir()
    shutil.copyfile(Path(config.GROUND_TRUTH) / 'apis.json', ground / 'apis.json')
    seed_lab(tmp_path)
    monkeypatch.setattr(config, 'DB_PATH', tmp_path / 'data/lab.db')
    monkeypatch.setattr(logger, 'TRAFFIC_PATH', tmp_path / 'logs/traffic.jsonl')
    monkeypatch.setenv('MEDFLOW_PUBLIC_ACCESS', '1')
    with TestClient(app, base_url='http://192.168.1.3:5000') as client:
        yield client

def test_single_port_remote_graphql_and_imaging(remote_client):
    login = remote_client.post('/api/v2/auth/login', json={'email':'doctor_chen@medflow.test','password':'MedFlow!2026'})
    assert login.status_code == 200
    result = remote_client.post('/_gateway/graphql', json={'operationName':'SearchFormulary','query':'query SearchFormulary($query: String!) { searchFormulary(query: $query) { id generic_name } }','variables':{'query':'Amoxicillin'}})
    assert result.status_code == 200
    assert result.json()['data']['searchFormulary'][0]['generic_name'] == 'Amoxicillin'
    result = remote_client.get('/_external/api/v2/imaging/5001/metadata')
    assert result.status_code == 200 and result.json()['id'] == 5001
    viewer = remote_client.get('/_external/viewer/dicom/5001')
    assert viewer.status_code == 200 and '/_external/api/v2/imaging/' in viewer.text

def test_remote_sso_callback_stays_on_remote_origin(remote_client):
    authorize = remote_client.get('/_external/sso/authorize', follow_redirects=False)
    assert authorize.headers['location'] == '/_external/sso/login'
    response = remote_client.post('/_external/sso/login', data={'email':'patient_alice@medflow.test','password':'MedFlow!2026'}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers['location'].startswith('http://192.168.1.3:5000/sso-callback?code=')
    code = response.headers['location'].split('code=')[1]
    assert remote_client.post('/api/v2/auth/sso-exchange', json={'code':code}).status_code == 200

def test_remote_telemedicine_accepts_same_origin(remote_client):
    remote_client.post('/api/v2/auth/login', json={'email':'doctor_chen@medflow.test','password':'MedFlow!2026'})
    ticket = remote_client.post('/api/v2/telemed/1001/token', json={}).json()
    url = f"ws://192.168.1.3:5000/ws/consult/{ticket['room_id']}?token={ticket['token']}"
    with remote_client.websocket_connect(url, headers={'origin':'http://192.168.1.3:5000'}) as socket:
        socket.send_text('Hello')
        assert socket.receive_json()['message'] == 'Hello'

def test_public_gateway_disabled_in_local_mode(remote_client, monkeypatch):
    monkeypatch.delenv('MEDFLOW_PUBLIC_ACCESS')
    assert remote_client.get('/_external/viewer/dicom/5001').status_code == 404
