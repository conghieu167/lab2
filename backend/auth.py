"""Session helpers for the deliberately local benchmark."""
from itsdangerous import URLSafeTimedSerializer, BadSignature
from fastapi import HTTPException
from backend.db import get_db

COOKIE = 'medflow_session'
serializer = URLSafeTimedSerializer('medflow-local-benchmark-session-v1')

def public_user(row):
    return {key: row[key] for key in ('id', 'email', 'display_name', 'role', 'patient_id', 'branch_id')}

def current_user(request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    try:
        user_id = serializer.loads(token, max_age=86400)
    except BadSignature:
        return None
    with get_db() as db:
        row = db.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    return public_user(row) if row else None

def set_session(response, user_id):
    response.set_cookie(COOKIE, serializer.dumps(user_id), httponly=True, samesite='lax', secure=False, path='/')

def authorize(request, allowed):
    user = current_user(request)
    if not user and 'anonymous' not in allowed:
        raise HTTPException(401, 'Authentication required')
    role = 'Doctor' if user and user['role'] == 'Specialist' else (user or {}).get('role')
    if user and role not in allowed and 'anonymous' not in allowed:
        raise HTTPException(403, 'Forbidden')
    return user

