"""
OpenWebUI "external" web search -> SearXNG bridge.

Incoming (Open WebUI "external" engine, e.g. routed through Bifrost):

    POST <any path>
    {"query": "...", "count": 5}

Outgoing to SearXNG:

    GET <SEARXNG_URL>/search?q=...&format=json

Response back (Open WebUI format):

    [{"link": "...", "title": "...", "snippet": "..."}, ...]

No authentication is done here - access control happens upstream (Bifrost).
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


SEARXNG_URL = _env("SEARXNG_URL", "http://searxng:8080").rstrip("/")
SEARXNG_CATEGORIES = _env("SEARXNG_CATEGORIES", "general")
SEARXNG_ENGINES = _env("SEARXNG_ENGINES")
SEARXNG_LANGUAGE = _env("SEARXNG_LANGUAGE", "all")
SEARXNG_SAFESEARCH = _env("SEARXNG_SAFESEARCH", "0")
SEARXNG_TIME_RANGE = _env("SEARXNG_TIME_RANGE")
# Optional Authorization header towards SearXNG (e.g. basic auth in front of it)
SEARXNG_AUTH_HEADER = _env("SEARXNG_AUTH_HEADER")

DEFAULT_COUNT = _env_int("DEFAULT_COUNT", 5)
MAX_COUNT = _env_int("MAX_COUNT", 20)
REQUEST_TIMEOUT = float(_env("REQUEST_TIMEOUT", "15"))

LOG_LEVEL = _env("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("searxng-bridge")


# --------------------------------------------------------------------------- #
# App lifecycle
# --------------------------------------------------------------------------- #

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=REQUEST_TIMEOUT, follow_redirects=True)
    log.info("Bridge ready: upstream=%s", SEARXNG_URL)
    yield
    await app.state.http.aclose()


app = FastAPI(title="OpenWebUI SearXNG Bridge", version="1.1.0", lifespan=lifespan)


# --------------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------------- #

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    count: int | None = None


class SearchResult(BaseModel):
    link: str
    title: str | None = None
    snippet: str | None = None


# --------------------------------------------------------------------------- #
# SearXNG
# --------------------------------------------------------------------------- #

async def query_searxng(client: httpx.AsyncClient, query: str, count: int) -> list[SearchResult]:
    params: dict[str, Any] = {
        "q": query,
        "format": "json",
        "categories": SEARXNG_CATEGORIES,
        "language": SEARXNG_LANGUAGE,
        "safesearch": SEARXNG_SAFESEARCH,
        "pageno": 1,
    }
    if SEARXNG_ENGINES:
        params["engines"] = SEARXNG_ENGINES
    if SEARXNG_TIME_RANGE:
        params["time_range"] = SEARXNG_TIME_RANGE

    headers = {"Accept": "application/json"}
    if SEARXNG_AUTH_HEADER:
        headers["Authorization"] = SEARXNG_AUTH_HEADER

    try:
        resp = await client.get(f"{SEARXNG_URL}/search", params=params, headers=headers)
    except httpx.HTTPError as exc:
        log.error("SearXNG request failed: %s", exc)
        raise HTTPException(status_code=502, detail="Upstream search unavailable")

    if resp.status_code == 403:
        log.error("SearXNG returned 403 - is 'json' enabled in search.formats of settings.yml?")
        raise HTTPException(status_code=502, detail="Upstream refused JSON format")
    if resp.status_code != 200:
        log.error("SearXNG returned %s: %s", resp.status_code, resp.text[:300])
        raise HTTPException(status_code=502, detail=f"Upstream error {resp.status_code}")

    try:
        data = resp.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="Upstream returned invalid JSON")

    results: list[SearchResult] = []
    seen: set[str] = set()
    for item in data.get("results", []):
        link = item.get("url")
        if not link or link in seen:
            continue
        seen.add(link)
        results.append(
            SearchResult(
                link=link,
                title=item.get("title") or None,
                snippet=item.get("content") or None,
            )
        )
        if len(results) >= count:
            break
    return results


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# Accept POST on any path, so it works regardless of how Bifrost forwards the request.
@app.post("/{path:path}", response_model=list[SearchResult])
async def search(body: SearchRequest, request: Request, path: str = "") -> list[SearchResult]:
    count = body.count if body.count and body.count > 0 else DEFAULT_COUNT
    count = min(count, MAX_COUNT)

    log.info("search path=/%s q=%r count=%d", path, body.query, count)
    return await query_searxng(request.app.state.http, body.query, count)
