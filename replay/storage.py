"""Optional adapters. Core replay has no extra dependencies."""
import hashlib
import json
from dataclasses import asdict, astuple
from pathlib import Path

from .engine import Quote, Rules, replay
from .tape import HEADER


def run_record(quotes, session, source):
    digest = hashlib.sha256()
    for q in quotes:
        digest.update((",".join(map(str, astuple(q))) + "\n").encode("ascii"))
    inputs = {"schema": 1, "source": source, "sha256": digest.hexdigest(),
              "rules": asdict(session.rules)}
    identity = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return {"_id": identity, **inputs, "summary": session.summary()}


def save_hdf(path: Path, quotes, session, record):
    import h5py
    import numpy as np

    with h5py.File(path, "x") as db:
        db.attrs["record"] = json.dumps(record, sort_keys=True)
        db.attrs["columns"] = ",".join(HEADER)
        db.create_dataset("quotes", data=np.array([astuple(q) for q in quotes], dtype="i8"),
                          compression="gzip", shuffle=True)
        db.create_dataset("fills", data=np.array([astuple(f) for f in session.fills],
                                                  dtype="i8").reshape((-1, 4)))


def load_hdf(path: Path):
    import h5py

    with h5py.File(path, "r") as db:
        record = json.loads(db.attrs["record"])
        if record["schema"] != 1 or db.attrs["columns"] != ",".join(HEADER):
            raise ValueError("unsupported quote archive")
        quotes = [Quote(*row) for row in db["quotes"][:].tolist()]
        session = replay(quotes, Rules(**record["rules"]))
        if (record != run_record(quotes, session, record["source"])
                or db["fills"][:].tolist() != [list(astuple(f)) for f in session.fills]):
            raise ValueError("archive differs from replay")
    return quotes, session, record


def save_summary(collection, record):
    return collection.replace_one({"_id": record["_id"]}, record, upsert=True)
