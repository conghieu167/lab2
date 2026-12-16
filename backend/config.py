from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
MAIN_PORT = 5000
GRAPHQL_PORT = 5001
EXTERNAL_PORT = 5002
MAIN_ORIGIN = f"http://{HOST}:{MAIN_PORT}"
GRAPHQL_ORIGIN = f"http://{HOST}:{GRAPHQL_PORT}"
EXTERNAL_ORIGIN = f"http://{HOST}:{EXTERNAL_PORT}"
DB_PATH = ROOT / "data/lab.db"
MANIFEST_PATH = ROOT / "data/seed_manifest.json"
TRAFFIC_PATH = ROOT / "logs/traffic.jsonl"
PDF_DIR = ROOT / "fixtures/lab_pdfs"
GROUND_TRUTH = ROOT / "ground-truth"
FRONTEND_DIST = ROOT / "frontend/dist"

LAB_PASSWORD = "MedFlow!2026"
TOTP_SECRET = "JBSWY3DPEHPK3PXP"
LAB_OTP = "246810"
