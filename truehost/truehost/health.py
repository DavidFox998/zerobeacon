"""Host health: seed outcomes + ledger, per-host scoring, ranking, burned set.

Outcome codes (from the seed CSV header):
  ssh_ready         = ready marker read (BOX KIT) or SSH reached
  tailnet_only      = tailnet join, marker never readable
  never_provisioned = stuck loading or stopped at rent, never joined
  exited_early      = exited before any staging

Scoring (documented, transparent — the board shows the formula):
  provision_success_rate = ssh_ready / attempts
  exit_rate              = exited_early / attempts
  median time-to-SSH     = median of recorded tts_seconds (seed rows have
                           none recorded — the board says so, it never invents
                           a number)

Health classes:
  HEALTHY   attempts >= 2 and success >= 0.5
  UNPROVEN  attempts >= 1 and 0 < success < 0.5, or a single ssh_ready
  UNKNOWN   no history at all (live offers from hosts never seen)
  BURNED    attempts >= 1 and success == 0  (excluded from rent, in code)

Ranking (health first, price last): HEALTHY, then UNPROVEN, then UNKNOWN;
within a class by success desc, exit_rate asc, median tts asc (unknown last),
then dph_total asc. BURNED hosts never rank — they are listed separately
as excluded, with the reason.
"""
import csv
import json
import os
import statistics

from . import ledger as ledger_mod

OUTCOMES = ("ssh_ready", "tailnet_only", "never_provisioned", "exited_early")


def load_seed_rows(seed_csv_path):
    """Parse the health-board seed CSV (skips # comment lines)."""
    rows = []
    with open(seed_csv_path, "r", encoding="utf-8") as f:
        lines = [ln for ln in f if not ln.lstrip().startswith("#")]
    reader = csv.DictReader(lines)
    for row in reader:
        rows.append(
            {
                "instance_id": (row.get("instance_id") or "").strip(),
                "gpu": (row.get("gpu") or "").strip(),
                "location": (row.get("location") or "").strip(),
                "host_id": (row.get("host_id") or "").strip() or None,
                "billed_usd_per_hr": (row.get("billed_usd_per_hr") or "").strip()
                or None,
                "outcome": (row.get("outcome") or "").strip(),
                "notes": (row.get("notes") or "").strip(),
            }
        )
    return rows


def import_seed_into_ledger(seed_csv_path, ledger_path):
    """Load seed rows into the ledger (once; skips if already imported).

    Returns (imported_count, already_present_bool). The CSV itself stays
    where it is (goal hidden_files); the ledger holds the imported rows
    with provenance. The CSV is NOT committed to any repo by this step.
    """
    existing = ledger_mod.load_records(ledger_path)
    if any(r.get("kind") == "seed_import" for r in existing):
        return 0, True
    rows = load_seed_rows(seed_csv_path)
    for row in rows:
        ledger_mod.append_record(
            ledger_path,
            "seed_outcome",
            {
                "source": "health-board-seed-2026-10-28.csv",
                "source_note": "Gemma Measure box watches + Vast ticket draft, Oct 25-29 2026",
                **row,
                "tts_seconds": None,
            },
            actor="seed",
        )
    ledger_mod.append_record(
        ledger_path,
        "seed_import",
        {
            "source": "health-board-seed-2026-10-28.csv",
            "rows": len(rows),
            "note": "Seed loaded into the board locally. CSV not committed anywhere.",
        },
        actor="seed",
    )
    return len(rows), False


def host_stats(records):
    """Aggregate outcome records into per-host stats.

    Only kinds seed_outcome / outcome count. Returns dict host_id -> stats,
    plus a totals dict. Records with no host_id count in totals only.
    """
    stats = {}
    totals = {"attempts": 0, "ssh_ready": 0, "tailnet_only": 0,
              "never_provisioned": 0, "exited_early": 0}
    for rec in records:
        if rec.get("kind") not in ("seed_outcome", "outcome"):
            continue
        p = rec.get("payload", {})
        outcome = p.get("outcome")
        if outcome not in OUTCOMES:
            continue
        totals["attempts"] += 1
        totals[outcome] += 1
        host = p.get("host_id")
        if not host:
            continue
        s = stats.setdefault(
            host,
            {"host_id": host, "attempts": 0, "ssh_ready": 0, "tailnet_only": 0,
             "never_provisioned": 0, "exited_early": 0, "tts": [], "gpus": set(),
             "locations": set()},
        )
        s["attempts"] += 1
        s[outcome] += 1
        if p.get("tts_seconds") is not None:
            s["tts"].append(p["tts_seconds"])
        if p.get("gpu"):
            s["gpus"].add(p["gpu"])
        if p.get("location"):
            s["locations"].add(p["location"])
    for host, s in stats.items():
        s["success_rate"] = s["ssh_ready"] / s["attempts"] if s["attempts"] else 0.0
        s["exit_rate"] = s["exited_early"] / s["attempts"] if s["attempts"] else 0.0
        s["median_tts_seconds"] = (
            statistics.median(s["tts"]) if s["tts"] else None
        )
        s["health_class"] = classify(s)
        s["gpus"] = sorted(s["gpus"])
        s["locations"] = sorted(s["locations"])
    totals["success_rate"] = (
        totals["ssh_ready"] / totals["attempts"] if totals["attempts"] else 0.0
    )
    return stats, totals


def classify(s):
    if s["attempts"] >= 1 and s["ssh_ready"] == 0:
        return "BURNED"
    if s["attempts"] >= 2 and s["ssh_ready"] / s["attempts"] >= 0.5:
        return "HEALTHY"
    return "UNPROVEN"


def burned_hosts(stats):
    return sorted(h for h, s in stats.items() if s["health_class"] == "BURNED")


CLASS_ORDER = {"HEALTHY": 0, "UNPROVEN": 1, "UNKNOWN": 2}


def rank_offers(offers, stats):
    """Rank live offers by health, price last.

    Returns (ranked, excluded): ranked is a list of dicts with health info
    attached; excluded is a list of {offer, reason} for burned hosts.
    """
    ranked, excluded = [], []
    for offer in offers:
        host = str(offer.get("host_id"))
        s = stats.get(host)
        if s is not None and s["health_class"] == "BURNED":
            excluded.append(
                {"offer": offer, "reason": "burned host: %d attempt(s), 0 ssh_ready" % s["attempts"]}
            )
            continue
        if s is None:
            health = {"health_class": "UNKNOWN", "success_rate": None,
                      "exit_rate": None, "median_tts_seconds": None, "attempts": 0}
        else:
            health = s
        ranked.append({"offer": offer, "health": health})
    def key(item):
        h = item["health"]
        return (
            CLASS_ORDER[h["health_class"]],
            -(h["success_rate"] if h["success_rate"] is not None else -1),
            h["exit_rate"] if h["exit_rate"] is not None else 99,
            h["median_tts_seconds"] if h["median_tts_seconds"] is not None else float("inf"),
            item["offer"].get("dph_total") or float("inf"),
        )
    ranked.sort(key=key)
    return ranked, excluded
