"""Local dependency readiness and report-day audit data."""
import asyncio
import json
import os

import httpx


async def readiness():
    chat = os.getenv("CHAT_URL", "http://127.0.0.1:11434/v1").rstrip("/")
    embed = os.getenv("EMBED_URL", "http://127.0.0.1:11434/v1").rstrip("/")
    vector = os.getenv("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
    checks = {
        "chat": (chat + "/models", os.getenv("CHAT_MODEL", "qwen3:1.7b")),
        "embeddings": (embed + "/models", os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b")),
        "qdrant": (vector + "/readyz", None),
    }

    async def check(client, name, url, model):
        try:
            key = os.getenv("CHAT_API_KEY") if name == "chat" else None
            response = await client.get(url, headers={"Authorization": "Bearer " + key} if key else {})
            response.raise_for_status()
            return model is None or any(item.get("id") == model for item in response.json().get("data", []))
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    async with httpx.AsyncClient(timeout=4) as client:
        values = await asyncio.gather(*(check(client, name, *args) for name, args in checks.items()))
    return dict(zip(checks, values))


def audit_record(date, result, elapsed):
    market = result.get("market", {}).get("quotes", {})
    financials = result.get("financials", {})
    warnings = result["warnings"]
    return json.dumps({
        "date_kst": date, "status": "partial" if warnings else "ok",
        "elapsed_seconds": round(elapsed, 2),
        "price_symbols": [symbol for symbol, quote in market.items() if "close" in quote],
        "sec_period": (financials.get("latest") or {}).get("period_end"),
        "news_items": len(result.get("news", {}).get("documents", [])),
        "ranked_sources": len(result.get("sources", [])), "warnings": warnings,
        "reports": [f"{date}.md", f"{date}.en.md"],
    }, ensure_ascii=False, indent=2)
