import base64, json, queue, unittest, urllib.request, urllib.error
from fake_api.server import FakeServer

CFG = {'name': 't', 'host': '127.0.0.1', 'port': 0, 'code': 200, 'delay': 0, 'key': 'k', 'answer': 'Hello tester'}

class ApiTest(unittest.TestCase):
    def setUp(self):
        self.s = FakeServer(dict(CFG), queue.Queue()); self.s.start()
        self.url = f'http://127.0.0.1:{self.s.httpd.server_port}'
    def tearDown(self): self.s.stop()
    def post(self, path, body, key='k', auto=False):
        if auto: self.use(path)
        r = urllib.request.Request(self.url + path, json.dumps(body).encode(), {'x-api-key': key})
        try:
            with urllib.request.urlopen(r) as res: return res.status, res.read()
        except urllib.error.HTTPError as e: return e.code, e.read()
    def use(self, path):
        self.s.cfg['provider'] = next((p for key, p in (('messages', 'anthropic'), ('Content', 'gemini'), ('/api/chat', 'ollama'),
            ('text-to-speech', 'elevenlabs'), ('sdapi', 'sd')) if key in path), 'openai')
    def test_one_provider_only(self):
        self.s.cfg['provider'] = 'anthropic'
        self.assertEqual(self.post('/v1/messages', {})[0], 200)
        self.assertEqual(self.post('/v1/chat/completions', {})[0], 404)
    def test_all_endpoints(self):
        for path in ('/v1/chat/completions', '/v1/messages', '/v1beta/models/x:generateContent', '/api/chat', '/v1/embeddings',
                     '/v1/audio/speech', '/v1/text-to-speech/abc', '/v1/images/generations', '/sdapi/v1/txt2img'):
            for stream in (False, True):
                with self.subTest(path=path, stream=stream):
                    self.assertEqual(self.post(path, {'stream': stream, 'input': 'Hi', 'prompt': 'cat', 'size': '64x64'}, auto=True)[0], 200)
        self.assertEqual(self.post('/v1beta/models/x:streamGenerateContent?alt=sse', {}, auto=True)[0], 200)
    def test_media(self):
        self.assertTrue(self.post('/v1/audio/speech', {'input': 'Hi'})[1].startswith(b'RIFF'))
        img = json.loads(self.post('/v1/images/generations', {'prompt': 'x', 'size': '32x32'})[1])['data'][0]['b64_json']
        self.assertTrue(base64.b64decode(img).startswith(b'\x89PNG'))
    def test_errors(self):
        self.s.cfg['provider'] = 'anthropic'
        self.assertEqual(self.post('/v1/messages', {}, key='wrong')[0], 401)
        self.s.cfg['code'] = 429
        self.assertEqual(self.post('/v1/messages', {})[0], 429)
        self.assertEqual(self.s.metrics()['total'], 2)

    def test_scenarios(self):
        self.s.cfg['provider'] = 'anthropic'
        self.s.cfg['every'] = 3
        self.assertEqual([self.post('/v1/messages', {})[0] for _ in range(3)], [200, 200, 429])
        self.s.cfg.update(every=0, abort=2, provider='openai')
        self.assertNotIn(b'[DONE]', self.post('/v1/chat/completions', {'stream': True})[1])
    def test_tools(self):
        self.s.cfg['tools'] = True
        fn = {'name': 'weather', 'parameters': {'type': 'object', 'properties': {'city': {'type': 'string'}}}}
        for path, tool in (('/v1/chat/completions', {'type': 'function', 'function': fn}), ('/v1/messages', {'name': 'weather'}),
                           ('/api/chat', {'function': fn}), ('/v1beta/models/x:generateContent', {'functionDeclarations': [fn]})):
            for stream in (False, True):
                self.assertIn(b'weather', self.post(path, {'tools': [tool], 'stream': stream}, auto=True)[1])

if __name__ == '__main__': unittest.main()
