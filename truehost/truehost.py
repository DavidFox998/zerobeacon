#!/usr/bin/env python3
"""TrueHost v0 — Vast-only GPU broker CLI. Stdlib only.

Ranks hosts by LIVE provision outcomes (success rate, time-to-SSH, exit
rate), not by price alone. Burned-host exclusion is enforced in code.
Every rent/watch/kill decision is routed through ZeroBeacon `brain` with an
intent string, and gated by `brain/fire`; held intents go to David, never
auto-execute.

v0 is DRY-RUN ONLY for anything that would spend: `rent`, `kill`, and
`swarm` compute the full decision and print the exact API call they WOULD
make, but never create or destroy an instance. `--live` is refused.
Read-only commands (search, rank, watch, status, board, ledger) run live
against the Vast API and the ZeroBeacon API.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from truehost import board as board_mod
from truehost import brain as brain_mod
from truehost import consensus as consensus_mod
from truehost import health as health_mod
from truehost import ledger as ledger_mod
from truehost import swarm as swarm_mod
from truehost import vast as vast_mod

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
LEDGER_PATH = os.path.join(DATA_DIR, "ledger.jsonl")
CONFIG_PATH = os.path.join(ROOT, "config.json")
SEED_CSV = os.path.join(
    os.path.expanduser("~"),
    "workspace/goals/truehost-gpu-broker/hidden_files/health-board-seed-2026-10-28.csv",
)


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _hours_remaining_today():
    """Hours left in David's day (America/Los_Angeles), not the VM's clock.

    The VM runs on UTC; a per-day spend cap means David's day. Falls back
    to local time if the tz database is missing (fail-safe direction is to
    overestimate the remaining hours, which makes the cap stricter)."""
    try:
        from zoneinfo import ZoneInfo
        now = time.time()
        lt = time.localtime(now)
        # Convert to LA wall time via the UTC offset of the zone at now.
        import datetime
        la = datetime.datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles"))
        return max(0.0, 24 - la.hour - la.minute / 60.0 - la.second / 3600.0)
    except Exception:
        lt = time.localtime()
        return max(0.0, (24 - lt.tm_hour) - lt.tm_min / 60.0 - lt.tm_sec / 3600.0)


def _projected_day_spend(new_dph, cfg):
    """Account-wide projection: running instances + the new rental, for the
    rest of today. Honest and simple; v0 has no per-TrueHost spend history."""
    hours = _hours_remaining_today()
    total = 0.0
    try:
        for inst in vast_mod.list_instances():
            total += float(inst.get("dph_total") or 0) * hours
    except Exception:
        pass
    if new_dph:
        total += float(new_dph) * hours
    return total, hours


def _brain_route_or_hold(cfg, intent):
    """Route an intent through brain. Returns (receipt, error)."""
    try:
        return brain_mod.route(cfg["brain_base"], intent), None
    except brain_mod.BrainUnavailable as e:
        return None, str(e)


def _brain_gate_or_hold(cfg, intent):
    """Fire gate. Returns (gate_dict, error)."""
    try:
        return brain_mod.fire(cfg["brain_base"], intent,
                              threshold=cfg.get("fire_threshold", 0.5)), None
    except brain_mod.BrainUnavailable as e:
        return None, str(e)


def cmd_seed(args, cfg):
    n, already = health_mod.import_seed_into_ledger(SEED_CSV, LEDGER_PATH)
    if already:
        print("seed already imported — ledger unchanged")
    else:
        print("imported %d seed outcome rows into %s" % (n, LEDGER_PATH))
    stats, totals = health_mod.host_stats(ledger_mod.load_records(LEDGER_PATH))
    print("totals: %d attempts, %d ssh_ready (%.1f%% success), %d burned hosts"
          % (totals["attempts"], totals["ssh_ready"],
             totals["success_rate"] * 100, len(health_mod.burned_hosts(stats))))


def cmd_search(args, cfg):
    cap = args.cap if args.cap is not None else cfg["per_rental_cap_usd_per_hr"]
    offers = vast_mod.search_offers(args.gpu, max_dph_total=None,
                                    limit=args.limit)
    records = ledger_mod.load_records(LEDGER_PATH)
    stats, _ = health_mod.host_stats(records)
    ranked, excluded = health_mod.rank_offers(offers, stats)
    if args.json:
        print(json.dumps(
            [{"offer_id": r["offer"].get("id"), "host_id": r["offer"].get("host_id"),
              "gpu": r["offer"].get("gpu_name"), "location": r["offer"].get("geolocation"),
              "dph_total": r["offer"].get("dph_total"),
              "health_class": r["health"]["health_class"],
              "success_rate": r["health"]["success_rate"],
              "attempts": r["health"]["attempts"]} for r in ranked],
            indent=2))
        return
    print("live offers for %s (cheapest-first from Vast, re-ranked by health):"
          % args.gpu)
    print("%-10s %-8s %-28s %8s  %-9s %6s %5s" % (
        "offer_id", "host_id", "location", "$/hr", "health", "succ%", "att"))
    shown = 0
    for r in ranked:
        o, h = r["offer"], r["health"]
        if o.get("dph_total") is not None and o["dph_total"] > cap:
            continue
        succ = ("%.0f%%" % (h["success_rate"] * 100)) if h["success_rate"] is not None else "?"
        print("%-10s %-8s %-28s %8.4f  %-9s %6s %5d" % (
            o.get("id"), o.get("host_id"), (o.get("geolocation") or "")[:28],
            o.get("dph_total") or 0, h["health_class"], succ, h["attempts"]))
        shown += 1
        if shown >= args.limit:
            break
    over_cap = sum(1 for o in offers if (o.get("dph_total") or 0) > cap)
    print("%d ranked (under cap $%.2f/hr), %d over cap, %d excluded as burned"
          % (shown, cap, over_cap, len(excluded)))
    for e in excluded[:10]:
        print("  excluded host %s (%s)" % (e["offer"].get("host_id"), e["reason"]))


def cmd_rank(args, cfg):
    records = ledger_mod.load_records(LEDGER_PATH)
    stats, totals = health_mod.host_stats(records)
    print("known hosts: %d attempts, %d ssh_ready (%.1f%%)"
          % (totals["attempts"], totals["ssh_ready"], totals["success_rate"] * 100))
    print("%-8s %-9s %5s %5s %7s %7s  %s" % (
        "host_id", "class", "att", "ok", "succ%", "exit%", "median tts"))
    order = {"HEALTHY": 0, "UNPROVEN": 1, "BURNED": 2}
    for h in sorted(stats, key=lambda x: (order[stats[x]["health_class"]],
                                          -stats[x]["success_rate"])):
        s = stats[h]
        tts = ("%.0fs" % s["median_tts_seconds"]) if s["median_tts_seconds"] is not None else "not recorded"
        print("%-8s %-9s %5d %5d %6.0f%% %6.0f%%  %s" % (
            h, s["health_class"], s["attempts"], s["ssh_ready"],
            s["success_rate"] * 100, s["exit_rate"] * 100, tts))
    print("burned (excluded from rent): %s" % ", ".join(health_mod.burned_hosts(stats)))


def cmd_rent(args, cfg):
    if args.live:
        print("ERROR: --live is refused in v0. TrueHost v0 is dry-run only: "
              "it plans the rental and records the decision, but never creates "
              "an instance. Live execution is v0.1, on David's word.")
        sys.exit(2)
    cap = args.cap if args.cap is not None else cfg["per_rental_cap_usd_per_hr"]
    offers = vast_mod.search_offers(args.gpu, max_dph_total=None, limit=50)
    records = ledger_mod.load_records(LEDGER_PATH)
    stats, _ = health_mod.host_stats(records)
    ranked, excluded = health_mod.rank_offers(offers, stats)
    if args.host:
        pick = [r for r in ranked if str(r["offer"].get("host_id")) == str(args.host)]
        if not pick:
            burned = [e for e in excluded if str(e["offer"].get("host_id")) == str(args.host)]
            reason = ("host %s is BURNED — %s" % (args.host, burned[0]["reason"])
                      if burned else "host %s has no live offer for %s" % (args.host, args.gpu))
            print("REFUSED: " + reason)
            ledger_mod.append_record(LEDGER_PATH, "rent_refused",
                                     {"gpu": args.gpu, "host_id": args.host,
                                      "reason": reason})
            sys.exit(3)
        choice = pick[0]
    else:
        under = [r for r in ranked if (r["offer"].get("dph_total") or 1e9) <= cap]
        if not under:
            print("REFUSED: no live %s offer under cap $%.2f/hr "
                  "(cheapest live offer: $%.4f/hr)"
                  % (args.gpu, cap,
                     min((o.get("dph_total") or 1e9) for o in offers)))
            ledger_mod.append_record(LEDGER_PATH, "rent_refused",
                                     {"gpu": args.gpu, "cap": cap,
                                      "reason": "no offer under cap"})
            sys.exit(3)
        choice = under[0]
    offer = choice["offer"]
    price = offer.get("dph_total")
    proj, hours = _projected_day_spend(price, cfg)
    if proj > cfg["per_day_cap_usd"]:
        print("REFUSED: projected day spend $%.2f over per-day cap $%.2f "
              "(%.1f hours left today)" % (proj, cfg["per_day_cap_usd"], hours))
        ledger_mod.append_record(LEDGER_PATH, "rent_refused",
                                 {"gpu": args.gpu, "host_id": offer.get("host_id"),
                                  "dph_total": price, "projected_day_spend": round(proj, 2),
                                  "reason": "per-day cap"})
        sys.exit(3)
    intent = ("rent a %s GPU box from host %s at $%s per hour, cap $%s per hour, "
              "and watch it provision to SSH within twenty minutes or kill it"
              % (args.gpu, offer.get("host_id"), price, cap))
    receipt, err = _brain_route_or_hold(cfg, intent)
    if err:
        print("HELD: brain unreachable (%s) — spend decisions fail closed. "
              "No rental planned." % err)
        ledger_mod.append_record(LEDGER_PATH, "rent_held",
                                 {"gpu": args.gpu, "host_id": offer.get("host_id"),
                                  "reason": "brain unreachable: %s" % err})
        sys.exit(4)
    gate, err = _brain_gate_or_hold(cfg, intent)
    if err:
        print("HELD: brain/fire unreachable (%s) — no rental planned." % err)
        ledger_mod.append_record(LEDGER_PATH, "rent_held",
                                 {"gpu": args.gpu, "host_id": offer.get("host_id"),
                                  "reason": "brain/fire unreachable: %s" % err})
        sys.exit(4)
    if not gate["fired"]:
        print("HELD: brain/fire gate — %s (specificity %.2f < threshold %.2f). "
              "Held for David; no rental planned."
              % (gate["decision"], gate["specificity"], gate["threshold"]))
        ledger_mod.append_record(LEDGER_PATH, "rent_held",
                                 {"gpu": args.gpu, "host_id": offer.get("host_id"),
                                  "brain_hash": receipt.get("hash"),
                                  "fire": gate})
        sys.exit(5)
    print("DRY-RUN plan (v0 — NOT executed):")
    print("  host %s (%s), %s, $%.4f/hr, health %s (success %s, %d attempt(s))"
          % (offer.get("host_id"), offer.get("geolocation"), offer.get("gpu_name"),
             price, choice["health"]["health_class"],
             ("%.0f%%" % (choice["health"]["success_rate"] * 100))
             if choice["health"]["success_rate"] is not None else "?",
             choice["health"]["attempts"]))
    print("  brain route: %s (hash %s), fire: specificity %.2f >= %.2f"
          % (receipt.get("cluster"), receipt.get("hash"),
             gate["specificity"], gate["threshold"]))
    print("  projected day spend: $%.2f (cap $%.2f)" % (proj, cfg["per_day_cap_usd"]))
    print("  WOULD call: PUT /api/v0/asks/%s/ {\"price\": %s}" % (offer.get("id"), price))
    print("  (no instance created — v0 dry-run only)")
    ledger_mod.append_record(LEDGER_PATH, "rent_planned",
                             {"gpu": args.gpu, "host_id": offer.get("host_id"),
                              "offer_id": offer.get("id"), "dph_total": price,
                              "health_class": choice["health"]["health_class"],
                              "brain_hash": receipt.get("hash"),
                              "brain_id": receipt.get("id"),
                              "fire": {"specificity": gate["specificity"],
                                      "threshold": gate["threshold"],
                                      "fired": gate["fired"]},
                              "projected_day_spend": round(proj, 2),
                              "executed": False,
                              "note": "dry-run only — no instance created"})


def _watch_verdict(inst, cfg):
    """Apply the Gemma kill rules to one live instance record."""
    now = time.time()
    start = inst.get("start_date") or now
    age_min = (now - start) / 60.0
    status = inst.get("actual_status") or inst.get("cur_state") or "unknown"
    promise = status == "running"
    if promise:
        return "KEEP", "running (promise met)", age_min
    if age_min < cfg["watch_promise_minutes"]:
        return "WATCHING", "no promise yet, inside the %d-minute window" % cfg["watch_promise_minutes"], age_min
    if age_min < cfg["watch_cull_minutes"]:
        return "KILL", "no promise by the %d-minute mark (20-minute rule)" % cfg["watch_promise_minutes"], age_min
    return "CULL", "no promise after %d minutes (1-hour cull)" % cfg["watch_cull_minutes"], age_min


def cmd_watch(args, cfg):
    inst = vast_mod.get_instance(args.instance_id)
    if not inst:
        print("no live instance %s (it may have exited already)" % args.instance_id)
        sys.exit(6)
    verdict, why, age = _watch_verdict(inst, cfg)
    print("instance %s (%s, %s): age %.1f min, status %s"
          % (inst.get("id"), inst.get("label"), inst.get("gpu_name"), age,
             inst.get("actual_status")))
    print("verdict: %s — %s" % (verdict, why))
    if verdict in ("KILL", "CULL"):
        print("DRY-RUN: would destroy %s — not executed in v0. "
              "Use `truehost kill %s --reason ...` to record the decision."
              % (inst.get("id"), inst.get("id")))
    ledger_mod.append_record(LEDGER_PATH, "watch",
                             {"instance_id": inst.get("id"),
                              "label": inst.get("label"),
                              "age_minutes": round(age, 1),
                              "status": inst.get("actual_status"),
                              "verdict": verdict, "reason": why,
                              "executed": False})
    if args.poll and verdict == "WATCHING":
        deadline = time.time() + args.max * 60
        while time.time() < deadline:
            time.sleep(args.poll)
            inst = vast_mod.get_instance(args.instance_id)
            if not inst:
                print("instance %s is gone from the live list" % args.instance_id)
                break
            verdict, why, age = _watch_verdict(inst, cfg)
            print("[%.1f min] verdict: %s — %s" % (age, verdict, why))
            if verdict != "WATCHING":
                break


def cmd_kill(args, cfg):
    if args.live:
        print("ERROR: --live is refused in v0. Kill is dry-run only: the "
              "decision is recorded, the destroy is NOT executed.")
        sys.exit(2)
    inst = vast_mod.get_instance(args.instance_id)
    label = (inst or {}).get("label", "not currently listed")
    intent = ("kill GPU instance %s (%s) because %s; record the outcome on "
              "the TrueHost health board and re-roll onto a healthy host"
              % (args.instance_id, label, args.reason or "it failed the watch rules"))
    receipt, err = _brain_route_or_hold(cfg, intent)
    if err:
        print("HELD: brain unreachable (%s) — kill decisions fail closed." % err)
        ledger_mod.append_record(LEDGER_PATH, "kill_held",
                                 {"instance_id": args.instance_id,
                                  "reason": "brain unreachable: %s" % err})
        sys.exit(4)
    gate, err = _brain_gate_or_hold(cfg, intent)
    if err:
        print("HELD: brain/fire unreachable (%s)." % err)
        ledger_mod.append_record(LEDGER_PATH, "kill_held",
                                 {"instance_id": args.instance_id,
                                  "reason": "brain/fire unreachable: %s" % err})
        sys.exit(4)
    if not gate["fired"]:
        print("HELD: brain/fire gate — %s (specificity %.2f < %.2f). Held for David."
              % (gate["decision"], gate["specificity"], gate["threshold"]))
        ledger_mod.append_record(LEDGER_PATH, "kill_held",
                                 {"instance_id": args.instance_id,
                                  "brain_hash": receipt.get("hash"), "fire": gate})
        sys.exit(5)
    if inst and inst.get("actual_status") == "running":
        print("WARNING: instance %s is currently running — killing a running "
              "box needs a human reason; recording it as given." % args.instance_id)
    print("DRY-RUN plan (v0 — NOT executed):")
    print("  would destroy instance %s (%s)" % (args.instance_id, label))
    print("  brain route: %s (hash %s), fire: specificity %.2f >= %.2f"
          % (receipt.get("cluster"), receipt.get("hash"),
             gate["specificity"], gate["threshold"]))
    print("  WOULD call: DELETE /api/v0/instances/%s/" % args.instance_id)
    print("  (no destroy executed — v0 dry-run only)")
    ledger_mod.append_record(LEDGER_PATH, "kill_planned",
                             {"instance_id": args.instance_id, "label": label,
                              "reason": args.reason,
                              "brain_hash": receipt.get("hash"),
                              "brain_id": receipt.get("id"),
                              "fire": {"specificity": gate["specificity"],
                                      "threshold": gate["threshold"],
                                      "fired": gate["fired"]},
                              "executed": False,
                              "note": "dry-run only — no destroy executed"})


def cmd_swarm(args, cfg):
    cap = args.cap if args.cap is not None else cfg["per_rental_cap_usd_per_hr"]
    offers = vast_mod.search_offers(args.gpu, max_dph_total=None, limit=50)
    records = ledger_mod.load_records(LEDGER_PATH)
    stats, _ = health_mod.host_stats(records)
    ranked, excluded = health_mod.rank_offers(offers, stats)
    under = [r for r in ranked if (r["offer"].get("dph_total") or 1e9) <= cap]
    if not under:
        print("swarm: no live %s offer under cap $%.2f/hr — nothing to fan out to"
              % (args.gpu, cap))
        return
    print("swarm dry-run: fanning out %d attempt(s) across top-ranked hosts "
          "(cap $%.2f/hr, %d burned excluded)"
          % (min(args.n, len(under)), cap, len(excluded)))
    results = swarm_mod.run_swarm(under, args.gpu, cap, cfg["brain_base"],
                                  cfg.get("fire_threshold", 0.5), LEDGER_PATH, args.n)
    for r in results:
        print("  host %-8s $%-8s %s" % (r["host_id"], r["dph_total"], r["decision"]))
    print("recorded %d swarm attempt(s) in the ledger — no instances created" % len(results))


def cmd_vote(args, cfg):
    intent = ("vote %s on TrueHost proposal %s: %s"
              % (args.vote, args.proposal, args.note or args.proposal))
    receipt, err = _brain_route_or_hold(cfg, intent)
    if err:
        print("REFUSED: vote needs a brain receipt and brain is unreachable "
              "(%s). Retry when it answers." % err)
        sys.exit(4)
    rec = consensus_mod.record_vote(LEDGER_PATH, args.voter, args.proposal,
                                    args.vote, receipt, note=args.note or "")
    print("vote recorded: %s voted %s on %s (brain hash %s, seq %d)"
          % (args.voter, args.vote, args.proposal, receipt.get("hash"), rec["seq"]))
    _print_tally(args.proposal, cfg)


def _print_tally(proposal, cfg):
    records = ledger_mod.load_records(LEDGER_PATH)
    t = consensus_mod.tally(records, proposal, cfg.get("quorum", {}))
    print("tally %s: %s — %s (votes %s)"
          % (proposal, t["outcome"], t["reason"], t["votes"]))


def cmd_votes(args, cfg):
    records = ledger_mod.load_records(LEDGER_PATH)
    proposals = ([args.proposal] if args.proposal
                 else consensus_mod.list_proposals(records))
    if not proposals:
        print("no votes recorded yet")
        return
    for p in proposals:
        _print_tally(p, cfg)


def cmd_board(args, cfg):
    html_path, json_path = board_mod.render(
        LEDGER_PATH, cfg, os.path.join(DATA_DIR, "board"))
    print("board rendered: %s" % html_path)
    print("board data:     %s" % json_path)


def cmd_ledger(args, cfg):
    if args.verify:
        ok, count, err = ledger_mod.verify_chain(LEDGER_PATH)
        print("ledger %s: %d records%s"
              % ("OK" if ok else "BROKEN", count, (" — " + err) if err else ""))
        sys.exit(0 if ok else 7)
    records = ledger_mod.load_records(LEDGER_PATH)
    for r in records[-args.tail:]:
        print(json.dumps(r, sort_keys=True))


def cmd_status(args, cfg):
    try:
        status, body = brain_mod.health(cfg["brain_base"])
        print("brain: HTTP %d, %s, tools %s, routers %s"
              % (status, body.get("brain"), body.get("tools"), body.get("routers")))
    except brain_mod.BrainUnavailable as e:
        print("brain: UNREACHABLE (%s)" % e)
    try:
        insts = vast_mod.list_instances()
        total = sum(float(i.get("dph_total") or 0) for i in insts)
        print("vast: %d running instance(s), $%.4f/hr total" % (len(insts), total))
        for i in insts:
            print("  %s %s %s $%.4f/hr %s" % (i.get("id"), i.get("label"),
                                              i.get("gpu_name"), i.get("dph_total"),
                                              i.get("actual_status")))
    except Exception as e:
        print("vast: UNREACHABLE (%s)" % e)
    records = ledger_mod.load_records(LEDGER_PATH)
    ok, count, err = ledger_mod.verify_chain(LEDGER_PATH)
    print("ledger: %d records, chain %s" % (count, "OK" if ok else "BROKEN: " + str(err)))
    print("caps: per-rental $%.2f/hr, per-day $%.2f, fire threshold %.2f"
          % (cfg["per_rental_cap_usd_per_hr"], cfg["per_day_cap_usd"],
             cfg.get("fire_threshold", 0.5)))


def cmd_serve(args, cfg):
    from truehost import serve as serve_mod
    serve_mod.run(DATA_DIR, cfg, args.port or cfg.get("serve_port", 8080))


def _remote_count(url):
    """Remote ledger record count, with one retry (proxy stalls).

    Uses /api/status, not /api/board.json: the status payload is ~200 bytes
    and survives the egress proxy, while the ~12KB board.json gets
    truncated mid-body (IncompleteRead, verified 2026-11-29)."""
    last = None
    for _ in (1, 2):
        try:
            req = urllib.request.Request(url + "/api/status")
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode()).get("ledger_records", 0)
        except Exception as e:
            last = e
            time.sleep(5)
    raise last


def cmd_sync(args, cfg):
    token_path = os.path.join(DATA_DIR, ".token")
    if not os.path.exists(token_path):
        print("no data/.token — run the deploy first (the token is created at "
              "install and never printed here).")
        sys.exit(8)
    with open(token_path, "r", encoding="utf-8") as f:
        token = f.read().strip()
    url = args.url.rstrip("/")
    try:
        have = _remote_count(url)
    except Exception as e:
        print("sync failed: cannot reach %s (%s)" % (url, e))
        sys.exit(9)
    records = ledger_mod.load_records(LEDGER_PATH)
    pending = records[have:]
    print("remote has %d records, local has %d — pushing %d"
          % (have, len(records), len(pending)))
    pushed = 0
    for rec in pending:
        delivered = False
        for _ in (1, 2):
            req = urllib.request.Request(
                url + "/api/ledger",
                data=json.dumps(rec).encode(), method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Authorization", "Bearer " + token)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    json.loads(resp.read().decode())
                delivered = True
                break
            except urllib.error.HTTPError as e:
                if e.code == 409:
                    # prev_hash moved: the record may already have landed
                    # (a lost response after a successful append). Re-check.
                    try:
                        if _remote_count(url) >= rec.get("seq", 0):
                            delivered = True
                            break
                    except Exception:
                        pass
                    print("sync stopped at seq %s: HTTP 409 %s"
                          % (rec.get("seq"), e.read().decode()[:200]))
                    sys.exit(9)
                print("sync stopped at seq %s: HTTP %d %s"
                      % (rec.get("seq"), e.code, e.read().decode()[:200]))
                sys.exit(9)
            except Exception as e:
                # Transport error (proxy stall): the POST may still have
                # landed. Re-check the remote count before retrying.
                try:
                    if _remote_count(url) >= rec.get("seq", 0):
                        delivered = True
                        break
                except Exception:
                    pass
                time.sleep(5)
        if not delivered:
            print("sync stopped at seq %s: could not confirm delivery" % rec.get("seq"))
            sys.exit(9)
        pushed += 1
    print("synced %d record(s); remote board is current" % pushed)


def cmd_burn(args, cfg):
    ledger_mod.append_record(LEDGER_PATH, "host_burned" if args.burn else "host_unburned",
                             {"host_id": args.host_id, "reason": args.reason or "",
                              "note": "manual burn-list change by operator; recorded, not silent"},
                             actor="beacon")
    print("%s host %s (%s)"
          % ("burned" if args.burn else "unburned", args.host_id, args.reason or "no reason given"))


def build_parser():
    p = argparse.ArgumentParser(prog="truehost",
                                description="TrueHost v0 — Vast-only GPU broker (dry-run for spend)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="import the health-board seed CSV into the ledger")
    s.set_defaults(fn=cmd_seed)
    s = sub.add_parser("search", help="live Vast offers, ranked by host health")
    s.add_argument("--gpu", required=True); s.add_argument("--cap", type=float)
    s.add_argument("--limit", type=int, default=10); s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_search)
    s = sub.add_parser("rank", help="known hosts ranked by health (ledger only)")
    s.set_defaults(fn=cmd_rank)
    s = sub.add_parser("rent", help="plan a rental (dry-run only in v0)")
    s.add_argument("--gpu", required=True); s.add_argument("--cap", type=float)
    s.add_argument("--host"); s.add_argument("--live", action="store_true")
    s.set_defaults(fn=cmd_rent)
    s = sub.add_parser("watch", help="apply the kill rules to a live instance (read-only)")
    s.add_argument("instance_id"); s.add_argument("--poll", type=int)
    s.add_argument("--max", type=int, default=5)
    s.set_defaults(fn=cmd_watch)
    s = sub.add_parser("kill", help="plan a kill (dry-run only in v0)")
    s.add_argument("instance_id"); s.add_argument("--reason")
    s.add_argument("--live", action="store_true")
    s.set_defaults(fn=cmd_kill)
    s = sub.add_parser("swarm", help="fan out dry-run rent attempts across N hosts")
    s.add_argument("--gpu", required=True); s.add_argument("--n", type=int, default=3)
    s.add_argument("--cap", type=float)
    s.set_defaults(fn=cmd_swarm)
    s = sub.add_parser("vote", help="record a consensus vote (brain receipt required)")
    s.add_argument("--proposal", required=True); s.add_argument("--vote", required=True, choices=["yes", "no"])
    s.add_argument("--voter", required=True); s.add_argument("--note")
    s.set_defaults(fn=cmd_vote)
    s = sub.add_parser("votes", help="tally votes for a proposal (or all)")
    s.add_argument("--proposal")
    s.set_defaults(fn=cmd_votes)
    s = sub.add_parser("board", help="regenerate the health board (HTML + JSON)")
    s.set_defaults(fn=cmd_board)
    s = sub.add_parser("ledger", help="inspect / verify the hash-chained ledger")
    s.add_argument("--verify", action="store_true"); s.add_argument("--tail", type=int, default=5)
    s.set_defaults(fn=cmd_ledger)
    s = sub.add_parser("status", help="brain + Vast + ledger + caps at a glance")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("serve", help="serve the board on 0.0.0.0:8080 (deploy box)")
    s.add_argument("--port", type=int)
    s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("sync", help="push new local ledger records to the deploy box")
    s.add_argument("--url", required=True)
    s.set_defaults(fn=cmd_sync)
    s = sub.add_parser("burn", help="manually burn a host (recorded)")
    s.add_argument("host_id"); s.add_argument("--reason")
    s.set_defaults(fn=cmd_burn, burn=True)
    s = sub.add_parser("unburn", help="manually unburn a host (recorded)")
    s.add_argument("host_id"); s.add_argument("--reason")
    s.set_defaults(fn=cmd_burn, burn=False)
    return p


def main():
    cfg = load_config()
    args = build_parser().parse_args()
    args.fn(args, cfg)


if __name__ == "__main__":
    main()
