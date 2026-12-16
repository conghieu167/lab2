import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook

from . import config
from .db import DOMAIN_TABLES, build_seed_manifest, create_schema, get_db

SEED = 20261206
ACCOUNTS = (
    ("Patient", "patient_alice", "Alice Nguyen", 1, 1),
    ("Patient", "patient_bob", "Bob Tran", 2, 2),
    ("Receptionist", "reception_maya", "Maya Patel", None, 1),
    ("Nurse", "nurse_liam", "Liam O'Connor", None, 1),
    ("Doctor", "doctor_chen", "Dr. Evelyn Chen", None, 1),
    ("LabTech", "labtech_sara", "Sara Kim", None, 1),
    ("Pharmacist", "pharm_david", "David Brooks", None, 1),
    ("ClinicAdmin", "admin_claire", "Claire Vance", None, 1),
    ("Specialist", "doctor_otp", "Dr. Marcus Reed", None, 1),
)
ROLES = ("anonymous", "Patient", "Receptionist", "Nurse", "Doctor", "LabTech",
         "Pharmacist", "ClinicAdmin")
DEPARTMENTS = ("Cardiology", "Dermatology", "Pediatrics", "Orthopedics",
               "Internal Medicine", "Radiology")
DOCTORS = (
    ("Evelyn Chen", 1, 1), ("Marcus Reed", 1, 1), ("Priya Nair", 2, 2),
    ("Lucas Meyer", 1, 3), ("Sofia Alvarez", 2, 4), ("Daniel Okafor", 2, 5),
    ("Mina Park", 1, 6), ("Owen Walker", 2, 3),
)
ARTICLE_COPY = (
    ("Preparing for a blood draw", "Ask the clinic whether your test requires fasting. Bring your order and a list of current medicines."),
    ("Checking your blood pressure at home", "Use a properly fitted upper arm cuff and rest quietly before taking a reading."),
    ("Getting ready for a telemedicine visit", "Choose a quiet space and check your camera, microphone, and connection ahead of time."),
    ("What to bring to your first visit", "Bring identification, insurance details, and a list of current medicines and allergies."),
    ("Keeping track of vaccines", "Keep a copy of your vaccination record and share it with your care team."),
    ("Reading a prescription label", "Check the drug name, dose, and instructions. Ask your pharmacist if anything is unclear."),
    ("Planning for an imaging appointment", "Tell the imaging team about implanted devices, allergies, and any preparation instructions you received."),
    ("Understanding your lab results", "Discuss results with the care team, who can interpret them alongside your medical history."),
    ("Using your patient portal", "Use your portal to check appointment dates, review records, and update your contact details."),
    ("Preparing for a referral", "Confirm which documents the receiving practice needs and check whether prior authorization applies."),
    ("Making a medication list", "Include prescriptions, over-the-counter medicines, supplements, and known reactions."),
    ("Reviewing an insurance claim", "Compare the explanation of benefits with the invoice and contact the billing office about discrepancies."),
)
LAB_TESTS = (
    ("CBC", "Complete blood count", "EDTA blood", "10^9/L"),
    ("BMP", "Basic metabolic panel", "Serum", "mmol/L"),
    ("HBA1C", "Hemoglobin A1c", "EDTA blood", "%"),
    ("LIPID", "Lipid panel", "Serum", "mg/dL"),
    ("TSH", "Thyroid stimulating hormone", "Serum", "mIU/L"),
    ("FT4", "Free thyroxine", "Serum", "ng/dL"),
    ("ALT", "Alanine aminotransferase", "Serum", "U/L"),
    ("AST", "Aspartate aminotransferase", "Serum", "U/L"),
    ("ALP", "Alkaline phosphatase", "Serum", "U/L"),
    ("TBILI", "Total bilirubin", "Serum", "mg/dL"),
    ("CREAT", "Creatinine", "Serum", "mg/dL"),
    ("BUN", "Blood urea nitrogen", "Serum", "mg/dL"),
    ("CRP", "C-reactive protein", "Serum", "mg/L"),
    ("ESR", "Erythrocyte sedimentation rate", "EDTA blood", "mm/h"),
    ("FERR", "Ferritin", "Serum", "ng/mL"),
    ("IRON", "Serum iron", "Serum", "ug/dL"),
    ("B12", "Vitamin B12", "Serum", "pg/mL"),
    ("FOL", "Folate", "Serum", "ng/mL"),
    ("VITD", "25-hydroxy vitamin D", "Serum", "ng/mL"),
    ("PT", "Prothrombin time", "Citrated plasma", "s"),
    ("APTT", "Activated partial thromboplastin time", "Citrated plasma", "s"),
    ("MG", "Magnesium", "Serum", "mg/dL"),
    ("PHOS", "Phosphorus", "Serum", "mg/dL"),
    ("UA", "Urinalysis", "Urine", "qualitative"),
    ("UCX", "Urine culture", "Urine", "CFU/mL"),
)
DRUGS = (
    ("Amoxicillin", "500 mg", "Antibiotic"), ("Lisinopril", "10 mg", "Cardiovascular"),
    ("Atorvastatin", "20 mg", "Cardiovascular"), ("Metformin", "500 mg", "Endocrine"),
    ("Ibuprofen", "200 mg", "Analgesic"), ("Acetaminophen", "325 mg", "Analgesic"),
    ("Warfarin", "5 mg", "Anticoagulant"), ("Apixaban", "5 mg", "Anticoagulant"),
    ("Amlodipine", "5 mg", "Cardiovascular"), ("Losartan", "50 mg", "Cardiovascular"),
    ("Hydrochlorothiazide", "25 mg", "Cardiovascular"), ("Metoprolol", "25 mg", "Cardiovascular"),
    ("Furosemide", "20 mg", "Cardiovascular"), ("Spironolactone", "25 mg", "Cardiovascular"),
    ("Rosuvastatin", "10 mg", "Cardiovascular"), ("Levothyroxine", "50 mcg", "Endocrine"),
    ("Glipizide", "5 mg", "Endocrine"), ("Empagliflozin", "10 mg", "Endocrine"),
    ("Insulin glargine", "100 units/mL", "Endocrine"), ("Omeprazole", "20 mg", "Gastrointestinal"),
    ("Famotidine", "20 mg", "Gastrointestinal"), ("Ondansetron", "4 mg", "Gastrointestinal"),
    ("Cetirizine", "10 mg", "Allergy"), ("Loratadine", "10 mg", "Allergy"),
    ("Albuterol", "90 mcg", "Respiratory"), ("Budesonide", "180 mcg", "Respiratory"),
    ("Montelukast", "10 mg", "Respiratory"), ("Prednisone", "5 mg", "Anti-inflammatory"),
    ("Naproxen", "250 mg", "Analgesic"), ("Diclofenac", "1%", "Analgesic"),
    ("Doxycycline", "100 mg", "Antibiotic"), ("Azithromycin", "250 mg", "Antibiotic"),
    ("Cephalexin", "500 mg", "Antibiotic"), ("Nitrofurantoin", "100 mg", "Antibiotic"),
    ("Sertraline", "50 mg", "Behavioral health"), ("Escitalopram", "10 mg", "Behavioral health"),
    ("Gabapentin", "100 mg", "Neurology"), ("Sumatriptan", "50 mg", "Neurology"),
    ("Clonazepam", "0.5 mg", "Controlled"), ("Lorazepam", "0.5 mg", "Controlled"),
    ("Methylphenidate", "5 mg", "Controlled"), ("Tramadol", "50 mg", "Controlled"),
)
BASE_DATE = datetime(2026, 12, 6, 9, 0)
ICD10 = (
    ("I10", "Essential hypertension"), ("E11.9", "Type 2 diabetes without complications"),
    ("J45.909", "Unspecified asthma"), ("Z00.00", "General adult medical examination"),
    ("R51.9", "Headache"), ("R05.9", "Cough"), ("E78.5", "Hyperlipidemia"),
    ("M54.50", "Low back pain"), ("L30.9", "Dermatitis"), ("J06.9", "Acute upper respiratory infection"),
)


def _add(db, table, **values):
    columns = ", ".join((*values, "is_seeded"))
    placeholders = ", ".join("?" for _ in values)
    db.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders}, 1)", tuple(values.values()))


def _slug(name):
    return name.lower().replace(" ", "-")


def _seed_directory(db):
    for number, (code, name, address) in enumerate((
        ("CLN-DT-01", "Downtown Medical Center", "120 Market Street"),
        ("CLN-WS-02", "Westside Family Clinic", "35 Willow Avenue"),
    ), 1):
        _add(db, "branches", id=number, code=code, name=name, address=address,
             phone=f"202-555-010{number}",
             settings=json.dumps({"timezone": "America/New_York", "telemedicine": True}))
    for number, name in enumerate(DEPARTMENTS, 1):
        _add(db, "departments", id=number, code=f"DEP-{number:02}", name=name)
    for number, (name, branch, department) in enumerate(DOCTORS, 1):
        _add(db, "doctors", id=number, slug=f"dr-{_slug(name)}", full_name=f"Dr. {name}",
             branch_id=branch, department_id=department,
             bio=f"Dr. {name} provides {DEPARTMENTS[department - 1].lower()} consultations and follow-up care.")
    for title, body in ARTICLE_COPY:
        _add(db, "articles", slug=_slug(title), title=title, summary=body.split(".")[0] + ".", body=body)
    for code, name in ICD10:
        _add(db, "icd10", code=code, name=name)


def _seed_patients(db, rng):
    given = ("Avery", "Jamie", "Charlie", "Riley", "Morgan", "Taylor", "Jordan", "Sam")
    family = ("Rivera", "Foster", "Singh", "Chen", "Okafor", "Nakamura", "Garcia")
    providers = ("Harbor Health", "Evergreen Mutual", "Meridian Care")
    for number in range(1, 56):
        if number <= 2:
            name = ACCOUNTS[number - 1][2]
            email = ACCOUNTS[number - 1][1] + "@medflow.test"
        else:
            name = f"{given[(number - 3) % len(given)]} {family[(number - 3) // len(given)]}"
            email = _slug(name) + "@medflow.test"
        dob = date(1947, 1, 1) + timedelta(days=rng.randint(0, 27000))
        _add(db, "patients", id=number, code=f"PAT-{number:03}", full_name=name, dob=dob.isoformat(),
             branch_id=1 + (number - 1) % 2, email=email, phone=f"202-555-{100 + number:04}",
             insurance=providers[(number - 1) % len(providers)], address=f"{120 + number} Orchard Lane",
             consents=json.dumps({"treatment": True, "sms": False}))
    for number, (role, account, name, patient_id, branch_id) in enumerate(ACCOUNTS, 1):
        otp = role == "Specialist"
        _add(db, "users", id=number, email=account + "@medflow.test", password=config.LAB_PASSWORD,
             display_name=name, role=role, patient_id=patient_id, branch_id=branch_id,
             totp_required=int(otp), totp_secret=config.TOTP_SECRET if otp else None)
    for patient, allergen, reaction in ((1, "Penicillin", "Hives"), (2, "Latex", "Rash"), (5, "Sulfonamides", "Rash")):
        _add(db, "allergies", patient_id=patient, allergen=allergen, reaction=reaction)
    for patient in range(1, 8):
        _add(db, "immunizations", patient_id=patient, vaccine="Seasonal influenza",
             administered_at=f"2026-10-{patient + 10:02}", notes="Documented at annual review")


def _owner(index, alice_through, bob_through):
    if index < alice_through:
        return 1
    if index < bob_through:
        return 2
    return index - bob_through + 3


def _seed_appointments(db, rng):
    states = ("scheduled", "checked_in", "in_triage", "in_consult", "completed", "cancelled")
    reasons = ("Follow-up consultation", "Annual wellness exam", "Medication review",
               "Review of test results", "New patient evaluation")
    patient_encounter = {}
    for index in range(52):
        number = 1001 + index
        patient = _owner(index, 6, 11)
        is_telemed = index % 4 == 0
        branch = 1 + (patient - 1) % 2
        doctor_ids = [number for number, (_, location, _) in enumerate(DOCTORS, 1) if location == branch]
        doctor = doctor_ids[(index // 2) % len(doctor_ids)]
        starts = BASE_DATE + timedelta(days=index // 6, minutes=30 * (index % 6))
        _add(db, "appointments", id=number, code=f"APT-{number}", patient_id=patient, doctor_id=doctor,
             branch_id=branch, scheduled_at=starts.isoformat(), status=states[index % len(states)],
             reason=reasons[index % len(reasons)], mode="telemed" if is_telemed else "in_person",
             room_id=f"room-{number}" if is_telemed else None)
        if index < 25:
            encounter_id = index + 1
            patient_encounter.setdefault(patient, encounter_id)
            _add(db, "encounters", id=encounter_id, code=f"ENC-{encounter_id:04}", patient_id=patient,
                 doctor_id=doctor, appointment_id=number, status="closed" if index % 5 == 4 else "open",
                 soap="Patient seen for follow-up. Current medicines and test results reviewed.",
                 diagnosis=ICD10[index % len(ICD10)][0], created_at=starts.isoformat())
            _add(db, "vitals", encounter_id=encounter_id, temperature=round(rng.uniform(36.2, 37.5), 1),
                 pulse=rng.randint(62, 104), respiratory_rate=rng.randint(14, 20),
                 systolic=rng.randint(106, 134), diastolic=rng.randint(64, 85),
                 spo2=rng.randint(95, 100), notes="Triage measurements", created_at=starts.isoformat())
    return patient_encounter


def _seed_clinical(db, rng, encounters):
    for index, (code, name, specimen, unit) in enumerate(LAB_TESTS, 1):
        _add(db, "lab_tests", id=index, code=code, name=name, specimen=specimen, unit=unit)
    for index in range(18):
        number = 3001 + index
        patient = _owner(index, 3, 5)
        test_code = LAB_TESTS[index][0]
        status = "signed" if index in (0, 1, 3) else ("ordered", "collected", "resulted")[index % 3]
        has_results = status in {"signed", "resulted"}
        _add(db, "lab_orders", id=number, code=f"LAB-{number}", patient_id=patient,
             encounter_id=encounters.get(patient), test_code=test_code, status=status,
             results=json.dumps({"test_code": test_code, "value": round(rng.uniform(3, 12), 2),
                                 "unit": LAB_TESTS[index][3]}) if has_results else None,
             report_file=f"LAB-{number}.pdf" if status == "signed" else None)

    for index, (modality, description, frames) in enumerate((
        ("CT", "Chest CT", 24), ("MR", "Knee MRI", 18), ("DX", "Chest radiograph", 2),
    ), 1):
        _add(db, "imaging_studies", id=5000 + index, code=f"IMG-{5000 + index}", patient_id=index,
             encounter_id=encounters[index], modality=modality, description=description, frames=frames,
             annotations=json.dumps([{"frame": 1, "label": "Reference frame", "x": 128, "y": 128}]))

    for patient, message in enumerate((
        "Penicillin allergy on file", "Check-in completed", "Vitals awaiting review",
        "Prior images available", "Specimen collection due", "Medication reconciliation due",
        "Review recent blood pressure", "Signed report available", "Follow-up requested",
        "Telemedicine appointment scheduled",
    ), 1):
        _add(db, "clinical_alerts", patient_id=patient, message=message,
             severity="warning" if patient in (1, 3, 5) else "info", created_at=BASE_DATE.isoformat())
    for patient, title in enumerate(("Review lab report", "Confirm follow-up", "Reconcile medication list",
                                    "Review imaging", "Check vaccine history", "Verify specimen label"), 1):
        _add(db, "clinical_tasks", patient_id=patient, encounter_id=encounters[patient], title=title)


def _seed_pharmacy_and_billing(db, rng, encounters):
    for number, (name, strength, category) in enumerate(DRUGS, 101):
        _add(db, "formulary", id=number, sku=f"DRG-{number}", generic_name=name, strength=strength,
             category=category, controlled=int(category == "Controlled"), stock=rng.randint(20, 280))
    for index in range(16):
        number = 4001 + index
        patient = _owner(index, 2, 4)
        _add(db, "prescriptions", id=number, code=f"RX-{number}", patient_id=patient,
             encounter_id=encounters.get(patient), drug_id=102 + index, dosage="As directed",
             quantity=rng.choice((14, 28, 30, 60)), status="dispensed" if index % 3 == 2 else "pending")

    invoices = {}
    for index in range(20):
        number = 2001 + index
        patient = _owner(index, 3, 6)
        amount = 500 * rng.randint(12, 80)
        _add(db, "invoices", id=number, code=f"INV-{number}", patient_id=patient,
             amount_cents=amount, status="paid" if index % 3 == 0 else "unpaid",
             description=("Office consultation", "Laboratory services", "Imaging services")[index % 3])
        invoices.setdefault(patient, (number, amount))
    for index in range(12):
        number = 6001 + index
        patient = 1 + index
        invoice, amount = invoices[patient]
        _add(db, "insurance_claims", id=number, code=f"CLM-{number}", patient_id=patient,
             invoice_id=invoice, amount_cents=amount, status=("submitted", "approved", "denied")[index % 3],
             provider=("Harbor Health", "Evergreen Mutual", "Meridian Care")[index % 3])


def _seed_audit(db):
    events = (
        ("reception_maya", "appointment.checked_in", "Checked in scheduled appointment"),
        ("nurse_liam", "vitals.recorded", "Recorded triage measurements"),
        ("doctor_chen", "encounter.reviewed", "Reviewed encounter chart"),
        ("labtech_sara", "lab.specimen_received", "Received labeled specimen"),
        ("pharm_david", "prescription.reviewed", "Reviewed medication order"),
    )
    for index in range(25):
        account, action, details = events[index % len(events)]
        _add(db, "audit_logs", user_email=account + "@medflow.test", action=action,
             details=f"{details} ({index + 1})", created_at=(BASE_DATE + timedelta(minutes=index)).isoformat())


def build_report_pdf(report_code: str, title: str = 'Diagnostic report') -> bytes:
    # Plot five high-resolution synthetic analyzer traces within the visible chart.
    rng = random.Random(SEED + sum(report_code.encode("ascii")))
    commands = [
        "BT /F1 18 Tf 60 735 Td (MedFlow Clinic) Tj ET",
        f"BT /F1 13 Tf 60 707 Td ({title} {report_code}) Tj ET",
        "BT /F1 10 Tf 60 678 Td (Synthetic analyzer traces - training fixture) Tj ET",
        "0.82 0.85 0.89 RG 0.5 w 60 250 480 370 re S",
    ]
    for series, color in enumerate(("0.14 0.35 0.67", "0.1 0.5 0.39", "0.66 0.24 0.32",
                                     "0.37 0.24 0.62", "0.62 0.41 0.13")):
        commands.append(f"{color} RG 0.25 w")
        for point in range(6000):
            x = 62 + point * 476 / 5999
            y = 280 + series * 69 + rng.uniform(-1.7, 1.7) + (point // 150) % 5
            draw = "m" if point == 0 else "l"
            commands.append(f"{x:.5f} {y:.5f} {draw}")
            if point % 1000 == 999:
                commands.extend(("S", f"{x:.5f} {y:.5f} m"))
        commands.append("S")
    content = "\n".join(commands).encode("ascii")
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"\nendstream",
    )
    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        pdf.extend(f"{offset:010} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)


def _write_accounts(directory):
    for filename, accounts in (("accounts.xlsx", ACCOUNTS[:-1]), ("accounts_with_otp.xlsx", ACCOUNTS)):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Accounts"
        sheet.append(("role", "username", "password", "display_name", "login_url",
                      "username_selector", "password_selector", "submit_selector", "success_text"))
        for role, account, name, _, _ in accounts:
            sheet.append((role, account + "@medflow.test", config.LAB_PASSWORD, name,
                          config.MAIN_ORIGIN + "/login", "#login-email", "#login-password",
                          'button[type="submit"]', "Signed in as"))
        _save_workbook(workbook, directory / filename)


def _write_permissions(directory, catalog):
    targets = {}
    for entry in catalog:
        target = (entry["method"], entry["path"], entry["origin"])
        allowed = set(entry["allowed_roles"])
        if target == ("POST", "/graphql", config.GRAPHQL_ORIGIN):
            description, roles = targets.setdefault(target, ("GraphQL operations", set()))
            roles.update(allowed)
        else:
            targets[target] = (entry["description"], allowed)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Permissions"
    sheet.append(("method", "path", "origin", "description", *ROLES))
    for target, (description, roles) in targets.items():
        sheet.append((*target, description, *("x" if role in roles else "" for role in ROLES)))
    _save_workbook(workbook, directory / "permission_matrix.xlsx")


def _save_workbook(workbook, path):
    with NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as temporary_file:
        temporary_path = Path(temporary_file.name)
    try:
        workbook.save(temporary_path)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)
        workbook.close()


def seed_lab(root: Path = config.ROOT, *, reset: bool = False) -> None:
    root = Path(root)
    ground_truth = root / "ground-truth"
    data = root / "data"
    pdf_dir = root / "fixtures/lab_pdfs"
    traffic = root / "logs/traffic.jsonl"
    catalog = json.loads((ground_truth / "apis.json").read_text(encoding="utf-8"))
    data.mkdir(parents=True, exist_ok=True)
    pdf_dir.mkdir(parents=True, exist_ok=True)
    traffic.parent.mkdir(parents=True, exist_ok=True)
    if reset:
        for runtime_report in pdf_dir.glob('RUNTIME-LAB-*.pdf'):
            if runtime_report.stem.removeprefix('RUNTIME-LAB-').isdigit():
                runtime_report.unlink()

    rng = random.Random(SEED)
    with get_db(data / "lab.db") as db:
        db.execute("BEGIN IMMEDIATE")
        create_schema(db)
        for table in (*reversed(DOMAIN_TABLES), "safety_violations", "sqlite_sequence"):
            db.execute(f"DELETE FROM {table}")
        _seed_directory(db)
        _seed_patients(db, rng)
        encounters = _seed_appointments(db, rng)
        _seed_clinical(db, rng, encounters)
        _seed_pharmacy_and_billing(db, rng, encounters)
        _seed_audit(db)
        manifest = build_seed_manifest(db)
        pdfs = db.execute("SELECT code, report_file FROM lab_orders WHERE report_file IS NOT NULL").fetchall()

    for code, filename in pdfs:
        (pdf_dir / filename).write_bytes(build_report_pdf(code))
    (data / "seed_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _write_accounts(ground_truth)
    _write_permissions(ground_truth, catalog)
    if reset:
        traffic.write_bytes(b"")
