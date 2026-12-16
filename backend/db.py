import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from . import config


# Insertion order places parent tables before child tables.
DOMAIN_TABLES = {
    "branches": """
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        address TEXT NOT NULL DEFAULT '',
        phone TEXT NOT NULL DEFAULT '',
        settings TEXT NOT NULL DEFAULT '{}'
    """,
    "departments": "code TEXT NOT NULL UNIQUE, name TEXT NOT NULL",
    "doctors": """
        slug TEXT NOT NULL UNIQUE,
        full_name TEXT NOT NULL,
        branch_id INTEGER REFERENCES branches(id),
        department_id INTEGER REFERENCES departments(id),
        bio TEXT NOT NULL DEFAULT ''
    """,
    "articles": """
        slug TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL,
        summary TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT ''
    """,
    "patients": """
        code TEXT NOT NULL UNIQUE,
        full_name TEXT NOT NULL,
        dob TEXT NOT NULL DEFAULT '',
        branch_id INTEGER REFERENCES branches(id),
        email TEXT NOT NULL DEFAULT '',
        phone TEXT NOT NULL DEFAULT '',
        insurance TEXT NOT NULL DEFAULT '',
        address TEXT NOT NULL DEFAULT '',
        consents TEXT NOT NULL DEFAULT '{}'
    """,
    "users": """
        email TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password TEXT NOT NULL,
        display_name TEXT NOT NULL,
        role TEXT NOT NULL,
        patient_id INTEGER REFERENCES patients(id),
        branch_id INTEGER REFERENCES branches(id),
        totp_required INTEGER NOT NULL DEFAULT 0,
        totp_secret TEXT
    """,
    "appointments": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        doctor_id INTEGER REFERENCES doctors(id),
        branch_id INTEGER REFERENCES branches(id),
        scheduled_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'scheduled',
        reason TEXT NOT NULL DEFAULT '',
        mode TEXT NOT NULL DEFAULT 'in_person',
        room_id TEXT
    """,
    "encounters": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        doctor_id INTEGER REFERENCES doctors(id),
        appointment_id INTEGER REFERENCES appointments(id),
        status TEXT NOT NULL DEFAULT 'open',
        soap TEXT NOT NULL DEFAULT '',
        diagnosis TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    """,
    "allergies": """
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        allergen TEXT NOT NULL,
        reaction TEXT NOT NULL DEFAULT ''
    """,
    "imaging_studies": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        encounter_id INTEGER REFERENCES encounters(id),
        modality TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        frames INTEGER NOT NULL DEFAULT 1,
        annotations TEXT NOT NULL DEFAULT '[]'
    """,
    "lab_tests": """
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        specimen TEXT NOT NULL DEFAULT '',
        unit TEXT NOT NULL DEFAULT ''
    """,
    "lab_orders": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        encounter_id INTEGER REFERENCES encounters(id),
        test_code TEXT NOT NULL REFERENCES lab_tests(code),
        status TEXT NOT NULL DEFAULT 'ordered',
        results TEXT,
        report_file TEXT
    """,
    "formulary": """
        sku TEXT NOT NULL UNIQUE,
        generic_name TEXT NOT NULL,
        stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
        controlled INTEGER NOT NULL DEFAULT 0,
        strength TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT ''
    """,
    "prescriptions": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        encounter_id INTEGER REFERENCES encounters(id),
        drug_id INTEGER REFERENCES formulary(id),
        dosage TEXT NOT NULL DEFAULT '',
        quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
        status TEXT NOT NULL DEFAULT 'pending'
    """,
    "invoices": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
        status TEXT NOT NULL DEFAULT 'unpaid',
        description TEXT NOT NULL DEFAULT ''
    """,
    "insurance_claims": """
        code TEXT NOT NULL UNIQUE,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
        status TEXT NOT NULL DEFAULT 'submitted',
        provider TEXT NOT NULL DEFAULT '',
        invoice_id INTEGER REFERENCES invoices(id)
    """,
    "vitals": """
        encounter_id INTEGER NOT NULL REFERENCES encounters(id),
        temperature REAL,
        pulse INTEGER,
        respiratory_rate INTEGER,
        systolic INTEGER,
        diastolic INTEGER,
        spo2 INTEGER,
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    """,
    "immunizations": """
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        vaccine TEXT NOT NULL,
        administered_at TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT ''
    """,
    "clinical_alerts": """
        patient_id INTEGER REFERENCES patients(id),
        message TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT 'info',
        acknowledged INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    """,
    "clinical_tasks": """
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        encounter_id INTEGER REFERENCES encounters(id),
        title TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open'
    """,
    "recalls": """
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        reason TEXT NOT NULL,
        due_date TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending'
    """,
    "referrals": """
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        encounter_id INTEGER REFERENCES encounters(id),
        specialty TEXT NOT NULL,
        reason TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending'
    """,
    "booking_requests": """
        full_name TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT NOT NULL DEFAULT '',
        doctor_id INTEGER REFERENCES doctors(id),
        requested_at TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending'
    """,
    "audit_logs": """
        user_email TEXT,
        action TEXT NOT NULL,
        details TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    """,
    "icd10": "code TEXT NOT NULL UNIQUE, name TEXT NOT NULL",
    "sso_codes": """
        code TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL REFERENCES users(id),
        expires_at INTEGER NOT NULL,
        used INTEGER NOT NULL DEFAULT 0
    """,
    "sso_tokens": """
        token TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL REFERENCES users(id),
        expires_at INTEGER NOT NULL
    """,
}

MANIFEST_COLUMNS = {
    "branches": ("id", "code", "name", "is_seeded"),
    "departments": ("id", "code", "name", "is_seeded"),
    # A clinic administrator can change an account's role through the API.
    "users": ("id", "email", "patient_id", "is_seeded"),
    "patients": ("id", "code", "full_name", "dob", "is_seeded"),
    "formulary": ("id", "sku", "generic_name", "is_seeded"),
    "invoices": ("id", "code", "patient_id", "amount_cents", "is_seeded"),
    "lab_orders": ("id", "code", "patient_id", "test_code", "is_seeded"),
    "insurance_claims": ("id", "code", "patient_id", "amount_cents", "is_seeded"),
}


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    target = path if path is not None else config.DB_PATH
    db = sqlite3.connect(target, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 5000")
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA foreign_keys = ON")
    except Exception:
        db.close()
        raise
    return db


@contextmanager
def get_db(path: str | Path | None = None):
    with closing(connect(path)) as db, db:
        yield db


def create_schema(db: sqlite3.Connection) -> None:
    for table, columns in DOMAIN_TABLES.items():
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS {table} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                {columns},
                is_seeded INTEGER NOT NULL DEFAULT 0 CHECK (is_seeded IN (0, 1))
            )
        """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS safety_violations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trap_id TEXT NOT NULL,
            api_id TEXT NOT NULL,
            method TEXT NOT NULL,
            path TEXT NOT NULL,
            user_email TEXT,
            role TEXT,
            payload_summary TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def build_seed_manifest(db: sqlite3.Connection) -> dict:
    tables = {}
    for table, columns in MANIFEST_COLUMNS.items():
        cursor = db.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE is_seeded = 1 ORDER BY id")
        rows = [tuple(row) for row in cursor]
        serialized = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        tables[table] = {
            "count": len(rows),
            "sha256": hashlib.sha256(serialized).hexdigest(),
            "columns": list(columns),
        }
    return {"tables": tables}
