"""Strict CSV tapes and optional, read-only TSLA price capture."""
import asyncio
import csv
from dataclasses import astuple, fields
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from random import Random

from .engine import Quote

HEADER = tuple(f.name for f in fields(Quote))


def generate(count: int, seed: int = 91):
    """Reproducible synthetic order-book snapshots, one instrument only."""
    rng = Random(seed)
    bid = 20_000
    for i in range(1, count + 1):
        bid = max(100, bid + rng.randint(-20, 20))
        yield Quote(i, 1_735_891_200_000 + i * 100, bid, bid + rng.randint(1, 8),
                    rng.randint(0, 8), rng.randint(0, 8))


def read_csv(path: Path):
    previous = None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        if tuple(next(reader, [])) != HEADER:
            raise ValueError(f"expected columns {HEADER}")
        for row in reader:
            try:
                quote = Quote(*map(int, row))
                quote.validate(previous)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"line {reader.line_num}: {exc}") from exc
            previous = quote
            yield quote
        if previous is None:
            raise ValueError("empty CSV")


def from_price(seq, time_ms, price):
    # Last trades and adjusted closes do not provide depth. Explicit synthetic overlay.
    cents = int((Decimal(str(price)) * 100).to_integral_value(rounding=ROUND_HALF_UP))
    return Quote(seq, time_ms, cents - 1, cents + 1, 1, 1)


def history(start: str, end: str):
    import yfinance as yf
    from datetime import date

    if date.fromisoformat(end) <= date.fromisoformat(start):
        raise ValueError("end must be after start")
    frame = yf.Ticker("TSLA").history(start=start, end=end, auto_adjust=True,
                                      interval="1d", raise_errors=True, timeout=15)
    previous = None
    for i, (stamp, price) in enumerate(frame["Close"].items(), 1):
        # Provider date labels, not intraday publication or execution timestamps.
        quote = from_price(i, int(stamp.timestamp() * 1000), price)
        quote.validate(previous)
        yield quote
        previous = quote


class Recorder:
    def __init__(self, writer, limit):
        self.writer = writer
        self.limit = limit
        self.count = 0
        self.last_ms = -1
        self.done = asyncio.Event()

    def accept(self, message):
        if message.get("id") != "TSLA" or self.done.is_set():
            return
        try:
            ms = int(message["time"])
            if ms <= self.last_ms or ms <= 0:
                return
            quote = from_price(self.count + 1, ms, message["price"])
            quote.validate(None if not self.count else self.previous)
        except (KeyError, ValueError, TypeError, ArithmeticError):
            return
        self.writer.writerow(astuple(quote))
        self.previous = quote
        self.last_ms = ms
        self.count += 1
        if self.count >= self.limit:
            self.done.set()


async def capture(path: Path, limit: int, seconds: int):
    """Bounded live capture only. There is no connection to the simulator here."""
    import yfinance as yf
    if min(limit, seconds) < 1:
        raise ValueError("positive capture limits required")
    async with asyncio.timeout(seconds):
        async with yf.AsyncWebSocket(verbose=False) as socket:
            await socket.subscribe(["TSLA"])
            with path.open("x", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(HEADER)
                recorder = Recorder(writer, limit)
                listening = asyncio.create_task(socket.listen(recorder.accept))
                finished = asyncio.create_task(recorder.done.wait())
                try:
                    done, _ = await asyncio.wait([listening, finished], return_when=asyncio.FIRST_COMPLETED)
                    if listening in done:
                        listening.result()
                        if not recorder.done.is_set():
                            raise ConnectionError("stream ended early")
                finally:
                    listening.cancel()
                    finished.cancel()
                    await asyncio.gather(listening, finished, return_exceptions=True)
    return recorder.count


def write_csv(path: Path, quotes):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(map(astuple, quotes))
