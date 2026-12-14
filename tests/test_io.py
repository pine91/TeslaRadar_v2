import asyncio
import csv
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from replay.benchmark import benchmark, percentiles
from replay.engine import Rules, replay
from replay.storage import load_hdf, run_record, save_hdf, save_summary
from replay.tape import Recorder, capture, generate, history, read_csv, write_csv


def available(name):
    spec = importlib.util.find_spec(name)
    return spec and spec.origin


class TapeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "fixture"
        self.quotes = list(generate(100))
        self.session = replay(self.quotes, Rules())
        self.record = run_record(self.quotes, self.session, "synthetic")

    def test_csv_roundtrip_and_exclusive_output(self):
        write_csv(self.file, self.quotes)
        self.assertEqual(list(read_csv(self.file)), self.quotes)
        with self.assertRaises(FileExistsError):
            write_csv(self.file, [])

    def test_corrupt_csv_fails_at_line(self):
        write_csv(self.file, self.quotes[:1] * 2)
        with self.assertRaisesRegex(ValueError, "line 3"):
            list(read_csv(self.file))

    def test_capture_ignores_other_symbols_stale_and_malformed_messages(self):
        output = io.StringIO()
        recorder = Recorder(csv.writer(output), 2)
        for symbol, time, value in [("OTHER", 1, 8), ("TSLA", 2, "9.995"), ("TSLA", 2, 3),
                                    ("TSLA", 1, 3), ("TSLA", 3, "nan"), ("TSLA", 4, 11),
                                    ("TSLA", 5, 12)]:
            recorder.accept({"id": symbol, "time": time, "price": value})
        self.assertTrue(recorder.done.is_set())
        self.assertEqual(output.getvalue().splitlines(), ["1,2,999,1001,1,1", "2,4,1099,1101,1,1"])

    @unittest.skipUnless(available("yfinance"), "optional market data")
    def test_history_is_offline_and_price_overlay_explicit(self):
        import pandas as pd
        frame = pd.DataFrame({"Close": [10.1, 10.2]}, index=pd.date_range("2025-01-02", periods=2, tz="UTC"))
        with patch("yfinance.Ticker") as factory:
            factory.return_value.history.return_value = frame
            tape = list(history("2025-01-02", "2025-01-04"))
        self.assertEqual((tape[0].bid, tape[1].ask), (1009, 1021))
        self.assertTrue(factory.return_value.history.call_args.kwargs["auto_adjust"])

    @unittest.skipUnless(available("yfinance"), "optional market data")
    def test_websocket_stops_at_requested_count(self):
        class Feed:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def subscribe(self, symbols):
                self.symbol = symbols[0]

            async def listen(self, callback):
                callback(dict(id=self.symbol, time=10000, price="41.25"))
                await asyncio.Event().wait()

        with patch("yfinance.AsyncWebSocket", return_value=Feed()):
            self.assertEqual(asyncio.run(capture(self.file, 1, 2)), 1)
        self.assertEqual(list(read_csv(self.file))[0].ask, 4126)

    @unittest.skipUnless(available("h5py"), "optional HDF5")
    def test_replay_archive_and_tamper_detection(self):
        import h5py
        save_hdf(self.file, self.quotes, self.session, self.record)
        quotes, session, record = load_hdf(self.file)
        self.assertEqual((quotes, session.fills, record), (self.quotes, self.session.fills, self.record))
        with h5py.File(self.file, "r+") as db:
            db["fills"][0, 1] = 9999
        with self.assertRaisesRegex(ValueError, "differs"):
            load_hdf(self.file)

    @unittest.skipUnless(available("h5py"), "optional HDF5")
    def test_empty_fill_archive(self):
        tape = self.quotes[:1]
        session = replay(tape, Rules())
        save_hdf(self.file, tape, session, run_record(tape, session, "test"))
        self.assertEqual(load_hdf(self.file)[1].fills, [])

    @unittest.skipUnless(available("mongomock"), "optional MongoDB mock")
    def test_mongo_upsert_is_idempotent(self):
        import mongomock
        collection = mongomock.MongoClient().lab.runs
        save_summary(collection, self.record)
        save_summary(collection, self.record)
        self.assertEqual(collection.count_documents({}), 1)
        self.assertEqual(collection.find_one(), self.record)

    def test_nearest_rank(self):
        self.assertEqual(percentiles([1000, 3000, 2000, 4000]),
                         {"p50_us": 2, "p95_us": 4, "p99_us": 4})

    @unittest.skipUnless(os.getenv("RADAR_WORKER"), "optional C++ binary")
    def test_equivalence_across_batches(self):
        for batch in (1, 32, 64):
            self.assertEqual(benchmark(Path(os.environ["RADAR_WORKER"]), 128, batch, 0)["checked_ticks"], 128)

    @unittest.skipUnless(available("PySide6") and available("h5py"), "optional Qt")
    def test_qt_view_uses_verified_fills(self):
        from replay.viewer import QApplication, QTableWidget, window
        app = QApplication.instance() or QApplication([])
        save_hdf(self.file, self.quotes, self.session, self.record)
        view = window(self.file)
        self.assertEqual(view.findChild(QTableWidget).rowCount(), len(self.session.fills))
        view.close()
        app.processEvents()
