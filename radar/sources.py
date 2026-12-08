import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import feedparser
import httpx
import pandas_market_calendars as calendars
import yfinance as yf

SYMBOLS = ("TSLA", "^IXIC", "^GSPC")
FEEDS = {
    "Fed": "https://www.federalreserve.gov/feeds/press_all.xml",
    "ECB": "https://www.ecb.europa.eu/rss/press.html",
}
TOPICS = {
    "미국 정책": "US tariff OR electric vehicle tax credit OR fiscal policy",
    "EU 정책": "European Commission electric vehicle tariffs OR subsidies",
    "중국 정책": "China EV purchase tax OR subsidy OR export controls OR PBOC",
    "세계 경제": "global economy inflation OR oil OR dollar OR central bank",
    "Tesla": "Tesla deliveries OR quarterly results OR factory",
}
GOOGLE_NEWS = "https://news.google.com/rss/search?"
ET = ZoneInfo("America/New_York")


def market_snapshot() -> dict:
    now = datetime.now(timezone.utc)
    date = now.astimezone(ET).date()
    schedule = calendars.get_calendar("NASDAQ").schedule(date - timedelta(days=14), date)
    sessions = schedule.loc[schedule["market_close"] <= now].tail(2)
    previous, latest = [day.date().isoformat() for day in sessions.index]
    rows = {}
    for symbol in SYMBOLS:
        try:
            data = yf.Ticker(symbol).history(period="1mo", auto_adjust=False, raise_errors=True)
            closes = {day.date().isoformat(): row for day, row in data.iterrows()}
            prior, current = closes[previous], closes[latest]
            if not (0 < float(prior.Close) < float("inf") and 0 < float(current.Close) < float("inf")):
                raise ValueError("invalid close")
            rows[symbol] = {
                "previous_close": round(float(prior.Close), 2),
                "close": round(float(current.Close), 2),
                "return_pct": round((current.Close / prior.Close - 1) * 100, 4),
                "volume": int(current.Volume),
            }
        except Exception as exc:
            rows[symbol] = {"error": type(exc).__name__}
    return {"session": latest, "previous_session": previous, "quotes": rows}


async def _feed(client: httpx.AsyncClient, url: str, category: str, official: bool,
                start: datetime, end: datetime) -> list[dict]:
    response = await client.get(url)
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    if feed.bozo and not feed.entries:
        raise ValueError("unreadable feed")
    articles = []
    for entry in feed.entries:
        try:
            published = parsedate_to_datetime(entry.get("published", entry.get("updated", "")))
        except (TypeError, ValueError):
            if not entry.get("published_parsed", entry.get("updated_parsed")):
                continue
            parts = entry.get("published_parsed", entry.get("updated_parsed"))
            published = datetime(*parts[:6], tzinfo=timezone.utc)
        if published.tzinfo is None:
            continue
        link = entry.get("link", "")
        if start <= published <= end and urlsplit(link).scheme == "https" and entry.get("title"):
            articles.append({"category": category, "official": official, "url": link,
                             "published": published.isoformat(), "title": entry.title[:350]})
    return sorted(articles, key=lambda row: row["published"], reverse=True)[:5]


async def _federal_register(client, start, end):
    params = {
        "conditions[term]": "tariff OR electric vehicle",
        "conditions[publication_date][gte]": start.astimezone(ET).date().isoformat(),
        "conditions[publication_date][lte]": end.astimezone(ET).date().isoformat(),
        "per_page": 5, "order": "newest",
    }
    response = await client.get("https://www.federalregister.gov/api/v1/documents.json", params=params)
    response.raise_for_status()
    return [
        {"category": "미국 정부", "official": True, "url": row["html_url"],
         "published": row["publication_date"], "title": row["title"][:350],
         "summary": (row.get("abstract") or "")[:600], "policy_status": row.get("type") or "유형 미확인"}
        for row in response.json()["results"]
        if row.get("title") and row.get("html_url") and row.get("publication_date")
    ]


async def news_snapshot() -> dict:
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=24)
    sources = [(name, url, True) for name, url in FEEDS.items()]
    sources += [(name, GOOGLE_NEWS + urlencode(
        {"q": query + " when:1d", "hl": "en", "gl": "US", "ceid": "US:en"}
    ), False) for name, query in TOPICS.items()]
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        results = await asyncio.gather(_federal_register(client, start, end), *(
            _feed(client, url, name, official, start, end) for name, url, official in sources
        ), return_exceptions=True)
    documents = {}
    failures = []
    for (name, _, _), result in zip([("미국 정부", "", True), *sources], results):
        if isinstance(result, Exception):
            failures.append(name)
        else:
            for item in result:
                documents.setdefault(item["url"], item)
    return {"start": start.isoformat(), "end": end.isoformat(),
            "documents": list(documents.values()), "unavailable": failures}
