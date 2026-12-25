# Help and FAQ

## What is {fake:api} server?
It imitates AI services on your computer so you can test software without costs. There is no AI behind it.

## How do I connect my program?
Start a server and use `http://127.0.0.1:8000` as base URL (OpenAI clients: `http://127.0.0.1:8000/v1`).

## When do changes apply?
Running servers: press **Apply**. Name, host and port can only be changed while stopped.

## What do Every N, Cut after and Tools mean?
- **Every N**: every Nth request fails.
- **Cut after**: streams end after N parts.
- **Tools**: the model calls the first tool you send.

## How do I add or remove fake APIs?
Use **+** (up to 10) and **−**. The **APIs** button selects what a server simulates.

## What does the safety filter do?
It removes active content (scripts, event handlers, `javascript:` links, control characters) from responses. It is a precaution, not a guarantee.

## Are profiles available in the web dashboard?
No. Loading and saving profiles, remote access and About are in the desktop app only.

## What should I know about statistics, filter and API key?
- `GET /` counts as PiperTTS; `/v0/embeddings` counts twice.
- The server name in `/health` and paths in `/__metrics` are not filtered.
- API key, delay and simulated errors apply to POST requests only.
- `-port`, `-token` and `-no-browser` need `-dashboard` or `-host`.

# Simulated APIs

## LLM
- OpenAI: `POST /v1/chat/completions`, `/v1/embeddings`
- OpenAI chat, embeddings, speech and images also under `/v0/`
- Anthropic: `POST /v1/messages`
- Gemini: `POST /v1beta/models/{model}:generateContent`, `:streamGenerateContent`
- Ollama: `POST /api/chat`
- LM Studio: `POST /api/v1/chat`, `GET /api/v1/models`, `POST /api/v1/models/load`, `/unload`, `/download`, `GET /api/v1/models/download/status/{job_id}`
- LM Studio v0: `GET /api/v0/models`, `POST /api/v0/chat/completions`, `/completions`, `/embeddings`

## TTS (test tone instead of speech)
- OpenAI: `POST /v1/audio/speech`
- ElevenLabs: `POST /v1/text-to-speech/{voice}[/stream]`
- QwenTTS: `POST /api/v1/services/aigc/multimodal-generation/generation` (no streaming), audio via `GET /files/speech.wav`
- PiperTTS: `POST /synthesize` or `POST /`, `GET /voices`

## Images (single colour)
- OpenAI: `POST /v1/images/generations`
- SD WebUI: `POST /sdapi/v1/txt2img`

## Status
- `GET /health`, `/healthz`, `/`, `/__metrics`
- `GET /v1/models`, `/models`, `/api/tags`
