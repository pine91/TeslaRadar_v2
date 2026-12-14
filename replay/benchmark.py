"""Measure synchronous pipe round trips, checking every C++ feature against Python."""
import argparse
import json
import math
import platform
import subprocess
from collections import deque
from pathlib import Path
from time import perf_counter_ns

from .tape import generate


def features(tape):
    window = deque(maxlen=32)
    for q in tape:
        window.append(q.ask - q.bid)
        yield q.seq, q.bid + q.ask, q.bid_size - q.ask_size, max(window)


def percentiles(latencies):
    times = sorted(latencies)
    return {f"p{p}_us": round(times[math.ceil(len(times) * p / 100) - 1] / 1000, 3)
            for p in (50, 95, 99)}


def benchmark(binary: Path, count: int, batch: int, warmup: int = 20):
    if not 1 <= batch <= 4096 or count < 1 or count % batch or warmup < 0:
        raise ValueError("count must be a positive multiple of batch (1..4096)")
    tape = list(generate(count + warmup * batch))
    expected = list(features(tape))
    samples = []
    with subprocess.Popen([str(binary.resolve())], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as process:
        try:
            for i in range(0, len(tape), batch):
                rows = (f"{q.seq} {q.bid} {q.ask} {q.bid_size} {q.ask_size}"
                        for q in tape[i:i + batch])
                packet = (str(batch) + " " + " ".join(rows) + "\n").encode("ascii")
                start = perf_counter_ns()
                process.stdin.write(packet)
                process.stdin.flush()
                line = process.stdout.readline()
                elapsed = perf_counter_ns() - start
                if list(map(int, line.split())) != [x for row in expected[i:i + batch] for x in row]:
                    raise ValueError(f"native output differs at batch starting {i + 1}")
                if i >= warmup * batch:
                    samples.append(elapsed)
            process.stdin.close()
            if process.wait(timeout=5):
                raise RuntimeError("worker exited abnormally")
        finally:
            if process.poll() is None:
                process.kill()
    return {"system": platform.system(), "machine": platform.machine(), "batch": batch,
            "checked_ticks": len(tape), "timed_batches": len(samples),
            "warmup_batches": warmup, "rtt": percentiles(samples),
            "amortized_us_per_quote": round(sum(samples) / count / 1000, 3)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--count", type=int, default=6400)
    parser.add_argument("--batch", type=int, nargs="+", default=[1, 32])
    args = parser.parse_args()
    print(json.dumps([benchmark(args.binary, args.count, b) for b in args.batch], indent=2))
