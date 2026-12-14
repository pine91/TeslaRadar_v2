"""Exchange timing and consensus cutoffs with fixed inputs."""
from datetime import datetime
import unittest

import pandas_market_calendars as calendars

from radar.research import ET, event_window, surprises


class EventTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schedule = calendars.get_calendar("NASDAQ").schedule("2025-01-02", "2025-01-08")

    def test_session_boundaries(self):
        for day, hh, mm, end, label in [
            (3, 15, 59, 3, "intraday"), (3, 16, 0, 3, "intraday"), (3, 16, 1, 6, "after_close"),
            (4, 12, 0, 6, "non_trading_day"), (6, 9, 0, 6, "before_open"),
        ]:
            with self.subTest(day=day, hour=hh, minute=mm):
                stamp = datetime(2025, 1, day, hh, mm, tzinfo=ET)
                event = event_window(stamp, self.schedule, datetime(2025, 1, 6, 10, tzinfo=ET))
                self.assertEqual(event["timing"], label)
                self.assertEqual(event["after"], f"2025-01-{end:02d}")
                self.assertEqual(event["complete"], end == 3)

    def test_latest_strictly_preceding_estimate(self):
        rows = [dict(metric="revenue_musd", date=f"2025-01-{d:02d}", value=100+d,
                     url="https://ir.tesla.com/") for d in [1, 2, 3, 4]]
        period = {"consensus": rows, "earnings": {"date": "2025-01-03"}}
        result = surprises(period, {"revenue_musd": 110})
        self.assertEqual(result["revenue_musd"]["delta"], 8)
        period["consensus"] = rows[2:]
        self.assertFalse(surprises(period, {"revenue_musd": 110}))
