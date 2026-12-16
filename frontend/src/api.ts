export type RecordData = Record<string, unknown>;
export type User = { id: number; email: string; display_name: string; role: string; patient_id: number | null };

export function clinicUrl(path: string, query: Record<string, string | number> = {}, port = 5000) {
  const location = typeof window === "undefined" ? undefined : window.location;
  const remote = location && !["127.0.0.1", "localhost"].includes(location.hostname);
  const prefix = remote ? (port === 5001 ? "/_gateway" : port === 5002 ? "/_external" : "") : "";
  const origin = remote ? location.origin : `http://127.0.0.1:${port}`;
  const url = new URL(prefix + path, origin);
  for (const [key, value] of Object.entries(query)) url.searchParams.set(key, String(value));
  return url.toString();
}

export function rows(value: unknown): RecordData[] {
  const items = Array.isArray(value) ? value : (value as { items?: unknown } | null)?.items;
  return Array.isArray(items) ? items.filter(item => item && typeof item === "object") : [];
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown) {
  const requestPath = path.startsWith("/api/") ? path : `/api/v2${path}`;
  return request<T>(clinicUrl(requestPath), method, body);
}

async function request<T>(url: string, method: string, body?: unknown): Promise<T> {
  const reply = await fetch(url, {
    method,
    credentials: "include",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data: unknown = await reply.json();
  if (!reply.ok) {
    const detail = (data as RecordData | null)?.detail;
    const envelope = Array.isArray(data) ? data.find(item => item?.errors?.length) : data;
    const message = (envelope as { errors?: { message?: string }[] } | null)?.errors?.[0]?.message;
    throw new Error(typeof detail === "string" ? detail : message ?? `Request failed (${reply.status}).`);
  }
  return data as T;
}

const graphQueries = {
  GetPatientChart: `query GetPatientChart($patientId: Int!) {
    patientChart(id: $patientId) {
      patient { id code full_name dob }
      vitals { pulse temperature spo2 created_at }
      labs { id code test_code status }
    }
  }`,
  SearchFormulary: `query SearchFormulary($query: String!) {
    searchFormulary(query: $query) { id sku generic_name strength stock }
  }`,
  GetDoctorSchedule: `query GetDoctorSchedule($doctorId: Int, $date: String) {
    doctorSchedule(doctorId: $doctorId, date: $date) { id code scheduled_at status reason }
  }`,
  GetClinicMetrics: `query GetClinicMetrics {
    clinicMetrics { patients appointments waiting average_wait_minutes }
  }`,
  CreateClinicalTask: `mutation CreateClinicalTask($input: ClinicalTaskInput!) {
    createClinicalTask(input: $input) { id patient_id title status is_seeded }
  }`,
  DeleteClinicalTask: `mutation DeleteClinicalTask($taskId: Int!) {
    deleteClinicalTask(id: $taskId) { id deleted }
  }`,
  BatchChartLookup: `query BatchChartLookup($ids: [Int!]!) {
    batchChartLookup(ids: $ids) { patient { id code full_name } }
  }`,
};

export function graph(operationName: keyof typeof graphQueries, variables: RecordData = {}) {
  const query = graphQueries[operationName];
  const operation = { operationName, variables, query };
  const body = operationName === "BatchChartLookup" ? [
    { ...operation, variables: { ids: [variables.patientId] } },
    {
      operationName: "GetPatientChart",
      query: `query GetPatientChart($patientId: Int!) {
        patientChart(id: $patientId) {
          vitals { pulse temperature spo2 created_at }
          labs { code test_code status }
        }
      }`,
      variables,
    },
  ] : operation;
  return request(clinicUrl("/graphql", {}, 5001), "POST", body);
}

export function interactionPayload(patient: FormDataEntryValue | null, medications: FormDataEntryValue[]) {
  const patientId = Number(patient);
  const drugIds = [...new Set(medications.map(Number))];
  if (!Number.isSafeInteger(patientId) || patientId <= 0) throw new Error("Enter a valid patient ID.");
  if (!drugIds.length || drugIds.some(id => !Number.isSafeInteger(id) || id <= 0)) {
    throw new Error("Select at least one valid medication.");
  }
  return { patient_id: patientId, drug_ids: drugIds };
}
