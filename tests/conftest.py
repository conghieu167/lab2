import shutil
import pytest
from backend import config
from backend.seed import seed_lab

@pytest.fixture(autouse=True)
def isolated_api_database(request, tmp_path, monkeypatch):
    if request.module.__name__ not in ('test_api_contract', 'test_security_and_traps'):
        return
    ground = tmp_path / 'ground-truth'
    ground.mkdir()
    shutil.copyfile(config.ROOT / 'ground-truth/apis.json', ground / 'apis.json')
    seed_lab(tmp_path)
    monkeypatch.setattr(config, 'DB_PATH', tmp_path / 'data/lab.db')
    from backend import app_main, logger
    monkeypatch.setattr(app_main, 'PDF_DIR', tmp_path / 'fixtures/lab_pdfs')
    monkeypatch.setattr(logger, 'TRAFFIC_PATH', tmp_path / 'logs/traffic.jsonl')
