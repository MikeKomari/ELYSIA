"""Web search for the API backup brain (Claude Code has its own). DuckDuckGo, no key (ADR 0012).

DuckDuckGo has no official search API. The `ddgs` library reads its HTML results page; it is
pinned to the DuckDuckGo backend so queries go to DuckDuckGo only. Accepted risk: DuckDuckGo can
rate-limit or change its page; the tool then returns ok=false and the reply says search failed.
`pip install -U ddgs` picks up fixes.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 10


def _ddg_text(query: str, count: int) -> list[dict]:
    from ddgs import DDGS   # imported lazily: only the backup brain searches
    return DDGS(timeout=TIMEOUT_SECONDS).text(query, max_results=count, backend="duckduckgo", region="wt-wt")


async def web_search(query: str, count: int = 5, search: Callable[[str, int], list[dict]] = _ddg_text) -> dict:
    query = " ".join(query.split())[:400]
    if not query:
        return {"ok": False, "message": "Empty search."}
    count = max(1, min(count, 10))
    try:
        raw = await asyncio.wait_for(asyncio.to_thread(search, query, count), timeout=TIMEOUT_SECONDS + 5)
    except asyncio.TimeoutError:
        log.warning("web search timed out")
        return {"ok": False, "message": "Search is taking too long right now."}
    except Exception as exc:   # ddgs raises RatelimitException / DDGSException; network errors vary
        log.warning("web search failed: %s: %s", type(exc).__name__, exc)
        if "ratelimit" in type(exc).__name__.lower():
            return {"ok": False, "message": "Search is busy right now. Try again in a minute."}
        return {"ok": False, "message": "Search is unavailable right now."}
    results = [{"title": str(r.get("title", "")), "url": str(r.get("href", "")), "snippet": str(r.get("body", ""))}
               for r in (raw or [])[:count]]
    if not results:
        return {"ok": True, "results": [], "message": "No results."}
    return {"ok": True, "results": results}
