"""Web dashboard: control the server from a browser, locally or over the network."""
import json, secrets, socket, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from .server import Server, APIS

PORT = 8765
TOKEN = secrets.token_urlsafe(9)
REMOTE = False
MANAGER = None
_httpd = None
ASSETS = Path(__file__).parent.parent / 'assets'

# Open dashboard tabs on this computer: tab id -> expiry time.
# 75 s because browsers slow down timers in background tabs to about once a minute.
TABS, TTL = {}, 75

def is_open():
    return any(expires > time.monotonic() for expires in list(TABS.values()))

class Dashboard(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, status, body, ctype='application/json'):
        if not isinstance(body, bytes): body = json.dumps(body).encode()
        self.send_response(status); self.send_header('Content-Type', ctype + '; charset=utf-8'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def allowed(self):
        return secrets.compare_digest(self.headers.get('X-Token', '').encode(), TOKEN.encode())
    def do_GET(self):
        if self.path == '/': self.reply(200, (Path(__file__).parent / 'dashboard.html').read_bytes(), 'text/html')
        elif self.path == '/help.md': self.reply(200, (Path(__file__).parent / 'help.md').read_bytes(), 'text/plain')
        elif self.path in ('/assets/app.png', '/favicon.ico'):
            f = ASSETS / ('logo.png' if self.path.endswith('png') else 'app.ico')
            if f.is_file(): self.reply(200, f.read_bytes(), 'image/png' if f.suffix == '.png' else 'image/x-icon')
            else: self.reply(404, b'')
        elif self.path == '/api/state' and self.allowed():
            tab = self.headers.get('X-Tab')
            if tab and self.client_address[0] == self.connection.getsockname()[0]:  # same computer
                TABS.pop('starting', None); TABS[tab] = time.monotonic() + TTL
            self.reply(200, {'apis': APIS, 'servers': MANAGER.state()})
        else: self.reply(403, {'error': 'Access token missing'})
    def do_POST(self):
        if not self.allowed(): return self.reply(403, {'error': 'Access token missing'})
        if self.path == '/api/bye':
            TABS.pop(self.headers.get('X-Tab'), None); return self.reply(200, {})
        try:
            d = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
            error = MANAGER.call(d['action'], int(d.get('id', 0)), d.get('cfg'))
        except (ValueError, KeyError, TypeError) as e: error = str(e)
        self.reply(400 if error else 200, {'error': error})

def running(): return _httpd is not None

def start(manager, remote=False, port=PORT):
    global _httpd, MANAGER, REMOTE
    if _httpd: _httpd.shutdown(); _httpd.server_close(); _httpd = None
    MANAGER, REMOTE = manager, remote
    _httpd = Server(('0.0.0.0' if remote else '127.0.0.1', port), Dashboard)
    threading.Thread(target=_httpd.serve_forever, daemon=True).start()
    return _httpd

def url():
    host = '127.0.0.1'
    if REMOTE:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s: s.connect(('10.255.255.255', 1)); host = s.getsockname()[0]
        except OSError: pass
    return f'http://{host}:{_httpd.server_port}/#{TOKEN}'

def open_browser():
    TABS['starting'] = time.monotonic() + 10  # covers a quick second click while the page loads
    webbrowser.open(url())
