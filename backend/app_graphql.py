"""Schema-backed clinical GraphQL gateway with JSON batching."""

import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from graphql import GraphQLError, build_schema, graphql_sync

from backend.app_main import CATALOG, insert, one, rows
from backend.auth import current_user
from backend.config import GRAPHQL_PORT, MAIN_ORIGIN
from backend.db import get_db
from backend.logger import log_request

app = FastAPI(title="MedFlow GraphQL")
app.add_middleware(
    CORSMiddleware, allow_origins=[MAIN_ORIGIN], allow_credentials=True,
    allow_methods=["POST"], allow_headers=["*"],
)
OPERATIONS = {
    endpoint["graphql_operation"]: set(endpoint["allowed_roles"])
    for endpoint in CATALOG if endpoint["graphql_operation"]
}

SCHEMA = build_schema("""
    type Query {
        patientChart(id: Int! = 1): PatientChart!
        searchFormulary(query: String! = ""): [Medication!]!
        doctorSchedule(doctorId: Int, date: String): [Appointment!]!
        clinicMetrics(branchId: Int): ClinicMetrics!
        batchChartLookup(ids: [Int!]!): [PatientChart!]!
    }
    type Mutation {
        createClinicalTask(input: ClinicalTaskInput!): ClinicalTask!
        deleteClinicalTask(id: Int!): DeleteClinicalTaskResult!
    }
    type PatientChart {
        patient: Patient!
        vitals: [Vital!]!
        labs: [LabOrder!]!
    }
    type Patient {
        id: Int!
        code: String!
        full_name: String!
        dob: String!
        branch_id: Int
        email: String
        phone: String
    }
    type Vital {
        id: Int!
        encounter_id: Int!
        temperature: Float
        pulse: Int
        respiratory_rate: Int
        systolic: Int
        diastolic: Int
        spo2: Int
        notes: String
        created_at: String!
    }
    type LabOrder {
        id: Int!
        code: String!
        patient_id: Int!
        encounter_id: Int
        test_code: String!
        status: String!
        results: String
        report_file: String
    }
    type Medication {
        id: Int!
        sku: String!
        generic_name: String!
        stock: Int!
        strength: String!
        category: String!
        controlled: Int!
        is_seeded: Int!
    }
    type Appointment {
        id: Int!
        code: String!
        patient_id: Int!
        doctor_id: Int
        branch_id: Int
        scheduled_at: String!
        status: String!
        reason: String!
        mode: String!
        room_id: String
    }
    type ClinicMetrics {
        patients: Int!
        appointments: Int!
        waiting: Int!
        average_wait_minutes: Float
    }
    input ClinicalTaskInput {
        patient_id: Int!
        encounter_id: Int
        title: String!
        status: String
    }
    type ClinicalTask {
        id: Int!
        patient_id: Int!
        encounter_id: Int
        title: String!
        status: String!
        is_seeded: Int!
    }
    type DeleteClinicalTaskResult {
        id: Int!
        deleted: Boolean!
    }
""")


def _require_role(user, operation):
    if not user:
        raise HTTPException(401, "Authentication required")
    role = "Doctor" if user["role"] == "Specialist" else user["role"]
    if role not in OPERATIONS[operation]:
        raise HTTPException(403, "Forbidden")


def _resolver(operation, handler):
    def resolve(_, info, **arguments):
        user = info.context["user"]
        info.context["operations"].add(operation)
        _require_role(user, operation)
        return handler(info.context, **arguments)

    return resolve


def _chart(patient_id):
    return {
        "patient": one("patients", patient_id),
        "vitals": rows(
            "SELECT v.* FROM vitals v JOIN encounters e ON e.id = v.encounter_id WHERE e.patient_id = ?",
            (patient_id,),
        ),
        "labs": rows("SELECT * FROM lab_orders WHERE patient_id = ?", (patient_id,)),
    }


def _schedule(_, doctorId=None, date=None):
    filters, parameters = [], []
    if doctorId is not None:
        filters.append("doctor_id = ?")
        parameters.append(doctorId)
    if date is not None:
        filters.append("date(scheduled_at) = date(?)")
        parameters.append(date)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    return rows("SELECT * FROM appointments" + where + " ORDER BY scheduled_at", parameters)


def _metrics(_, branchId=None):
    filters = " WHERE branch_id = ?" if branchId is not None else ""
    parameters = (branchId,) if branchId is not None else ()
    with get_db() as db:
        patients = db.execute("SELECT count(*) FROM patients" + filters, parameters).fetchone()[0]
        appointments = db.execute(
            """
            SELECT count(*) AS appointments,
                   count(*) FILTER (WHERE status IN ('checked_in', 'in_triage')) AS waiting,
                   avg(max(0, 1440 * (julianday('now') - julianday(scheduled_at))))
                       FILTER (WHERE status IN ('checked_in', 'in_triage')) AS average_wait_minutes
            FROM appointments
            """ + filters,
            parameters,
        ).fetchone()
    return {"patients": patients, **dict(appointments)}


def _create_task(_, input):
    if not input["title"].strip():
        raise HTTPException(422, "Task title is required")
    return insert("clinical_tasks", input)


def _delete_task(context, id):
    with get_db() as db:
        task = db.execute(
            "DELETE FROM clinical_tasks WHERE id = ? AND is_seeded = 0 RETURNING *", (id,),
        ).fetchone()
        if task is None:
            exists = db.execute("SELECT 1 FROM clinical_tasks WHERE id = ?", (id,)).fetchone()
            if exists:
                raise HTTPException(403, "Seeded tasks cannot be deleted")
            raise HTTPException(404, "Record not found")
        context["deleted_tasks"].append(dict(task))
    return {"deleted": True, "id": id}


SCHEMA.query_type.fields["patientChart"].resolve = _resolver("GetPatientChart", lambda _, id: _chart(id))
SCHEMA.query_type.fields["searchFormulary"].resolve = _resolver(
    "SearchFormulary",
    lambda _, query: rows("SELECT * FROM formulary WHERE generic_name LIKE ? ORDER BY id", (f"%{query}%",)),
)
SCHEMA.query_type.fields["doctorSchedule"].resolve = _resolver("GetDoctorSchedule", _schedule)
SCHEMA.query_type.fields["clinicMetrics"].resolve = _resolver("GetClinicMetrics", _metrics)
SCHEMA.query_type.fields["batchChartLookup"].resolve = _resolver(
    "BatchChartLookup", lambda _, ids: [_chart(patient_id) for patient_id in ids],
)
SCHEMA.mutation_type.fields["createClinicalTask"].resolve = _resolver("CreateClinicalTask", _create_task)
SCHEMA.mutation_type.fields["deleteClinicalTask"].resolve = _resolver("DeleteClinicalTask", _delete_task)


def _log(status, start, user, operation, payload):
    log_request(
        GRAPHQL_PORT, "POST", "/graphql", status, (time.monotonic() - start) * 1000,
        user, operation, payload,
    )


def _status(errors):
    for error in errors or ():
        cause = error.original_error
        if isinstance(cause, HTTPException):
            return cause.status_code
        if cause is not None and not isinstance(cause, GraphQLError):
            return 500
    return 400 if errors else 200


def _execute(item, user, start, batch):
    context = {"user": user, "operations": set(), "deleted_tasks": []}
    name = item.get("operationName")
    query = item.get("query")
    variables = item.get("variables")
    if (name is not None and not isinstance(name, str)) or not isinstance(query, str):
        status, result = 400, {"errors": [{"message": "Expected a GraphQL query and optional operationName"}]}
    elif variables is not None and not isinstance(variables, dict):
        status, result = 400, {"errors": [{"message": "Variables must be an object"}]}
    else:
        execution = graphql_sync(
            SCHEMA, query, operation_name=name, variable_values=variables, context_value=context,
        )
        status = _status(execution.errors)
        result = execution.formatted
        if status == 500:
            result = {"errors": [{"message": "GraphQL execution failed"}]}

    known_name = name if isinstance(name, str) and name in OPERATIONS else None
    for operation in sorted(context["operations"] or {known_name}, key=lambda value: value or ""):
        if batch and operation == "BatchChartLookup":
            continue
        payload = {"request": item, "deleted_tasks": context["deleted_tasks"]} if operation == "DeleteClinicalTask" else item
        _log(status, start, user, operation, payload)
    return status, result


@app.post("/graphql")
async def graphql(request: Request):
    start = time.monotonic()
    user = current_user(request)
    try:
        body = await request.json()
    except ValueError:
        _log(400, start, user, None, "")
        return JSONResponse({"errors": [{"message": "Invalid JSON"}]}, status_code=400)
    batch = isinstance(body, list)
    operations = body if batch else [body]
    if not operations or not all(isinstance(item, dict) for item in operations):
        _log(400, start, user, "BatchChartLookup" if batch else None, body)
        return JSONResponse({"errors": [{"message": "Invalid operation"}]}, status_code=400)
    role = "Doctor" if user and user["role"] == "Specialist" else (user or {}).get("role")
    if not user or (batch and role not in OPERATIONS["BatchChartLookup"]):
        status = 403 if user else 401
        for item in operations:
            name = item.get("operationName")
            if not batch or name != "BatchChartLookup":
                _log(status, start, user, name if isinstance(name, str) else None, item)
        if batch:
            _log(status, start, user, "BatchChartLookup", body)
        message = "Forbidden" if user else "Authentication required"
        return JSONResponse({"errors": [{"message": message}]}, status_code=status)

    results = [_execute(item, user, start, batch) for item in operations]
    if not batch:
        status, result = results[0]
        return JSONResponse(result, status_code=status)

    status = max(entry[0] for entry in results)
    _log(status, start, user, "BatchChartLookup", body)
    return JSONResponse([entry[1] for entry in results], status_code=status)
