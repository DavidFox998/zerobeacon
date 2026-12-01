"""TrueHost ledger: append-only, hash-chained JSONL records.

Every TrueHost decision and outcome is a record. Each record carries the
SHA-256 of the previous record's hash, so the chain can be re-verified by
anyone (`truehost ledger --verify`). This is the Flight Recorder pattern
from the Tool Family: a record that can be proved unedited after the fact.

No record ever contains a credential, key, or token.
"""
import hashlib
import json
import os
import time

GENESIS_PREV = "0" * 64


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def record_hash(prev_hash, body):
    return hashlib.sha256((prev_hash + canonical(body)).encode()).hexdigest()


def load_records(path):
    """Return the list of records in a ledger file (empty list if missing)."""
    if not os.path.exists(path):
        return []
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def verify_chain(path):
    """Recompute the chain. Returns (ok, count, error_or_None)."""
    records = load_records(path)
    prev = GENESIS_PREV
    for i, rec in enumerate(records):
        body = {k: v for k, v in rec.items() if k != "hash"}
        if rec.get("prev_hash") != prev:
            return False, i, "prev_hash mismatch at seq %d" % rec.get("seq", i)
        if record_hash(prev, body) != rec.get("hash"):
            return False, i, "hash mismatch at seq %d" % rec.get("seq", i)
        prev = rec["hash"]
    return True, len(records), None


def append_record(path, kind, payload, actor="beacon"):
    """Append one record, hash-chained. Returns the record."""
    records = load_records(path)
    prev = records[-1]["hash"] if records else GENESIS_PREV
    body = {
        "seq": len(records) + 1,
        "ts": time.time(),
        "kind": kind,
        "actor": actor,
        "payload": payload,
    }
    body["prev_hash"] = prev
    body["hash"] = record_hash(prev, body)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(canonical(body) + "\n")
    return body
