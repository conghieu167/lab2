import { test } from "node:test";
import assert from "node:assert/strict";
import { clinicUrl, interactionPayload, rows } from "../src/api.ts";

test("API requests keep the designated loopback origin and query", () => {
  assert.equal(clinicUrl("/api/v2/patients", { page: 2 }, 5000), "http://127.0.0.1:5000/api/v2/patients?page=2");
  assert.equal(clinicUrl("/graphql", {}, 5001), "http://127.0.0.1:5001/graphql");
});

test("remote browser uses one public origin for the main service and gateways", () => {
  globalThis.window = { location: { hostname: "clinic.example.test", origin: "http://clinic.example.test:5000" } };
  try {
    assert.equal(clinicUrl("/api/v2/patients", {}, 5000), "http://clinic.example.test:5000/api/v2/patients");
    assert.equal(clinicUrl("/graphql", {}, 5001), "http://clinic.example.test:5000/_gateway/graphql");
    assert.equal(clinicUrl("/viewer/dicom/5001", {}, 5002), "http://clinic.example.test:5000/_external/viewer/dicom/5001");
  } finally { delete globalThis.window; }
});

test("empty collections render zero rows and paginated collections expose their entries", () => {
  assert.deepEqual(rows({ items: [] }), []);
  assert.deepEqual(rows({ items: [{ id: 55 }] }), [{ id: 55 }]);
});


test("interaction checks send the patient ID and distinct numeric formulary IDs", () => {
  assert.deepEqual(interactionPayload("1", ["101", "107", "101"]), { patient_id: 1, drug_ids: [101, 107] });
  assert.throws(() => interactionPayload("1", ["invalid"]), /valid medication/);
  assert.throws(() => interactionPayload("0", ["101"]), /valid patient/);
});

