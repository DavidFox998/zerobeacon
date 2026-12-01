"""swarm v0: fan out rental attempts across N hosts in parallel.

DRY-RUN ONLY. Each attempt runs the full rent decision path — live offer
lookup, health rank, burned exclusion, price cap, brain route, brain/fire
gate — and records the decision. No instance is created for any attempt.
The outcome recorded is the DECISION (would-rent / held / refused + reason),
never a fabricated provision outcome. Real provision outcomes arrive only
when live rentals exist (v0.1); the board keeps dry-run attempts separate
from live outcomes.
"""
import time
from concurrent.futures import ThreadPoolExecutor

from . import brain as brain_mod
from . import health as health_mod
from . import ledger as ledger_mod


def _one_attempt(args):
    """One dry-run rent decision. Runs in a worker thread."""
    (rank_entry, gpu, cap, brain_base, fire_threshold,
     ledger_path, swarm_id) = args
    offer = rank_entry["offer"]
    host = str(offer.get("host_id"))
    price = offer.get("dph_total")
    intent = (
        "rent a %s GPU box from host %s at $%s per hour, cap $%s per hour, "
        "and watch it provision to SSH within twenty minutes or kill it"
        % (gpu, host, price, cap)
    )
    decision = {"swarm_id": swarm_id, "host_id": host, "offer_id": offer.get("id"),
                "gpu": gpu, "dph_total": price, "decision": "undecided"}
    try:
        receipt = brain_mod.route(brain_base, intent)
        decision["brain_hash"] = receipt.get("hash")
        decision["brain_id"] = receipt.get("id")
        decision["brain_cluster"] = receipt.get("cluster")
    except brain_mod.BrainUnavailable as e:
        decision["decision"] = "held — brain unreachable: %s" % e
        ledger_mod.append_record(ledger_path, "swarm_attempt", decision,
                                 actor="swarm")
        return decision
    try:
        gate = brain_mod.fire(brain_base, intent, threshold=fire_threshold)
        decision["fire"] = {
            "specificity": gate["specificity"],
            "local_fired": gate["local_fired"],
            "live_fired": gate["live_fired"],
            "decision": gate["decision"],
        }
        if not gate["fired"]:
            decision["decision"] = "held — " + gate["decision"]
            ledger_mod.append_record(ledger_path, "swarm_attempt", decision,
                                     actor="swarm")
            return decision
    except brain_mod.BrainUnavailable as e:
        decision["decision"] = "held — brain/fire unreachable: %s" % e
        ledger_mod.append_record(ledger_path, "swarm_attempt", decision,
                                 actor="swarm")
        return decision
    if price is not None and price > cap:
        decision["decision"] = "refused — $%s/hr over cap $%s/hr" % (price, cap)
    else:
        decision["decision"] = (
            "would-rent (dry-run) — no instance created in v0"
        )
    ledger_mod.append_record(ledger_path, "swarm_attempt", decision,
                             actor="swarm")
    return decision


def run_swarm(ranked, gpu, cap, brain_base, fire_threshold, ledger_path, n):
    """Fan out at most n dry-run attempts across the top-ranked offers.

    `ranked` is the health-ranked list from health.rank_offers (burned
    hosts already excluded). Returns the list of attempt decisions.
    """
    swarm_id = "swarm-%d" % int(time.time())
    chosen = ranked[:n]
    args = [
        (entry, gpu, cap, brain_base, fire_threshold, ledger_path, swarm_id)
        for entry in chosen
    ]
    results = []
    if not args:
        return results
    with ThreadPoolExecutor(max_workers=min(len(args), 8)) as pool:
        results = list(pool.map(_one_attempt, args))
    ledger_mod.append_record(
        ledger_path,
        "swarm_run",
        {"swarm_id": swarm_id, "gpu": gpu, "cap": cap,
         "attempts": len(results),
         "would_rent": sum(1 for r in results if r["decision"].startswith("would-rent")),
         "held": sum(1 for r in results if r["decision"].startswith("held")),
         "refused": sum(1 for r in results if r["decision"].startswith("refused")),
         "note": "dry-run only — no instances created"},
        actor="swarm",
    )
    return results
