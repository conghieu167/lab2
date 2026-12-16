"""Cross-origin imaging viewer and local mock identity provider."""
import secrets
import time
from html import escape
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from backend.auth import authorize, current_user, public_user
from backend.app_main import one, rows
from backend.db import get_db
from backend.logger import log_request

app = FastAPI(title='MedFlow Imaging and SSO')
app.add_middleware(CORSMiddleware, allow_origins=['http://127.0.0.1:5000','http://127.0.0.1:5002'], allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

@app.middleware('http')
async def traffic(request, call_next):
    start = time.monotonic(); body = await request.body(); user = current_user(request)
    response = await call_next(request)
    log_request(5002,request.method,request.url.path,response.status_code,(time.monotonic()-start)*1000,user,payload=body)
    return response

@app.get('/viewer/dicom/{study_id}', response_class=HTMLResponse)
async def viewer(study_id: int, request: Request):
    one('imaging_studies',study_id)
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>MedFlow DICOM Viewer</title>
  <style>
    body { margin: 0; padding: 1rem; font: 14px system-ui, sans-serif; background: #101a22; color: #ecf4f7; }
    h1 { margin: 0; font-size: 1.15rem; }
    p { margin: .5rem 0; }
    svg { display: block; margin: auto; width: min(100%, 440px); max-height: 48vh; background: #030609; border-radius: 6px; }
    svg[hidden] { display: none; }
    .controls { display: flex; flex-wrap: wrap; align-items: center; gap: .55rem; margin-top: .75rem; }
    label { display: flex; flex: 1 1 8rem; align-items: center; gap: .45rem; }
    input { flex: 1 1 auto; min-width: 3rem; accent-color: #75d6cd; }
    button { padding: .3rem .55rem; font: inherit; }
    #annotations { min-height: 1.4em; }
  </style>
</head>
<body data-study-id="__STUDY_ID__">
  <h1>DICOM study __STUDY_ID__</h1>
  <p id="metadata">Synthetic training imagery</p>
  <p id="status" role="status">Loading study…</p>
  <svg id="image" viewBox="0 0 256 256" role="img" aria-label="Synthetic imaging slice" hidden>
    <defs>
      <radialGradient id="tissue">
        <stop offset="0" stop-color="#69737a"/>
        <stop offset=".8" stop-color="#3a434a"/>
        <stop offset="1" stop-color="#99a5a9"/>
      </radialGradient>
    </defs>
    <ellipse id="outline" cx="128" cy="130" rx="102" ry="85" fill="url(#tissue)"/>
    <ellipse id="left-detail" cx="85" cy="127" rx="37" ry="55" fill="#19232b" stroke="#839498"/>
    <ellipse id="right-detail" cx="171" cy="127" rx="37" ry="55" fill="#19232b" stroke="#839498"/>
    <ellipse id="center-detail" cx="128" cy="168" rx="19" ry="15" fill="#bfc5c6" stroke="#69737a" stroke-width="5"/>
    <g id="markers" fill="none" stroke="#75d6cd" stroke-width="2"></g>
  </svg>
  <div class="controls">
    <button id="previous" type="button" disabled>Previous</button>
    <label for="frame">Frame <input id="frame" type="range" min="1" max="1" value="1" disabled></label>
    <output id="position" for="frame">—</output>
    <button id="next" type="button" disabled>Next</button>
  </div>
  <p id="annotations" aria-live="polite"></p>
  <script>
    const element = id => document.getElementById(id);
    const studyId = document.body.dataset.studyId;
    const imaging = '__EXTERNAL_PREFIX__/api/v2/imaging/' + studyId;
    const slider = element('frame');
    const previous = element('previous');
    const next = element('next');
    const status = element('status');
    const annotationList = element('annotations');
    const image = element('image');
    let frameCount = 1;
    let frame = 1;
    let studyAnnotations = [];

    function showFrame(index) {
      frame = Math.max(1, Math.min(frameCount, index));
      slider.value = String(frame);
      element('position').textContent = frame + ' / ' + frameCount;
      previous.disabled = frame === 1;
      next.disabled = frame === frameCount;

      const slice = (frame - 1) / Math.max(1, frameCount - 1);
      const crossSection = Math.sin(slice * Math.PI);
      element('outline').setAttribute('ry', String(63 + 23 * crossSection));
      element('left-detail').setAttribute('rx', String(18 + 22 * crossSection));
      element('right-detail').setAttribute('rx', String(18 + 20 * crossSection));
      element('right-detail').setAttribute('cy', String(112 + 32 * slice));
      element('center-detail').setAttribute('ry', String(10 + 12 * slice));
      image.setAttribute('aria-label', 'Synthetic imaging slice ' + frame + ' of ' + frameCount);

      const markers = element('markers');
      markers.replaceChildren();
      const active = studyAnnotations.filter(annotation => Number(annotation.frame) === frame);
      for (const annotation of active) {
        const x = Number(annotation.x);
        const y = Number(annotation.y);
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
        const marker = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        marker.setAttribute('cx', String(x));
        marker.setAttribute('cy', String(y));
        marker.setAttribute('r', '8');
        markers.append(marker);
      }
      annotationList.textContent = active.map(annotation => annotation.label).filter(Boolean).join(' · ');
    }

    slider.addEventListener('input', () => showFrame(slider.valueAsNumber));
    previous.addEventListener('click', () => showFrame(frame - 1));
    next.addEventListener('click', () => showFrame(frame + 1));

    async function readJson(resource) {
      const response = await fetch(imaging + '/' + resource);
      if (!response.ok) throw new Error(resource + ' returned HTTP ' + response.status);
      return response.json();
    }

    async function loadStudy() {
      try {
        const [metadata, annotations] = await Promise.all([readJson('metadata'), readJson('annotations')]);
        if (!Number.isSafeInteger(metadata.frames) || metadata.frames < 1 || !Array.isArray(annotations.annotations)) {
          throw new Error('Invalid study data');
        }
        frameCount = metadata.frames;
        studyAnnotations = annotations.annotations;
        slider.max = String(frameCount);
        slider.disabled = frameCount === 1;
        element('metadata').textContent = [metadata.modality, metadata.description, 'Synthetic training imagery']
          .filter(Boolean).join(' · ');
        showFrame(1);
        image.removeAttribute('hidden');
        status.textContent = 'Study loaded';
        if (parent !== window) {
          parent.postMessage({ type: 'dicom-loaded', metadata, annotations }, '__EXTERNAL_PREFIX__' ? window.location.origin : 'http://127.0.0.1:5000');
        }

        let prefetched = 0;
        window.setInterval(() => {
          prefetched = prefetched % frameCount + 1;
          void fetch(imaging + '/tile-prefetch?frame=' + prefetched).catch(() => {});
        }, 3000);
      } catch (error) {
        status.textContent = 'Unable to load study. ' + error.message;
      }
    }

    void loadStudy();
  </script>
</body>
</html>""".replace('__STUDY_ID__', str(study_id)).replace('__EXTERNAL_PREFIX__', request.scope.get('root_path', ''))


def imaging_user(request):
    user = current_user(request)
    if user and user['role'] not in ('Doctor', 'Nurse', 'LabTech', 'ClinicAdmin'):
        raise HTTPException(403, 'Forbidden')

@app.get('/api/v2/imaging/{study_id}/metadata')
async def metadata(study_id: int, request: Request):
    imaging_user(request)
    return one('imaging_studies',study_id)

@app.get('/api/v2/imaging/{study_id}/annotations')
async def annotations(study_id: int, request: Request):
    import json
    imaging_user(request)
    study=one('imaging_studies',study_id)
    return {'study_id':study_id,'annotations':json.loads(study.get('annotations') or '[]')}

@app.get('/api/v2/imaging/{study_id}/tile-prefetch')
async def tile(study_id: int, frame: int = 0):
    one('imaging_studies',study_id)
    return {'study_id':study_id,'frame':frame,'cached':True}

@app.get('/sso/authorize')
async def authorize(request: Request): return RedirectResponse(request.scope.get('root_path', '') + '/sso/login', status_code=303)

@app.get('/sso/login', response_class=HTMLResponse)
async def login_page():
    return '''<!doctype html><html><head><title>MedFlow SSO</title></head><body><h1>Sign in to MedFlow SSO</h1><form method="post"><label>Email <input name="email" type="email" required></label><label>Password <input name="password" type="password" required></label><button type="submit">Sign in</button></form></body></html>'''

@app.post('/sso/login')
async def login(request: Request):
    form=await request.form()
    matches=rows('SELECT * FROM users WHERE email=? AND password=?',(form.get('email'),form.get('password')))
    if not matches: raise HTTPException(401,'Invalid credentials')
    if matches[0]['totp_required']: raise HTTPException(403,'Specialist requires OTP login')
    code=secrets.token_urlsafe(32)
    with get_db() as db:
        db.execute("INSERT INTO sso_codes (code,user_id,expires_at,used) VALUES (?,?,strftime('%s','now')+300,0)",(code,matches[0]['id']))
    origin = f"{request.url.scheme}://{request.headers['host']}" if request.scope.get('root_path') else 'http://127.0.0.1:5000'
    return RedirectResponse(origin + '/sso-callback?code='+code,status_code=303)

@app.post('/sso/token')
async def token(request: Request):
    form = await request.form()
    code = form.get('code')
    with get_db() as db:
        row = db.execute("UPDATE sso_codes SET used=1 WHERE code=? AND used=0 AND expires_at > strftime('%s','now') RETURNING user_id",(code,)).fetchone()
        if not row: raise HTTPException(400,'Invalid or expired code')
        value=secrets.token_urlsafe(32)
        db.execute("INSERT INTO sso_tokens (token,user_id,expires_at) VALUES (?,?,strftime('%s','now')+3600)",(value,row['user_id']))
    return {'access_token':value,'token_type':'Bearer','expires_in':3600}

@app.get('/sso/userinfo')
async def userinfo(request: Request):
    token = request.headers.get('authorization','').removeprefix('Bearer ').strip()
    with get_db() as db:
        row=db.execute("SELECT u.* FROM sso_tokens t JOIN users u ON u.id=t.user_id WHERE t.token=? AND t.expires_at > strftime('%s','now')",(token,)).fetchone()
    if not row: raise HTTPException(401,'Invalid token')
    return public_user(row)

