"""HTTP core: routing, fault simulation, metrics."""
import base64, json, os, re, socket, threading, time
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from . import payloads

ROUTES = [  # method, path regex, API style, handler
    ('POST', r'/api/v0/chat/completions', 'openai', 'openai_chat'),
    ('POST', r'/api/v0/completions', 'openai', 'completions'),
    ('POST', r'/api/v0/embeddings', 'openai', 'embeddings'),
    ('POST', r'/api/v1/chat', 'openai', 'lms_chat'),
    ('POST', r'/api/v1/models/(load|unload|download)', 'openai', 'lms_models'),
    ('POST', r'/api/v1/services/aigc/multimodal-generation/generation', 'openai', 'qwen_tts'),
    ('POST', r'(?:/synthesize)?', 'openai', 'piper_tts'),
    ('POST', r'/v1/chat/completions', 'openai', 'openai_chat'),
    ('POST', r'/v1/embeddings', 'openai', 'embeddings'),
    ('POST', r'/v1/messages', 'anthropic', 'anthropic'),
    ('POST', r'/v1(?:beta)?/models/([^/:]+):(generateContent|streamGenerateContent)', 'google', 'gemini'),
    ('POST', r'/api/chat', 'ollama', 'ollama'),
    ('POST', r'/v1/audio/speech', 'openai', 'openai_tts'),
    ('POST', r'/v1/text-to-speech/([^/]+)(?:/stream)?', 'eleven', 'eleven_tts'),
    ('POST', r'/v1/images/generations', 'openai', 'openai_image'),
    ('POST', r'/sdapi/v1/txt2img', 'openai', 'sd_image'),
]

def error_body(style, code, msg):
    if style == 'anthropic': return {'type': 'error', 'error': {'type': 'api_error', 'message': msg}}
    if style == 'google': return {'error': {'code': code, 'message': msg, 'status': 'ERROR'}}
    if style == 'ollama': return {'error': msg}
    if style == 'eleven': return {'detail': {'status': 'error', 'message': msg}}
    return {'error': {'message': msg, 'type': 'simulated_error'}}

APIS = {'openai_v1':'OpenAI /v1','openai_v0':'OpenAI /v0','anthropic':'Anthropic','gemini':'Gemini','ollama':'Ollama',
        'openai_tts':'OpenAI TTS','eleven':'ElevenLabs','qwen':'QwenTTS','piper':'PiperTTS','openai_img':'OpenAI Images','sd':'SD WebUI','lmstudio':'LM Studio'}
# One fake API simulates exactly one provider.
PROVIDERS = {'openai':'OpenAI','anthropic':'Anthropic','gemini':'Google Gemini','ollama':'Ollama','lmstudio':'LM Studio',
             'elevenlabs':'ElevenLabs','qwen':'QwenTTS','piper':'PiperTTS','sd':'Stable Diffusion WebUI'}
PROVIDER_APIS = {p: {p} for p in PROVIDERS} | {'openai': {'openai_v1','openai_v0','openai_tts','openai_img'}, 'elevenlabs': {'eleven'}}

def enabled(cfg): return PROVIDER_APIS[cfg.get('provider', 'openai')]

API_OF = {'openai_chat':'openai_v1','embeddings':'openai_v1','anthropic':'anthropic','gemini':'gemini','ollama':'ollama','openai_tts':'openai_tts',
          'eleven_tts':'eleven','qwen_tts':'qwen','piper_tts':'piper','openai_image':'openai_img','sd_image':'sd'}
UNSAFE = re.compile(r'<\s*(script|iframe|object|embed)\b.*?(<\s*/\s*\1\s*>|$)|<\s*/?\s*(script|iframe|object|embed|meta|link|base|form)\b[^>]*>'
                    r'|\bon[a-z]+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)(?=[^<]*>)|(javascript|vbscript)\s*:|data\s*:\s*text/html'
                    r'|\x1b\[[0-9;?]*[a-zA-Z]|[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]', re.I | re.S)

def clean(value):
    """Strip active content from anything that may be sent back to the client."""
    if isinstance(value, str):
        while (new := UNSAFE.sub('', value)) != value: value = new
        return value
    if isinstance(value, dict): return {clean(k): clean(v) for k, v in value.items()}
    if isinstance(value, list): return [clean(v) for v in value]
    return value

ACTIVE = []  # running servers

def sample(s):
    """Sample value matching a tool's JSON schema."""
    if s.get('enum'): return s['enum'][0]
    t = str(s.get('type', 'string')).lower()
    if t == 'object': return {k: sample(v) for k, v in s.get('properties', {}).items()}
    if t == 'array': return [sample(s.get('items', {}))]
    return {'integer': 1, 'number': 1.5, 'boolean': True}.get(t, 'test')

V0_PATHS = ('/v1/chat/completions', '/v1/embeddings', '/v1/audio/speech', '/v1/images/generations')  # also served under /v0/

def lms_model():
    return {'type': 'llm', 'publisher': 'fake-api', 'key': 'fake-model', 'display_name': 'Fake Model', 'architecture': 'fake',
            'quantization': {'name': 'Q4_K_M', 'bits_per_weight': 4}, 'size_bytes': 1000000, 'params_string': '1B',
            'loaded_instances': [{'id': 'fake-model', 'config': {'context_length': 4096}}], 'max_context_length': 4096,
            'format': 'gguf', 'capabilities': {'vision': False, 'trained_for_tool_use': True}}

def lms_v0_model():
    return {'id': 'fake-model', 'object': 'model', 'type': 'llm', 'publisher': 'fake-api', 'arch': 'fake',
            'compatibility_type': 'gguf', 'quantization': 'Q4_K_M', 'state': 'loaded', 'max_context_length': 4096}

def lms_job(job, status):
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    d = {'job_id': job, 'status': status, 'total_size_bytes': 1000000, 'started_at': now}
    if status == 'completed': d |= {'downloaded_bytes': 1000000, 'completed_at': now}
    return d

def wanted_tool(style, d):
    """(name, arguments) if the reply should be a tool call."""
    tools, msgs = d.get('tools'), d.get('contents' if style == 'google' else 'messages') or [{}]
    if not tools or d.get('tool_choice') in ('none', {'type': 'none'}): return None
    last = msgs[-1]
    blocks = last.get('parts' if style == 'google' else 'content')
    if last.get('role') == 'tool' or (isinstance(blocks, list) and any(b.get('type') == 'tool_result' or 'functionResponse' in b for b in blocks)): return None
    t = tools[0]
    t = t.get('function') or (t.get('functionDeclarations') or t.get('function_declarations') or [t])[0]
    return t['name'], sample(t.get('input_schema') or t.get('parameters') or {'type': 'object'})

def parts(text): return [text[i:i+8] for i in range(0, len(text), 8)]

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    owner = None

    def log_message(self, fmt, *args):
        self.owner.log(fmt % args)

    entry = None

    def record(self, status, response, note=''):
        path = urlsplit(self.path).path
        self.owner.count(path, status)
        hidden = ('authorization', 'x-api-key', 'xi-api-key', 'x-goog-api-key', 'cookie')
        e = self.entry or {}
        self.owner.history.append({'time': time.strftime('%H:%M:%S'), 'method': self.command, 'path': path, 'status': status,
            'ms': int((time.time() - e.get('start', time.time())) * 1000), 'client': self.client_address[0],
            'headers': {k: ('***' if k.lower() in hidden else v) for k, v in self.headers.items()},
            'body': e.get('body', ''), 'response': response[:3000], 'note': note or e.get('note', '')})

    def send(self, status, body, ctype='application/json; charset=utf-8'):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        if urlsplit(self.path).path != '/__metrics':
            self.record(status, body.decode() if 'json' in ctype else f'<{len(body)} Bytes {ctype}>')
        self.send_response(status)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(len(body))), ('Access-Control-Allow-Origin', '*'), ('Connection', 'close')):
            self.send_header(k, v)
        if status == 429: self.send_header('Retry-After', '2')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers(); self.wfile.write(body)

    def stream(self, lines, ctype='text/event-stream'):
        cut, note = self.cfg.get('abort', 0), ''
        if cut and cut < len(lines): lines, note = lines[:cut], f'Stream cut after {cut} parts'
        self.send_response(200)
        for k, v in (('Content-Type', ctype), ('Access-Control-Allow-Origin', '*'), ('Connection', 'close')):
            self.send_header(k, v)
        self.end_headers()
        try:
            for line in lines:
                self.wfile.write(line.encode()); self.wfile.flush(); time.sleep(.02)
        except (BrokenPipeError, ConnectionResetError): note = 'Client closed the connection'
        self.record(200, ''.join(lines), note)

    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in (('Access-Control-Allow-Origin', '*'), ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'), ('Access-Control-Allow-Headers', '*'), ('Content-Length', '0')):
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):
        p = urlsplit(self.path).path.rstrip('/')
        apis = enabled(self.owner.cfg)
        if p == '/voices' and 'piper' in apis: return self.send(200, {'fake-voice': {'language': {'code': 'de_DE'}}})
        if p == '/files/speech.wav' and 'qwen' in apis:
            n = parse_qs(urlsplit(self.path).query).get('n', ['10'])[0]
            return self.send(200, payloads.wav('x' * min(int(n) if n.isdigit() else 10, 500)), 'audio/wav')
        if p.startswith('/api/v0/') or p.startswith('/api/v1/'): return self.lms_get(p, apis)
        if p.startswith('/v0/') and 'openai_v0' in apis: p = '/v1/' + p[4:]
        if p in ('/v1/models', '/models') and 'openai_v1' in apis: self.send(200, {'object': 'list', 'data': [{'id': 'fake-model', 'object': 'model', 'created': 0, 'owned_by': 'fake-api'}]})
        elif p == '/api/tags' and 'ollama' in apis: self.send(200, {'models': [{'name': 'fake-model', 'model': 'fake-model'}]})
        elif p in ('', '/health', '/healthz'): self.send(200, {'status': 'ok', 'server': self.owner.cfg['name'], 'port': self.owner.cfg['port']})
        elif p == '/__metrics': self.send(200, self.owner.metrics())
        else: self.send(404, error_body('openai', 404, 'Unknown endpoint'))

    def lms_get(self, p, apis):
        if 'lmstudio' in apis:
            job = re.fullmatch(r'/api/v1/models/download/status/([\w-]+)', p)
            if job: return self.send(200, lms_job(job[1], 'completed'))
            if p == '/api/v1/models': return self.send(200, {'models': [lms_model()]})
            if p == '/api/v0/models': return self.send(200, {'object': 'list', 'data': [lms_v0_model()]})
            if p == '/api/v0/models/fake-model': return self.send(200, lms_v0_model())
        self.send(404, error_body('openai', 404, 'Unknown endpoint'))

    def do_POST(self):
        url, cfg = urlsplit(self.path), dict(self.owner.cfg)
        self.cfg, self.entry = cfg, {'start': time.time()}
        try:
            data = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            if not isinstance(data, dict): raise ValueError('JSON object required')
        except ValueError as e: return self.send(400, error_body('openai', 400, str(e)))
        self.entry['body'] = json.dumps(data, ensure_ascii=False)[:3000]
        self.owner.log(f'Headers: {dict(self.headers)}\nBody: {json.dumps(data, ensure_ascii=False)[:5000]}')
        path = url.path.rstrip('/')
        v0 = path.startswith('/v0/')
        if v0:
            path = '/v1/' + path[4:]
            if path not in V0_PATHS: path = ''  # only OpenAI endpoints exist under /v0/
            if not path: return self.send(404, error_body('openai', 404, 'Unknown endpoint'))
        for method, pattern, style, name in ROUTES:
            m = re.fullmatch(pattern, path)
            if m: break
        else: return self.send(404, error_body('openai', 404, 'Unknown endpoint'))
        lms = path.startswith(('/api/v0/', '/api/v1/')) and name != 'qwen_tts'  # QwenTTS shares the /api/v1/ prefix
        api = 'openai_v0' if v0 else 'lmstudio' if lms else API_OF[name]
        if api not in enabled(cfg): return self.send(404, error_body(style, 404, f'{APIS[api]} is not simulated by this provider'))
        data = clean(data)
        h, key = self.headers, cfg['key']
        if key and key not in (h.get('Authorization', '').removeprefix('Bearer '), h.get('x-api-key'), h.get('xi-api-key'), h.get('x-goog-api-key'), parse_qs(url.query).get('key', [''])[0]):
            return self.send(401, error_body(style, 401, 'Invalid or missing API key'))
        time.sleep(cfg['delay'] / 1000)
        code, every = cfg['code'], cfg.get('every', 0)
        if every:
            with self.owner.lock:
                self.owner.seq += 1; n = self.owner.seq
            code = (code if code != 200 else 429) if n % every == 0 else 200
            self.entry['note'] = f'Request {n}, failing every {every}'
        if code != 200: return self.send(code, error_body(style, code, f'Simulated HTTP {code}'))
        try:
            self.tool = wanted_tool(style, data) if cfg.get('tools') and name in ('openai_chat', 'anthropic', 'gemini', 'ollama') else None
            if self.tool: self.entry['note'] = f'Tool-Call: {self.tool[0]}'
            getattr(self, name)(data, clean(cfg['answer']), *map(clean, m.groups()))
        except (ValueError, TypeError, AttributeError, KeyError, IndexError) as e: self.send(400, error_body(style, 400, str(e)))

    # ---------- LLM ----------
    def openai_chat(self, d, answer):
        base = {'id': 'chatcmpl-fake', 'created': int(time.time()), 'model': d.get('model', 'fake-model')}
        message, fin = {'role': 'assistant', 'content': answer}, 'stop'
        deltas = [{'content': p} for p in parts(answer)]
        if self.tool:
            name, args = self.tool[0], json.dumps(self.tool[1])
            call = {'id': 'call_fake', 'type': 'function', 'function': {'name': name, 'arguments': args}}
            message, fin = {'role': 'assistant', 'content': None, 'tool_calls': [call]}, 'tool_calls'
            deltas = [{'tool_calls': [{'index': 0} | call | {'function': {'name': name, 'arguments': ''}}]}] + [{'tool_calls': [{'index': 0, 'function': {'arguments': p}}]} for p in parts(args)]
        if d.get('stream'):
            def chunk(delta, fin=None): return 'data: ' + json.dumps(base | {'object': 'chat.completion.chunk', 'choices': [{'index': 0, 'delta': delta, 'finish_reason': fin}]}) + '\n\n'
            return self.stream([chunk({'role': 'assistant'})] + [chunk(x) for x in deltas] + [chunk({}, fin), 'data: [DONE]\n\n'])
        n = len(answer.split())
        self.send(200, base | {'object': 'chat.completion', 'choices': [{'index': 0, 'message': message, 'finish_reason': fin}], 'usage': {'prompt_tokens': 0, 'completion_tokens': n, 'total_tokens': n}})

    def anthropic(self, d, answer):
        msg = {'id': 'msg_fake', 'type': 'message', 'role': 'assistant', 'model': d.get('model', 'fake-model'), 'content': [{'type': 'text', 'text': answer}], 'stop_reason': 'end_turn', 'stop_sequence': None, 'usage': {'input_tokens': 0, 'output_tokens': len(answer.split())}}
        block, start, key, kind, text = msg['content'][0], {'type': 'text', 'text': ''}, 'text', 'text_delta', answer
        if self.tool:
            block = {'type': 'tool_use', 'id': 'toolu_fake', 'name': self.tool[0], 'input': self.tool[1]}
            msg['content'], msg['stop_reason'] = [block], 'tool_use'
            start, key, kind, text = block | {'input': {}}, 'partial_json', 'input_json_delta', json.dumps(self.tool[1])
        if not d.get('stream'): return self.send(200, msg)
        def ev(t, **kw): return f'event: {t}\ndata: {json.dumps({"type": t} | kw)}\n\n'
        self.stream([ev('message_start', message=msg | {'content': [], 'stop_reason': None}), ev('content_block_start', index=0, content_block=start)]
            + [ev('content_block_delta', index=0, delta={'type': kind, key: p}) for p in parts(text)]
            + [ev('content_block_stop', index=0), ev('message_delta', delta={'stop_reason': msg['stop_reason'], 'stop_sequence': None}, usage=msg['usage']), ev('message_stop')])

    def gemini(self, d, answer, model, action):
        def resp(t, fin): return {'candidates': [{'content': {'role': 'model', 'parts': [{'text': t}]}, 'index': 0} | ({'finishReason': 'STOP'} if fin else {})], 'modelVersion': model}
        if self.tool:
            r = resp('', True); r['candidates'][0]['content']['parts'] = [{'functionCall': {'name': self.tool[0], 'args': self.tool[1]}}]
            if action == 'generateContent': return self.send(200, r)
            return self.stream([f'data: {json.dumps(r)}\n\n']) if 'alt=sse' in self.path else self.send(200, [r])
        if action == 'generateContent': return self.send(200, resp(answer, True))
        p = parts(answer) or ['']
        chunks = [resp(t, i == len(p) - 1) for i, t in enumerate(p)]
        if 'alt=sse' in self.path: self.stream([f'data: {json.dumps(c)}\n\n' for c in chunks])
        else: self.send(200, chunks)

    def ollama(self, d, answer):
        def msg(t, done): return {'model': d.get('model', 'fake-model'), 'message': {'role': 'assistant', 'content': t}, 'done': done}
        if self.tool:
            r = msg('', True); r['message']['tool_calls'] = [{'function': {'name': self.tool[0], 'arguments': self.tool[1]}}]
            return self.stream([json.dumps(r) + '\n'], 'application/x-ndjson') if d.get('stream', True) else self.send(200, r)
        if d.get('stream', True): self.stream([json.dumps(msg(p, False)) + '\n' for p in parts(answer)] + [json.dumps(msg('', True)) + '\n'], 'application/x-ndjson')
        else: self.send(200, msg(answer, True))

    def embeddings(self, d, answer):
        items = d.get('input', '')
        items = items if isinstance(items, list) else [items]
        self.send(200, {'object': 'list', 'model': d.get('model', 'fake-embed'), 'data': [{'object': 'embedding', 'index': i, 'embedding': [b / 255 for b in payloads.hashlib.sha256(str(t).encode()).digest()]} for i, t in enumerate(items)], 'usage': {'prompt_tokens': 0, 'total_tokens': 0}})

    # ---------- LM Studio ----------
    def completions(self, d, answer):
        base = {'id': 'cmpl-fake', 'object': 'text_completion', 'created': int(time.time()), 'model': d.get('model', 'fake-model')}
        def choice(t, fin): return {'choices': [{'index': 0, 'text': t, 'finish_reason': fin}]}
        if d.get('stream'):
            return self.stream([f'data: {json.dumps(base | choice(p, None))}\n\n' for p in parts(answer)]
                + [f'data: {json.dumps(base | choice("", "stop"))}\n\n', 'data: [DONE]\n\n'])
        self.send(200, base | choice(answer, 'stop'))

    def lms_chat(self, d, answer):
        model = d.get('model', 'fake-model')
        result = {'model_instance_id': model, 'output': [{'type': 'message', 'content': answer}],
                  'stats': {'input_tokens': 0, 'total_output_tokens': len(answer.split()), 'reasoning_output_tokens': 0,
                            'tokens_per_second': 50.0, 'time_to_first_token_seconds': 0.1}, 'response_id': 'resp_fake'}
        if not d.get('stream'): return self.send(200, result)
        def ev(t, **kw): return f'event: {t}\ndata: {json.dumps({"type": t} | kw)}\n\n'
        self.stream([ev('chat.start', model_instance_id=model), ev('message.start')]
            + [ev('message.delta', content=p) for p in parts(answer)] + [ev('message.end'), ev('chat.end', result=result)])

    def lms_models(self, d, answer, action):
        model = d.get('model', 'fake-model')
        if action == 'load': self.send(200, {'type': 'llm', 'instance_id': model, 'load_time_seconds': 0.1, 'status': 'loaded'})
        elif action == 'unload': self.send(200, {'instance_id': d.get('instance_id', 'fake-model')})
        else: self.send(200, lms_job('job_fake', 'downloading'))

    # ---------- TTS (test tone instead of speech) ----------
    def openai_tts(self, d, answer):
        text = str(d.get('input', ''))
        if d.get('response_format') == 'pcm': self.send(200, payloads.pcm(text), 'audio/pcm')
        else: self.send(200, payloads.wav(text), 'audio/wav')

    def eleven_tts(self, d, answer, voice):
        if 'output_format=pcm_' in self.path: self.send(200, payloads.pcm(str(d.get('text', ''))), 'audio/pcm')
        else: self.send(200, payloads.wav(str(d.get('text', ''))), 'audio/wav')

    def piper_tts(self, d, answer):
        self.send(200, payloads.wav(str(d.get('text', ''))), 'audio/wav')

    def qwen_tts(self, d, answer):
        n = len(str(d.get('input', {}).get('text', '')))
        host = re.sub(r'[^\w.:\[\]-]', '', self.headers.get('Host', ''))
        self.send(200, {'request_id': 'fake', 'output': {'finish_reason': 'stop', 'audio': {'url': f'http://{host}/files/speech.wav?n={n}', 'data': ''}}, 'usage': {'characters': n}})

    # ---------- Images ----------
    def openai_image(self, d, answer):
        w, h = map(int, str(d.get('size', '1024x1024')).replace('auto', '1024x1024').split('x'))
        b64 = base64.b64encode(payloads.png(str(d.get('prompt', '')), w, h)).decode()
        item = {'url': 'data:image/png;base64,' + b64} if d.get('response_format') == 'url' else {'b64_json': b64}
        self.send(200, {'created': int(time.time()), 'data': [item] * max(1, min(int(d.get('n', 1)), 10))})

    def sd_image(self, d, answer):
        img = base64.b64encode(payloads.png(str(d.get('prompt', '')), int(d.get('width', 512)), int(d.get('height', 512)))).decode()
        self.send(200, {'images': [img], 'parameters': d, 'info': '{}'})

class Server(ThreadingHTTPServer):
    """Fail if the port is taken (Windows would otherwise allow double binding)."""
    daemon_threads = True
    allow_reuse_address = os.name != 'nt'
    def server_bind(self):
        port = self.server_address[1]
        if port:
            with socket.socket() as probe:
                probe.settimeout(0.3)
                if probe.connect_ex(('127.0.0.1', port)) == 0: raise OSError(f'Port {port} is already in use')
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'): self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

class FakeServer:
    def __init__(self, cfg, logs):
        self.cfg, self.logs, self.httpd, self.thread = cfg, logs, None, None
        self.stats, self.lock = Counter(), threading.Lock()
        self.history, self.seq = deque(maxlen=100), 0
    def log(self, text): self.logs.put(f"[{time.strftime('%H:%M:%S')}] [{self.cfg['name']}:{self.cfg['port']}] {text}")
    def count(self, path, status):
        if path != '/__metrics':
            with self.lock: self.stats[(path, status)] += 1
    def metrics(self):
        with self.lock:
            return {'total': sum(self.stats.values()), 'requests': [{'path': p, 'status': s, 'count': n} for (p, s), n in self.stats.items()]}
    def clear(self):
        with self.lock: self.history.clear(); self.stats.clear(); self.seq = 0
    def start(self):
        self.httpd = Server((self.cfg['host'], self.cfg['port']), type('H', (Handler,), {'owner': self}))
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True); self.thread.start(); ACTIVE.append(self)
    def stop(self):
        if self.httpd: self.httpd.shutdown(); self.httpd.server_close(); self.httpd = None; ACTIVE.remove(self)
