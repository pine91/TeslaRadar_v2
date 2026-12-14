"""Deterministic, single-instrument simulation with integer money and finite depth."""
from collections import deque
from dataclasses import asdict, dataclass
from typing import Iterable


@dataclass(frozen=True, slots=True)
class Quote:
    seq: int
    time_ms: int
    bid: int
    ask: int
    bid_size: int
    ask_size: int

    def validate(self, previous: "Quote | None") -> None:
        values = (self.seq, self.time_ms, self.bid, self.ask, self.bid_size, self.ask_size)
        if any(type(x) is not int or not 0 <= x < 2**63 for x in values):
            raise ValueError("quote fields must be nonnegative int64 values")
        if not 0 < self.bid <= self.ask <= 10**9 or max(self.bid_size, self.ask_size) > 10**9:
            raise ValueError("invalid quote prices or depth")
        if self.seq != (previous.seq + 1 if previous else 1):
            raise ValueError("missing, duplicate or reordered sequence")
        if previous and self.time_ms <= previous.time_ms:
            raise ValueError("time_ms must increase strictly")


@dataclass(frozen=True, slots=True)
class Rules:
    cash: int = 1_000_000
    units: int = 1
    lookback: int = 3
    fee_bps: int = 1
    slip_bps: int = 2

    def __post_init__(self):
        if (any(type(v) is not int for v in asdict(self).values())
                or not 0 < self.cash <= 10**15 or not 0 < self.units <= 10**6
                or not 0 < self.lookback <= 10**6 or not 0 <= self.fee_bps < 10_000
                or not 0 <= self.slip_bps < 10_000):
            raise ValueError("invalid replay parameters")


@dataclass(frozen=True, slots=True)
class Fill:
    seq: int
    quantity: int
    price: int
    fee: int


def cost(cents: int, bps: int) -> int:
    return (cents * bps + 9999) // 10_000


class Replay:
    """Mark inventory at the bid. Targets computed at t apply only at t+1."""
    def __init__(self, rules: Rules):
        self.rules = rules
        self.position = self.target = self.drawdown = self.fees = 0
        self.cash = self.equity = self.peak = rules.cash
        self.previous: Quote | None = None
        self.fills: list[Fill] = []
        self.mids = deque(maxlen=rules.lookback)

    def _match(self, quote: Quote):
        delta = self.target - self.position
        if not delta:
            return
        if delta > 0:
            price = quote.ask + cost(quote.ask, self.rules.slip_bps)
            # Integer floor enforces price * size + ceil(fee) <= available cash.
            affordable = self.cash * 10_000 // (price * (10_000 + self.rules.fee_bps))
            quantity = min(delta, quote.ask_size, affordable)
        else:
            price = max(1, quote.bid - cost(quote.bid, self.rules.slip_bps))
            quantity = -min(-delta, quote.bid_size)
        if quantity:
            fee = cost(abs(quantity) * price, self.rules.fee_bps)
            self.cash -= quantity * price + fee
            self.position += quantity
            self.fees += fee
            self.fills.append(Fill(quote.seq, quantity, price, fee))

    def step(self, quote: Quote) -> None:
        quote.validate(self.previous)
        self._match(quote)
        self.equity = self.cash + self.position * quote.bid
        self.peak = max(self.peak, self.equity)
        self.drawdown = max(self.drawdown, self.peak - self.equity)
        mid2 = quote.bid + quote.ask
        if len(self.mids) == self.rules.lookback:
            self.target = self.rules.units if mid2 > self.mids[0] else 0
        self.mids.append(mid2)
        self.previous = quote

    def summary(self) -> dict:
        if self.previous is None:
            raise ValueError("empty replay")
        return {
            "ticks": self.previous.seq, "fills": len(self.fills),
            "cash_cents": self.cash, "position": self.position,
            "equity_cents": self.equity, "pnl_cents": self.equity - self.rules.cash,
            "fees_cents": self.fees, "drawdown_cents": self.drawdown,
        }


def replay(quotes: Iterable[Quote], rules: Rules) -> Replay:
    session = Replay(rules)
    for quote in quotes:
        session.step(quote)
    if session.previous is None:
        raise ValueError("empty replay")
    return session
