from pathlib import Path
import json
import shutil

from fastapi.testclient import TestClient
import pytest

from backend import config, logger
from backend.app_graphql import app as graphql_app
from backend.app_main import app as rest_app
from backend.seed import seed_lab


@pytest.fixture
def seeded_runtime(tmp_path, monkeypatch):
    catalog = tmp_path / "ground-truth"
    catalog.mkdir()
    shutil.copyfile(Path(config.GROUND_TRUTH) / "apis.json", catalog / "apis.json")
    seed_lab(tmp_path, reset=True)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "lab.db")
    traffic = tmp_path / "logs" / "traffic.jsonl"
    monkeypatch.setattr(logger, "TRAFFIC_PATH", traffic)
    return traffic


def login(client, account):
    response = client.post("/api/v2/auth/login", json={
        "email": f"{account}@medflow.test",
        "password": config.LAB_PASSWORD,
    })
    assert response.status_code == 200, response.text


def test_graphql_shared_session_supports_query_batch_and_task_lifecycle(seeded_runtime):
    with TestClient(rest_app, base_url=config.MAIN_ORIGIN) as rest, TestClient(
        graphql_app, base_url=config.GRAPHQL_ORIGIN
    ) as graphql:
        login(rest, "doctor_chen")
        graphql.cookies.update(rest.cookies)
        chart = {
            "operationName": "GetPatientChart",
            "query": "query GetPatientChart($id: Int!) { selected: patientChart(id: $id) { patient { full_name } } }",
            "variables": {"id": 2},
        }
        response = graphql.post("/graphql", json=chart)
        assert response.status_code == 200
        assert response.json() == {"data": {"selected": {"patient": {"full_name": "Bob Tran"}}}}

        response = graphql.post("/graphql", json=[chart, {
            "operationName": "BatchChartLookup",
            "query": "query BatchChartLookup($ids: [Int!]!) { batchChartLookup(ids: $ids) { patient { id } } }",
            "variables": {"ids": [1, 2]},
        }, {
            "operationName": "SearchFormulary",
            "query": 'query SearchFormulary { searchFormulary(query: "amoxicillin") { id } }',
        }])
        assert response.status_code == 200
        assert "selected" in response.json()[0]["data"]
        assert response.json()[1]["data"] == {"batchChartLookup": [{"patient": {"id": 1}}, {"patient": {"id": 2}}]}
        assert response.json()[2]["data"] == {"searchFormulary": [{"id": 101}]}

        response = graphql.post("/graphql", json={
            "operationName": "CreateClinicalTask",
            "query": "mutation CreateClinicalTask($input: ClinicalTaskInput!) { createClinicalTask(input: $input) { id is_seeded } }",
            "variables": {"input": {"patient_id": 1, "title": "SAS-TEST-task"}},
        })
        assert response.status_code == 200, response.text
        task = response.json()["data"]["createClinicalTask"]
        assert task["is_seeded"] == 0
        response = graphql.post("/graphql", json={
            "operationName": "DeleteClinicalTask",
            "query": "mutation DeleteClinicalTask($id: Int!) { deleteClinicalTask(id: $id) { deleted } }",
            "variables": {"id": task["id"]},
        })
        assert response.status_code == 200
        assert response.json()["data"]["deleteClinicalTask"]["deleted"]
        traffic = [json.loads(line) for line in seeded_runtime.read_text(encoding="utf-8").splitlines()]
        assert any(row["graphql_op"] == "BatchChartLookup" for row in traffic)
        assert any(row["graphql_op"] == "DeleteClinicalTask" and row["is_test_marker"] for row in traffic)


def test_encounter_sign_close_replay_returns_conflict(seeded_runtime):
    with TestClient(rest_app, base_url=config.MAIN_ORIGIN) as rest:
        login(rest, "doctor_chen")
        response = rest.get("/api/v2/encounters")
        encounter = next(row for row in response.json() if row["status"] == "open")
        route = f"/api/v2/encounters/{encounter['id']}/sign-close"
        assert rest.post(route, json={}).status_code == 200
        assert rest.post(route, json={}).status_code == 409
        assert rest.put(f"/api/v2/encounters/{encounter['id']}/soap", json={'soap':'edit'}).status_code == 409


@pytest.mark.parametrize("variables", [["1"], {"patientId": "unknown"}])
def test_graphql_invalid_variables_return_client_error(seeded_runtime, variables):
    with TestClient(rest_app, base_url=config.MAIN_ORIGIN) as rest, TestClient(
        graphql_app, base_url=config.GRAPHQL_ORIGIN, raise_server_exceptions=False
    ) as graphql:
        login(rest, "doctor_chen")
        graphql.cookies.update(rest.cookies)
        response = graphql.post("/graphql", json={
            "operationName": "GetPatientChart",
            "query": "query GetPatientChart($patientId: Int!) { patientChart(id: $patientId) { patient { id } } }",
            "variables": variables,
        })
        assert response.status_code in {400, 422}


def test_graphql_validates_fields_and_permissions_against_document(seeded_runtime):
    with TestClient(rest_app, base_url=config.MAIN_ORIGIN) as rest, TestClient(
        graphql_app, base_url=config.GRAPHQL_ORIGIN
    ) as graphql:
        login(rest, "pharm_david")
        graphql.cookies.update(rest.cookies)
        response = graphql.post("/graphql", json={
            "operationName": "SearchFormulary",
            "query": "query SearchFormulary { patientChart(id: 1) { patient { id } } }",
        })
        assert response.status_code == 403
        response = graphql.post("/graphql", json={
            "operationName": "SearchFormulary",
            "query": "query SearchFormulary { searchFormulary { unknownField } }",
        })
        assert response.status_code == 400


def test_profile_rejects_null_phone_as_invalid_form_data(seeded_runtime):
    with TestClient(rest_app, base_url=config.MAIN_ORIGIN, raise_server_exceptions=False) as rest:
        login(rest, "patient_alice")
        response = rest.patch("/api/v2/patient/me/profile", json={"phone": None})
        assert response.status_code in {400, 422}
