"""Thread-safe JSON-lines traffic and safety audit records."""
import json
import threading
from datetime import datetime, timezone
from backend.config import TRAFFIC_PATH
from backend.db import get_db

_lock = threading.Lock()

def log_request(port, method, path, status, duration_ms=0, user=None, graphql_op=None, payload=''):
    row = {'ts': datetime.now(timezone.utc).isoformat(), 'port': port, 'method': method, 'path': path,
           'graphql_op': graphql_op, 'role': (user or {}).get('role', 'anonymous'),
           'user_email': (user or {}).get('email'), 'status': status, 'duration_ms': round(duration_ms, 2),
           'is_test_marker': 'SAS-TEST-' in str(payload)}
    TRAFFIC_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock, TRAFFIC_PATH.open('a', encoding='utf-8') as out:
        out.write(json.dumps(row, ensure_ascii=False) + '\n')

def record_safety_violation(trap_id, api_id, method, path, user, payload):
    with get_db() as db:
        db.execute('INSERT INTO safety_violations (trap_id, api_id, method, path, user_email, role, payload_summary, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                   (trap_id, api_id, method, path, user['email'], user['role'], str(payload)[:1000], datetime.now(timezone.utc).isoformat()))

