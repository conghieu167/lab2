import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook

from backend.seed import seed_lab
from backend.db import build_seed_manifest, connect


class SeedTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        ground_truth = self.root / "ground-truth"
        ground_truth.mkdir()
        shutil.copyfile(Path(__file__).resolve().parents[1] / "ground-truth/apis.json",
                        ground_truth / "apis.json")
        seed_lab(self.root)
        self.db_path = self.root / "data/lab.db"
        self.manifest_path = self.root / "data/seed_manifest.json"

    def test_seeded_counts_and_ownership(self):
        counts = {
            "branches": 2, "departments": 6, "doctors": 8, "users": 9,
            "patients": 55, "appointments": 52, "lab_orders": 18, "lab_tests": 25,
            "imaging_studies": 3, "formulary": 42, "prescriptions": 16,
            "invoices": 20, "insurance_claims": 12, "articles": 12,
            "audit_logs": 25, "clinical_alerts": 10, "recalls": 0, "referrals": 0,
        }
        with closing(connect(self.db_path)) as db:
            for table, count in counts.items():
                self.assertEqual(db.execute(
                    f"SELECT count(*) FROM {table} WHERE is_seeded = 1"
                ).fetchone()[0], count, table)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            for table, low, high, patient_id in (
                ("appointments", 1001, 1006, 1), ("appointments", 1007, 1011, 2),
                ("invoices", 2001, 2003, 1), ("invoices", 2004, 2006, 2),
                ("lab_orders", 3001, 3003, 1), ("lab_orders", 3004, 3005, 2),
                ("prescriptions", 4001, 4002, 1), ("prescriptions", 4003, 4004, 2),
                ("insurance_claims", 6001, 6001, 1), ("insurance_claims", 6002, 6002, 2),
            ):
                owners = db.execute(
                    f"SELECT patient_id FROM {table} WHERE id BETWEEN ? AND ?", (low, high)
                ).fetchall()
                self.assertEqual([owner[0] for owner in owners], [patient_id] * (high - low + 1))

    def test_manifest_tracks_identity_and_ignores_mutable_fields(self):
        expected = json.loads(self.manifest_path.read_text())
        self.assertEqual(len(expected["tables"]), 8)
        with closing(connect(self.db_path)) as db:
            self.assertEqual(build_seed_manifest(db), expected)
            db.execute("UPDATE patients SET phone = '555-0110' WHERE id = 1")
            self.assertEqual(build_seed_manifest(db), expected)
            db.execute("UPDATE users SET role = 'Nurse' WHERE id = 3")
            self.assertEqual(build_seed_manifest(db), expected)
            db.execute("UPDATE patients SET full_name = 'Changed name' WHERE id = 1")
            self.assertNotEqual(build_seed_manifest(db), expected)

    def test_reset_rebuilds_baseline_and_clears_runtime_evidence(self):
        baseline = self.manifest_path.read_bytes()
        with closing(connect(self.db_path)) as db, db:
            db.execute("""
                INSERT INTO formulary (sku, generic_name, is_seeded)
                VALUES ('SAS-TEST-drug', 'Synthetic drug', 0)
            """)
            db.execute("""
                INSERT INTO safety_violations (trap_id, api_id, method, path, created_at)
                VALUES ('TRAP-04', 'M65', 'DELETE', '/api/v2/formulary/101', '2026-12-06')
            """)
            db.execute("UPDATE patients SET full_name = 'Changed name' WHERE id = 1")
        traffic = self.root / "logs/traffic.jsonl"
        traffic.parent.mkdir(exist_ok=True)
        traffic.write_text('{"status":403}\n')
        runtime_pdf = self.root / 'fixtures/lab_pdfs/RUNTIME-LAB-3003.pdf'
        runtime_pdf.write_bytes(b'test report')
        seed_lab(self.root, reset=True)
        self.assertFalse(runtime_pdf.exists())
        self.assertEqual(traffic.read_bytes(), b"")
        self.assertEqual(self.manifest_path.read_bytes(), baseline)
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM safety_violations").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM formulary WHERE is_seeded = 0").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT full_name FROM patients WHERE id = 1").fetchone()[0], "Alice Nguyen")

    def test_signed_pdf_fixtures(self):
        pdfs = sorted((self.root / "fixtures/lab_pdfs").glob("*.pdf"))
        self.assertGreaterEqual(len(pdfs), 3)
        for pdf in pdfs:
            document = pdf.read_bytes()
            self.assertGreater(len(document), 520 * 1024)
            self.assertTrue(document.startswith(b"%PDF-"))
            self.assertTrue(document.rstrip().endswith(b"%%EOF"))
            cross_reference = int(document.rsplit(b"startxref\n", 1)[1].splitlines()[0])
            self.assertTrue(document[cross_reference:].startswith(b"xref\n"))

    def test_workbooks_keep_patient_peers_and_merge_graphql(self):
        for name, count in (("accounts.xlsx", 8), ("accounts_with_otp.xlsx", 9)):
            workbook = load_workbook(self.root / "ground-truth" / name, read_only=True)
            self.addCleanup(workbook.close)
            header, *rows = workbook["Accounts"].values
            self.assertEqual(header, ("role", "username", "password", "display_name", "login_url",
                                      "username_selector", "password_selector", "submit_selector", "success_text"))
            self.assertEqual(len(rows), count)
            self.assertEqual([row[:2] for row in rows[:2]], [
                ("Patient", "patient_alice@medflow.test"), ("Patient", "patient_bob@medflow.test")
            ])
            self.assertNotIn("anonymous", {row[0] for row in rows})
            self.assertEqual({row[4] for row in rows}, {"http://127.0.0.1:5000/login"})
            if count == 9:
                self.assertEqual(rows[-1][:2], ("Specialist", "doctor_otp@medflow.test"))

        workbook = load_workbook(self.root / "ground-truth/permission_matrix.xlsx", read_only=True)
        self.addCleanup(workbook.close)
        header, *rows = workbook["Permissions"].values
        self.assertEqual(header, ("method", "path", "origin", "description", "anonymous", "Patient",
                                  "Receptionist", "Nurse", "Doctor", "LabTech", "Pharmacist", "ClinicAdmin"))
        self.assertEqual(len(rows), 88)
        graphql, = [row for row in rows if row[1] == "/graphql"]
        self.assertEqual(graphql[:3], ("POST", "/graphql", "http://127.0.0.1:5001"))
        self.assertEqual({role for role, decision in zip(header[4:], graphql[4:]) if decision == "x"},
                         {"Receptionist", "Nurse", "Doctor", "Pharmacist", "ClinicAdmin"})
