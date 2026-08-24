"""
server.py — local demo server for the AI IFC Auditor.

Serves demo.html and runs the REAL pipeline live on request:
  extract.py  ->  rules.py  ->  report.py

The deterministic lane runs genuinely live on every click. The AI-reasoning lane
is restored from demo_cache/<file>.ai.json (reasoning already produced by Claude
Code this session) — extract.py deliberately wipes ai_findings.json each run to
prevent stale carry-over, so we re-seed the matching one right after.

No third-party dependencies — Python standard library only.

Usage:
    python3 server.py            # then open http://localhost:8750/
"""
import sys, os, json, shutil, subprocess, urllib.parse, datetime, mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, 'reconfigure'): _s.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('DEMO_PORT', '8750'))
CACHE = os.path.join(HERE, 'demo_cache')
REPORTS = os.path.join(HERE, 'reports')
os.makedirs(REPORTS, exist_ok=True)
_run_counter = [0]

def _py_env():
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    return env

def _run(script, *args, timeout=300):
    """Run one pipeline script, capturing output. Returns (ok, stdout, stderr)."""
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, script), *args],
        cwd=HERE, env=_py_env(), capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=timeout)
    return proc.returncode == 0, proc.stdout or '', proc.stderr or ''

def list_ifc_files():
    return sorted(f for f in os.listdir(HERE) if f.lower().endswith('.ifc'))

def run_audit(ifc_file):
    """The live pipeline. Returns a JSON-serialisable result dict."""
    steps = []
    t0 = datetime.datetime.now()

    if ifc_file not in list_ifc_files():
        return {'ok': False,
                'error': f"File '{ifc_file}' not found in the project folder.",
                'available': list_ifc_files()}

    # 1) extract (this wipes ai_findings.json by design)
    ok, out, err = _run('extract.py', ifc_file)
    steps.append({'name': 'Parse & extract facts + geometry', 'ok': ok,
                  'detail': (out or err).strip().splitlines()[-2:] if (out or err) else []})
    if not ok:
        return {'ok': False, 'error': 'extract.py failed:\n' + (err or out), 'steps': steps}

    # 2) AI reasoning: replay a previously-reviewed pass if this exact file has one
    #    (fast — a human already read and jargon-checked it once); otherwise call
    #    Claude Code live, right now, over this file's rule-uncovered elements.
    cache_file = os.path.join(CACHE, ifc_file + '.ai.json')
    if os.path.exists(cache_file):
        shutil.copyfile(cache_file, os.path.join(HERE, 'ai_findings.json'))
        ai_source = 'cached'
        ai_detail = ['restored a previously-reviewed pass on this exact file']
    else:
        ok_ai, out_ai, err_ai = _run('ai_reason.py', timeout=180)
        n_ai = 0
        if ok_ai:
            try: n_ai = len(json.load(open(os.path.join(HERE, 'ai_findings.json'), encoding='utf-8')))
            except Exception: n_ai = 0
        if n_ai:
            ai_source = 'live'; ai_detail = [f'ran live just now — {n_ai} finding(s), nothing cached']
        else:
            ai_source = 'none'
            tail = (out_ai or err_ai or '').strip().splitlines()
            ai_detail = [tail[-1][:200] if tail else 'live AI reasoning found nothing usable — rule lane only']
    steps.append({'name': 'AI reasoning (Claude, on rule-uncovered elements)',
                  'ok': True, 'detail': ai_detail})

    # 3) rules (merges both lanes into audit.json)
    ok, out, err = _run('rules.py')
    steps.append({'name': 'Rule engine + merge two lanes', 'ok': ok,
                  'detail': [l for l in (out or '').splitlines() if l.strip().startswith(('❌', '⚠', '✅'))][:1]})
    if not ok:
        return {'ok': False, 'error': 'rules.py failed:\n' + (err or out), 'steps': steps}

    # 4) report (PDF) — written straight to a unique per-run filename in reports/,
    # never the shared 'audit-report.pdf' path, so a PDF viewer (or antivirus scan,
    # or Explorer preview) holding an earlier download open can never block this.
    _run_counter[0] += 1
    served = f'report-{_run_counter[0]}.pdf'
    ok, out, err = _run('report.py', os.path.join(REPORTS, served))
    report_url = ('/reports/' + served) if ok else None
    steps.append({'name': 'Generate PDF report', 'ok': ok, 'detail': [] if ok else [(err or out or '').strip().splitlines()[-1][:200] if (err or out) else '']})

    audit = json.load(open(os.path.join(HERE, 'audit.json'), encoding='utf-8'))
    # id -> element kind, so the live console can say "18 doors" not "18 elements",
    # matching the PDF's plain-language grouping exactly.
    try:
        facts = json.load(open(os.path.join(HERE, 'facts.json'), encoding='utf-8'))
        element_kinds = {str(e['id']): e['kind'] for e in facts['elements']}
    except Exception:
        element_kinds = {}
    elapsed = (datetime.datetime.now() - t0).total_seconds()
    return {'ok': True, 'file': ifc_file, 'audit': audit, 'ai_source': ai_source,
            'element_kinds': element_kinds, 'steps': steps, 'elapsed': round(elapsed, 2),
            'report_url': report_url, 'viewer_url': '/viewer.html'}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass  # quiet console during a demo

    def _send(self, code, body, ctype='application/json; charset=utf-8', disposition=None):
        if isinstance(body, str): body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        if disposition: self.send_header('Content-Disposition', disposition)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, disposition=None):
        if not os.path.isfile(path):
            return self._send(404, json.dumps({'error': 'not found'}))
        ctype = mimetypes.guess_type(path)[0] or 'application/octet-stream'
        with open(path, 'rb') as f: data = f.read()
        self._send(200, data, ctype, disposition=disposition)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ('/', '/index.html', '/demo.html'):
            return self._send_file(os.path.join(HERE, 'demo.html'))

        if path == '/api/files':
            return self._send(200, json.dumps({'files': list_ifc_files()}))

        if path == '/api/audit':
            qs = urllib.parse.parse_qs(parsed.query)
            ifc = (qs.get('file') or [''])[0].strip()
            if not ifc:
                return self._send(400, json.dumps({'ok': False, 'error': 'no file given'}))
            try:
                return self._send(200, json.dumps(run_audit(ifc)))
            except subprocess.TimeoutExpired:
                return self._send(200, json.dumps({'ok': False, 'error': 'Audit timed out.'}))
            except Exception as e:
                return self._send(200, json.dumps({'ok': False, 'error': f'{type(e).__name__}: {e}'}))

        # static passthrough for viewer, model, reports, audit.json, ifc thumbnails, etc.
        safe = os.path.normpath(path.lstrip('/')).replace('\\', '/')
        if safe.startswith('..'):
            return self._send(403, json.dumps({'error': 'forbidden'}))
        # report PDFs are always downloaded, never rendered in the page
        disp = 'attachment' if safe.startswith('reports/') else None
        return self._send_file(os.path.join(HERE, safe), disposition=disp)


def main():
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    url = f'http://localhost:{PORT}/'
    print('=' * 58)
    print('  AI IFC Auditor — Demo server running')
    print(f'  Open:  {url}')
    print('  Press Ctrl+C to stop.')
    print('=' * 58)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')

if __name__ == '__main__':
    main()
