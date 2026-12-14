import unittest
from dataclasses import replace

from replay.engine import Quote, Rules, Replay, replay


def tick(seq, bid, ask=None, size=10):
    return Quote(seq, seq * 1000, bid, ask or bid + 2, size, size)


TAPE = [tick(1, 99), tick(2, 109), tick(3, 119), tick(4, 89), tick(5, 79)]


class ReplayTest(unittest.TestCase):
    def run_tape(self, tape=TAPE, **kwargs):
        return replay(tape, Rules(lookback=1, **kwargs))

    def test_signal_cannot_fill_at_the_same_price_event(self):
        result = self.run_tape(fee_bps=0, slip_bps=0)
        self.assertEqual([(f.seq, f.quantity, f.price) for f in result.fills],
                         [(3, 1, 121), (5, -1, 79)])
        self.assertEqual(result.summary()["pnl_cents"], -42)
        self.assertEqual(result.summary()["drawdown_cents"], 42)
        self.assertEqual(result.position, 0)

    def test_costs_are_rounded_up_per_fill(self):
        result = self.run_tape(fee_bps=1, slip_bps=1)
        self.assertEqual(result.summary()["pnl_cents"], -46)
        self.assertEqual(result.summary()["fees_cents"], 2)

    def test_capped_partial_fills_and_mark_to_bid(self):
        result = self.run_tape(TAPE[:2] + [tick(3, 119, size=2), tick(4, 119, size=2)],
                               units=3, fee_bps=0, slip_bps=0)
        self.assertEqual([f.quantity for f in result.fills], [2, 1])
        self.assertEqual(result.position, 3)
        self.assertEqual(result.summary()["pnl_cents"], -6)

    def test_no_margin_or_negative_inventory(self):
        result = self.run_tape(TAPE[:3], cash=121, fee_bps=1, slip_bps=0)
        self.assertEqual(result.fills, [])
        self.assertEqual(result.cash, 121)

    def test_prefix_matches_longer_run(self):
        partial = self.run_tape(TAPE[:3])
        self.assertEqual(partial.fills, self.run_tape().fills[:1])
        self.assertEqual(self.run_tape(TAPE[:2]).fills, [])

    def test_bad_quotes_never_mutate_valid_state(self):
        session = Replay(Rules())
        session.step(TAPE[0])
        for bad in [TAPE[0], TAPE[2], tick(2, 50, 40), tick(2, -2), tick(2, 40, size=-1),
                    replace(TAPE[1], time_ms=1000), replace(TAPE[1], bid=1.2)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                session.step(bad)
        session.step(TAPE[1])
        self.assertEqual(session.summary()["ticks"], 2)

    def test_invalid_config_and_empty_input(self):
        for kwargs in [dict(cash=-1), dict(lookback=0), dict(units=0),
                       dict(fee_bps=-1), dict(slip_bps=10000)]:
            with self.assertRaises(ValueError):
                Rules(**kwargs)
        with self.assertRaises(ValueError):
            self.run_tape([])

    def test_zero_depth_defers_fill(self):
        result = self.run_tape(TAPE[:2] + [tick(3, 119, size=0), tick(4, 129)])
        self.assertEqual([f.seq for f in result.fills], [4])
