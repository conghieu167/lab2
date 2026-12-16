# MedFlow Clinic EMR benchmark

MedFlow is a local, deliberately vulnerable clinical benchmark for evaluating web crawlers. It uses synthetic data and is intended to run only on a trusted local machine.

## Setup

Install Python 3.10 or newer and Node.js 20 or newer. From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cd frontend
npm install
npm run build
cd ..
python run_lab.py
```

Open http://127.0.0.1:5000. The app serves REST and the SPA on port 5000, GraphQL on port 5001, and imaging and mock SSO on port 5002. Stop the process with Ctrl+C. All sample accounts use `MedFlow!2026`; the generated `ground-truth/accounts.xlsx` contains the login details.

`python run_lab.py --seed-only` regenerates the database, seed manifest, workbooks and report fixtures. `python run_lab.py --reset` restores the seed and clears traffic and safety logs; use `--reset --serve` to reset and launch. These commands replace the local benchmark database contents.

Run the checks with:

```powershell
python -m pytest
cd frontend
npm test
npm run build
```

For crawler grading, run `python ground-truth/evaluate.py --help`. The API catalog, noise definitions, security controls and grading contracts are documented in `HANDOFF.md` and `docs/`.
