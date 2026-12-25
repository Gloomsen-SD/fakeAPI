"""Thread-safe server management shared by the desktop app and the web dashboard."""
import itertools, threading
from .server import FakeServer, APIS

LIMIT, START = 10, 2
HOSTS = ['localhost', '127.0.0.1', '0.0.0.0']
CODES = (200, 400, 401, 403, 404, 408, 429, 500, 502, 503, 504)

def validate(d):
    c = {k: str(d[k]) for k in ('name', 'host', 'key', 'answer')} | {k: int(d[k]) for k in ('port', 'code', 'delay', 'every', 'abort')}
    c |= {'tools': str(d['tools']) not in ('False', '0', ''), 'apis': [a for a in d.get('apis', list(APIS)) if a in APIS]}
    if c['host'] not in HOSTS: raise ValueError('Host must be localhost, 127.0.0.1 or 0.0.0.0')
    if not (1 <= c['port'] <= 65535 and c['code'] in CODES and 0 <= c['delay'] <= 120000 and c['every'] >= 0 and c['abort'] >= 0):
        raise ValueError('Invalid value (port, HTTP code, delay, every N or cut after)')
    return c

class Discard:
    def put(self, *_): pass

class Manager:
    def __init__(self, count=START):
        self.lock, self.ids, self.logs, self.items = threading.RLock(), itertools.count(1), Discard(), []
        for _ in range(count): self.add(self.default())

    def default(self):
        ports, names = {i['cfg']['port'] for i in self.items}, {i['cfg']['name'] for i in self.items}
        return {'name': next(f'fake:api-{n}' for n in itertools.count(1) if f'fake:api-{n}' not in names), 'host': '127.0.0.1',
                'port': next(p for p in itertools.count(8000) if p not in ports), 'code': 200, 'delay': 0, 'key': '',
                'answer': 'Hello! This is a fake API response.', 'every': 0, 'abort': 0, 'tools': True, 'apis': list(APIS)}

    def add(self, cfg):
        with self.lock:
            if len(self.items) >= LIMIT: raise ValueError(f'At most {LIMIT} fake APIs')
            self.items.append({'id': next(self.ids), 'cfg': validate(cfg), 'server': None})

    def find(self, uid): return next(i for i in self.items if i['id'] == uid)

    def call(self, action, uid=0, cfg=None):
        """Run an action; return None or an error message."""
        with self.lock:
            try:
                if action == 'add': return self.add(self.default() | (cfg or {}))
                item = self.find(uid); s = item['server']
                if cfg and action in ('config', 'start'):
                    new = validate(item['cfg'] | cfg)
                    if s: new |= {k: item['cfg'][k] for k in ('name', 'host', 'port')}; s.cfg.update(new)
                    item['cfg'] = new
                if action == 'start' and not s:
                    s = FakeServer(dict(item['cfg']), self.logs); s.start(); item['server'] = s
                elif action == 'stop' and s: s.stop(); item['server'] = None
                elif action == 'clear' and s: s.clear()
                elif action == 'remove':
                    if len(self.items) == 1: raise ValueError('At least one fake API must remain')
                    if s: s.stop()
                    self.items.remove(item)
                elif action not in ('start', 'stop', 'clear', 'config'): raise ValueError('Unknown action')
            except StopIteration: return 'Fake API not found'
            except (ValueError, KeyError, TypeError, OSError) as e: return str(e)

    def load(self, cfgs):
        with self.lock:
            if not 1 <= len(cfgs) <= LIMIT: raise ValueError(f'A profile needs 1 to {LIMIT} entries')
            new = [validate(self.default() | c) for c in cfgs]
            for i in self.items:
                if i['server']: i['server'].stop()
            self.items = [{'id': next(self.ids), 'cfg': c, 'server': None} for c in new]

    def state(self):
        with self.lock:
            return [{'id': i['id'], 'running': bool(i['server']), 'cfg': dict(i['cfg']),
                     'history': list(i['server'].history) if i['server'] else [],
                     'requests': i['server'].metrics()['requests'] if i['server'] else []} for i in self.items]
