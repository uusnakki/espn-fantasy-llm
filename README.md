# espn-fantasy-llm

A lightweight FastAPI backend that connects your ESPN Fantasy Football league to local LLMs (LM Studio, Ollama) for private, data-grounded lineup, waiver, and trade advice.

## Features

- **Grounded Roster Context:** Fetches your live ESPN team roster, season points, and projections via `espn-api` and injects them into the system prompt.
- **Provider-Agnostic:** Works with any OpenAI-compatible chat completions endpoint (LM Studio, Ollama, vLLM, etc.).
- **Streaming Responses:** Streams tokens in real time over HTTP (`text/plain`).
- **Resource Safe:** Uses an async semaphore to prevent concurrent requests from overloading local GPU/CPU inference, and caches league data in memory.

## Prerequisites

- Python 3.10+
- An active ESPN Fantasy Football league
- A running local LLM server (such as [LM Studio](https://lmstudio.ai) or [Ollama](https://ollama.com))

## Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com
   cd espn-fantasy-llm
   ```

2. **Install dependencies:**
   ```bash
   pip install fastapi uvicorn httpx python-dotenv pydantic espn-api
   ```

3. **Configure environment variables:**
   Create a `.env` file in the root directory:
   ```env
   # ESPN League Settings
   ESPN_LEAGUE_ID=123456
   ESPN_YEAR=2026
   ESPN_TEAM_ID=1

   # Required only for private ESPN leagues (find in browser cookies)
   ESPN_S2=your_espn_s2_cookie
   ESPN_SWID={your-swid-cookie}

   # Local LLM Settings (defaults to LM Studio)
   LLM_API_URL=http://127.0.0
   LLM_MODEL=your-loaded-model-name

   # Optional Tuning
   MAX_OUTPUT_TOKENS=350
   MAX_CONCURRENT_LLM_REQUESTS=1
   ```

4. **Start the server:**
   ```bash
   uvicorn main:app --reload
   ```

## Usage

### Health Check
```bash
curl http://127.0.0
```

### Ask for Fantasy Advice
```bash
curl -N -X POST http://127.0.0 \
  -H "Content-Type: application/json" \
  -d '{"message": "Who are my strongest starters this week based on projections?"}'
```

## License

MIT
