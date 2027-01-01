"""Web dashboard: control the server from a browser, locally or over the network."""
import json, secrets, socket, threading, webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from .server import Server, PROVIDERS

PORT = 8765
TOKEN = secrets.token_urlsafe(9)
REMOTE = False
MANAGER = None
_httpd = None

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
        elif self.path == '/api/state' and self.allowed():
            self.reply(200, {'providers': PROVIDERS, 'servers': MANAGER.state()})
        else: self.reply(403, {'error': 'Access token missing'})
    def do_POST(self):
        if not self.allowed(): return self.reply(403, {'error': 'Access token missing'})
        try:
            d = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
            error = MANAGER.call(d['action'], int(d.get('id', 0)), d.get('cfg'))
        except (ValueError, KeyError, TypeError) as e: error = str(e)
        self.reply(400 if error else 200, {'error': error})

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
    webbrowser.open(url())
