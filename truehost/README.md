# TrueHost v0 — the GPU broker that tells the truth

**One line:** rent a GPU where hosts actually work, not where they list.

TrueHost ranks Vast.ai hosts by live provision outcomes — provision success
rate, median time-to-SSH, exit rate — instead of listing prices alone.
Every rent/watch/kill decision is routed through ZeroBeacon `brain` with an
intent string and gated by `brain/fire`; held intents go to David, never
auto-execute. Burned-host exclusion is enforced in code, not memory.

## Status (v0, 2026-11-29)

Working code, tested live (see TEST-REPORT.md). **Dry-run only for spend:**
`rent`, `kill`, and `swarm` compute the full decision and print the exact
API call they would make, but never create or destroy an instance.
`--live` is refused. Live execution is v0.1, on David's word.

- `brain` live at root, no key (re-probed 2026-11-29). `brain/fire` live at
  root — first live probe — but its threshold parameter is int-coerced on
  the live deploy (float 0.5 arrives as 0, always fires; omitted arrives
  as 6, always holds). TrueHost computes the gate locally with the
  documented formula and treats the live call as the routing receipt.
  `/brain/status` 404s; `/api/mf/21/*` 404s (prefix not mounted live).
- `swarm` and `consensus` (vote) did not exist in ZeroBeacon — TrueHost
  builds them here first. `swarm` v0 is a parallel dry-run fan-out;
  `consensus` v0 is the vote ledger schema + tally + quorum check.
  `chain` and `think` are NOT built in this pass.
- The health board is seeded from 23 failed Vast instances (Oct 25–29):
  3 SSH-ready (13.0%), 20 burned hosts. Time-to-SSH is "not recorded"
  for every seed host — the seed records time-to-failure, and the board
  never invents it.

## Install

Requirements: Python 3.10+ (stdlib only, no dependencies), network access
to `zerobeacon.ai` and `cloud.vast.ai`.

```sh
# Local (this machine): load the seed, render the board, serve on :8080
./run.sh

# Deploy box (see deploy/install.sh; target is the relay box 63259176):
# 1. tarball the tree, copy it over ssh, run deploy/install.sh on the box.
#    install.sh retires the relay autostart, installs TrueHost, starts the
#    board service on container :8080 (external 41307), and verifies it.
# 2. Verify a reboot: API stop/start, then confirm the board answers and
#    the relay stays dark.
```

The board service needs a bearer token: `data/.token` (mode 600, generated
at install). It is a secret — never committed, never printed, never put in
a repo. The VM-side CLI syncs new ledger records to the box with
`truehost sync --url http://<box>:41307`.

## Commands

```
truehost seed                          import the health-board seed CSV into the ledger
truehost search --gpu "RTX 4090" [--cap 0.55] [--limit 10]
                                       live offers, ranked by host health (burned excluded)
truehost rank                          known hosts ranked by health (ledger only)
truehost rent --gpu "RTX 4090" [--cap 0.55] [--host <id>]
                                       plan a rental (dry-run only in v0)
truehost watch <instance_id> [--poll N] [--max M]
                                       apply the kill rules to a live instance (read-only)
truehost kill <instance_id> [--reason ...]
                                       plan a kill (dry-run only in v0)
truehost swarm --gpu "RTX 4090" --n 3 [--cap 0.55]
                                       fan out dry-run rent attempts across N hosts
truehost vote --proposal <id> --vote yes|no --voter <name> [--note ...]
                                       record a consensus vote (brain receipt required)
truehost votes [--proposal <id>]       tally votes / quorum
truehost board                         regenerate the health board (HTML + JSON)
truehost ledger --verify               verify the hash-chained ledger
truehost ledger --tail N               show recent records
truehost status                        brain + Vast + ledger + caps at a glance
truehost serve [--port 8080]           serve the board (deploy box)
truehost sync --url http://<box>:41307 push new ledger records to the box
truehost burn <host_id> [--reason ...] / truehost unburn <host_id>
                                       manual burn-list change (recorded, not silent)
```

## The rules, as code

- **20-minute rule:** no SSH-ready promise by 20 minutes after creation → kill.
- **1-hour no-promise cull:** still no promise at 60 minutes → cull.
- **Queued-restart watch:** a box that exits and queues a restart must phone
  home; if it never revives, kill/re-roll. (The API cannot show this; the
  watch notes it as unverifiable from the API in v0.)
- **Burned-host exclusion:** a host with ≥1 attempt and 0 SSH-ready is
  excluded from rent in code. Unburning is a recorded manual action.
- **Caps (config.json):** per-rental $0.55/hr, per-day $15.00 (projected
  against all running instances for the rest of David's day), fire
  threshold 0.50.
- **Fail closed:** if `brain` is unreachable, spend decisions are HELD.
  If a vote has no brain receipt, it is refused. If the ledger chain
  breaks, `ledger --verify` says so and sync stops.

## What v0 does NOT do

- No live rentals, no destroys, no spend. No repo pushes. No Vast support
  ticket. No SMS approvals. No `chain`/`think`. No second provider
  (RunPod/Modal comes after Vast v0 proves the loop). The deploy box holds
  no Vast credential and no `zbk_` key — it serves the board and accepts
  ledger appends only.

## Files

```
truehost.py            CLI entry
truehost/
  brain.py             ZeroBeacon client (route + fire, local gate)
  vast.py              read-only Vast API (bundles search, instance list)
  health.py            seed load, per-host stats, ranking, burned set
  ledger.py            hash-chained append-only JSONL
  consensus.py         vote ledger schema + tally + quorum
  board.py             static HTML dashboard + JSON export
  swarm.py             dry-run parallel fan-out
  serve.py             board service (box side)
config.json            caps, thresholds, quorum, endpoints
data/
  ledger.jsonl         the record (seed + every decision since)
  board/               rendered index.html + board.json
  .token               board-service bearer token (mode 600, secret)
run.sh                 local: seed + board + serve on :8080
deploy/
  install.sh           box install (retires the relay autostart)
  run-truehost.sh      supervisor loop (flock guard, STOPPED flag)
  onstart-truehost.sh  new /root/onstart.sh content
TEST-REPORT.md         exactly what was verified live, and what was not
```

## Deploy home (David, Nov 29 20:51 PST)

TrueHost lives on the former relay box, instance 63259176
(live-relay-2026-11-29), GTX 1070, $0.04944/hr, public IP 1.208.108.242,
South Korea, SSH ssh4.vast.ai:35872 (`vast-relay`). No new box, no added
spend. The relay service was killed Nov 29 20:51 and its autostart is
retired by deploy/install.sh; the relay code stays on disk, inert, in
`/root/live-relay-RETIRED/`. TrueHost reuses the existing port mapping
(container 8080 → external 41307) — the board is at
http://1.208.108.242:41307. The Talitha relay invite is retired; nothing
about the relay goes to the dialog.
