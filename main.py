
import os
import json
import asyncio
import threading
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from espn_api.football import League

load_dotenv()

# ---------- SETTINGS ----------

LM_STUDIO_URL = os.getenv(
    "LM_STUDIO_URL",
    "http://127.0.0.1:1234/v1/chat/completions",
)
LM_STUDIO_MODEL = os.getenv("LM_STUDIO_MODEL", "")
ESPN_YEAR = int(os.getenv("ESPN_YEAR", "2026"))
ESPN_TEAM_ID = int(os.getenv("ESPN_TEAM_ID", "1"))

MAX_OUTPUT_TOKENS = int(os.getenv("MAX_OUTPUT_TOKENS", "350"))
MAX_CONCURRENT_LLM_REQUESTS = int(
    os.getenv("MAX_CONCURRENT_LLM_REQUESTS", "1")
)

SYSTEM_PROMPT = """You are LokkiContext, an expert NFL Fantasy Football assistant.

Use the supplied league data as the source of truth.
Never invent player statistics, injuries, projections, or league settings.
Clearly distinguish actual data from your own recommendations.
If the supplied data is insufficient, say what is missing.

Be concise and practical.
Use Markdown bullets and tables when useful.
Prioritize actionable lineup, waiver, and trade advice.
Respond in the user's language.
"""

# ---------- APP LIFECYCLE ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Shared HTTP connection pool for LM Studio
    app.state.http = httpx.AsyncClient(
        timeout=httpx.Timeout(
            connect=5.0,
            read=None,
            write=30.0,
            pool=5.0,
        ),
        limits=httpx.Limits(
            max_connections=5,
            max_keepalive_connections=2,
        ),
    )

    # Prevent multiple resource-heavy generations from running
    # concurrently on the same local model.
    app.state.llm_semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_LLM_REQUESTS
    )

    yield

    await app.state.http.aclose()


app = FastAPI(
    title="LokkiContext",
    description="LokkiContext — paikallinen NFL Fantasy Football -avustaja",
    version="1.0.0",
    lifespan=lifespan,
)


# ---------- REQUEST MODEL ----------

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


# ---------- ESPN CACHE ----------

_cached_league = None
_league_lock = threading.Lock()


def get_cached_league():
    """Lataa liigan vain kerran prosessia kohden."""
    global _cached_league

    if _cached_league is not None:
        return _cached_league

    # Prevent concurrent initial requests from loading
    # the same league multiple times.
    with _league_lock:
        if _cached_league is not None:
            return _cached_league

        league_id = os.getenv("ESPN_LEAGUE_ID")
        if not league_id:
            raise RuntimeError("ESPN_LEAGUE_ID puuttuu .env-tiedostosta")

        league = League(
            league_id=int(league_id),
            year=ESPN_YEAR,
            espn_s2=os.getenv("ESPN_S2", ""),
            swid=os.getenv("ESPN_SWID", ""),
        )

        _cached_league = league
        print("ESPN-liiga ladattu välimuistiin.")
        return _cached_league


def build_roster_context():
    """Muodostaa kompaktin datan LLM:lle."""
    league = get_cached_league()

    if not league.teams:
        raise RuntimeError("ESPN-liigassa ei ole joukkueita.")

    if not 1 <= ESPN_TEAM_ID <= len(league.teams):
        raise RuntimeError(
            f"ESPN_TEAM_ID={ESPN_TEAM_ID} ei vastaa liigan joukkuetta."
        )

    team = league.teams[ESPN_TEAM_ID - 1]

    roster = []
    for player in team.roster:
        roster.append({
            "name": player.name,
            "position": player.position,
            "team": player.proTeam,
            "points": player.total_points,
            "projected_points": player.projected_total_points,
        })

    return {
        "season": ESPN_YEAR,
        "team_name": team.team_name,
        "wins": team.wins,
        "losses": team.losses,
        "roster": roster,
    }


# ---------- LM STUDIO STREAMING ----------

async def lm_studio_streamer(messages: list) -> AsyncIterator[str]:
    if not LM_STUDIO_MODEL:
        yield "\n[Virhe: LM_STUDIO_MODEL puuttuu .env-tiedostosta.]"
        return

    payload = {
        "model": LM_STUDIO_MODEL,
        "messages": messages,
        "stream": True,
        "temperature": 0.3,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }

    client = app.state.http

    try:
        async with app.state.llm_semaphore:
            async with client.stream(
                "POST",
                LM_STUDIO_URL,
                json=payload,
            ) as response:

                if response.is_error:
                    body = (await response.aread()).decode(
                        "utf-8", errors="replace"
                    )
                    print(
                        f"LM Studio HTTP {response.status_code}: {body}"
                    )
                    yield (
                        f"\n[LM Studio -virhe: HTTP "
                        f"{response.status_code}]"
                    )
                    return

                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue

                    data = line[5:].strip()

                    if not data or data == "[DONE]":
                        continue

                    try:
                        event = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    # OpenAI-yhteensopivan API:n tekstipalat
                    choices = event.get("choices", [])
                    if not choices:
                        continue

                    delta = choices[0].get("delta", {})
                    content = delta.get("content", "")

                    if isinstance(content, str) and content:
                        yield content

    except httpx.RequestError as exc:
        print(f"Yhteysvirhe LM Studioon: {exc}")
        yield "\n[LM Studio ei vastaa. Tarkista palvelin ja API-osoite.]"

    except asyncio.CancelledError:
        # Browser aborted the request: release resources.
        raise


# ---------- API ----------

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/chat")
async def chat_endpoint(request: ChatRequest):
    try:
        # The ESPN library is synchronous, so avoid running it
        # directly on FastAPI's async event loop.
        roster_info = await run_in_threadpool(build_roster_context)

    except Exception as exc:
        print(f"ESPN-datan käsittely epäonnistui: {exc}")
        raise HTTPException(
            status_code=502,
            detail="ESPN-liigan tietojen haku epäonnistui.",
        ) from exc

    roster_json = json.dumps(
        roster_info,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    messages = [
        {
            "role": "system",
            "content": (
                SYSTEM_PROMPT
                + "\n\nCURRENT LEAGUE DATA (JSON):\n"
                + roster_json
            ),
        },
        {
            "role": "user",
            "content": request.message,
        },
    ]

    return StreamingResponse(
        lm_studio_streamer(messages),
        media_type="text/plain; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
