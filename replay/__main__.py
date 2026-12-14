"""Run with python -m replay --help."""
import argparse
import asyncio
import json
import os
from pathlib import Path

from .engine import Rules, replay
from .storage import load_hdf, run_record, save_hdf, save_summary
from .tape import capture, generate, history, read_csv, write_csv


def main():
    parser = argparse.ArgumentParser(description="TeslaRadar offline research lab")
    cmd = parser.add_subparsers(dest="command", required=True)
    run = cmd.add_parser("run", help="simulate finite historical or synthetic data")
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--csv", type=Path)
    mode.add_argument("--history", nargs=2, metavar=("START", "END"))
    mode.add_argument("--demo", type=int, metavar="COUNT")
    run.add_argument("--lookback", type=int, default=3)
    run.add_argument("--units", type=int, default=5)
    run.add_argument("--cash", type=int, default=1_000_000, help="initial cents")
    run.add_argument("--fee-bps", type=int, default=1)
    run.add_argument("--slip-bps", type=int, default=2)
    run.add_argument("--export", type=Path, help="new CSV file")
    run.add_argument("--archive", type=Path, help="new HDF5 file")
    run.add_argument("--mongo", action="store_true", help="save to TESLARADAR_MONGO_URI")
    verify = cmd.add_parser("verify", help="recompute and verify HDF5 summary and fills")
    verify.add_argument("file", type=Path)
    stream = cmd.add_parser("capture", help="record TSLA last prices with synthetic depth only")
    stream.add_argument("file", type=Path)
    stream.add_argument("--limit", type=int, default=100)
    stream.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if args.command == "capture":
        try:
            n = asyncio.run(capture(args.file, args.limit, args.seconds))
        except TimeoutError:
            parser.exit(2, "capture timeout, check CSV for partial data\n")
        print(f"Recorded {n} last prices with synthetic depth.")
        return
    if args.command == "verify":
        _, _, record = load_hdf(args.file)
    else:
        rules = Rules(args.cash, args.units, args.lookback, args.fee_bps, args.slip_bps)
        if args.csv:
            quotes, source = list(read_csv(args.csv)), "provided-csv"
        elif args.history:
            quotes = list(history(*args.history))
            source = "TSLA-adjusted-close-synthetic-depth:" + "/".join(args.history)
        else:
            quotes = list(generate(1000 if args.demo is None else args.demo))
            source = "synthetic-seed-91"
        session = replay(quotes, rules)
        record = run_record(quotes, session, source)
        if args.export:
            write_csv(args.export, quotes)
        if args.archive:
            save_hdf(args.archive, quotes, session, record)
        if args.mongo:
            from pymongo import MongoClient
            with MongoClient(os.environ["TESLARADAR_MONGO_URI"], serverSelectionTimeoutMS=4000) as db:
                save_summary(db.teslaradar.replays, record)
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
