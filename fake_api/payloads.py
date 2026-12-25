"""Fake media: WAV and PNG using the standard library only."""
import hashlib, io, math, struct, wave, zlib

def pcm(text, rate=24000):
    sec = min(max(len(text) * 0.06, 0.5), 30)          # duration follows text length
    one = b''.join(struct.pack('<h', int(6000 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(rate // 10))
    return one * int(sec * 10)

def wav(text, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm(text, rate))
    return buf.getvalue()

def png(prompt, w=512, h=512):
    w, h = max(1, min(w, 2048)), max(1, min(h, 2048))
    color = hashlib.sha256(prompt.encode()).digest()[:3]   # same prompt = same colour
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    rows = (b'\x00' + color * w) * h
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')
