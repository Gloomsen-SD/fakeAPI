import json, unittest, urllib.request, urllib.error
from fake_api import web
from fake_api.manager import Manager
from fake_api.server import clean

def fetch(url, data=None, token=''):
    r = urllib.request.Request(url, data and json.dumps(data).encode(), {'X-Token': token})
    try:
        with urllib.request.urlopen(r) as res: return res.status, res.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

class WebTest(unittest.TestCase):
    def test_manage_and_select(self):
        m = Manager(); self.assertEqual(len(m.items), 2)
        base = f'http://127.0.0.1:{web.start(m, port=0).server_port}'
        act = lambda a, i=0, c=None: fetch(base + '/api/action', {'action': a, 'id': i, 'cfg': c}, web.TOKEN)[0]
        self.assertEqual(fetch(base + '/api/state')[0], 403)
        uid = m.items[0]['id']
        self.assertEqual(act('start', uid, {'port': 18765, 'apis': ['piper', 'qwen', 'openai_v0']}), 200)
        api = 'http://127.0.0.1:18765'
        self.assertEqual(fetch(api + '/synthesize', {'text': 'Hi'})[0], 200)
        self.assertEqual(fetch(api + '/v0/chat/completions', {})[0], 200)
        self.assertEqual(fetch(api + '/v1/chat/completions', {})[0], 404)
        url = json.loads(fetch(api + '/api/v1/services/aigc/multimodal-generation/generation', {'input': {'text': 'Hi'}})[1])['output']['audio']['url']
        self.assertTrue(fetch(url)[1].startswith(b'RIFF'))
        for _ in range(8): self.assertEqual(act('add'), 200)
        self.assertEqual(act('add'), 400)
        self.assertEqual(act('remove', uid), 200)
    def test_open_tab_detection(self):
        web.TABS.clear()
        base = f'http://127.0.0.1:{web.start(Manager(), port=0).server_port}'
        head = {'X-Token': web.TOKEN, 'X-Tab': 'a'}
        self.assertFalse(web.is_open())
        urllib.request.urlopen(urllib.request.Request(base + '/api/state', headers=head)).read()
        self.assertTrue(web.is_open())
        urllib.request.urlopen(urllib.request.Request(base + '/api/bye', b'', head)).read()
        self.assertFalse(web.is_open())

    def test_filter(self):
        self.assertEqual(clean('a<script>x()</script>b <img src=x onerror=alert(1)> javascript:1 \x1b[31m'), 'ab <img src=x > 1 ')
        self.assertEqual(clean('if a < b: print("on = 1")'), 'if a < b: print("on = 1")')
