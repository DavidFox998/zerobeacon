# ZeroBeacon Brain Tools (MF-21) — In-Depth Report

**Date:** 2026-11-10
**Repo:** `DavidFox998/zerobeacon` — head re-checked today, commit `586cad79` (2026-11-05, "Trust harness: Bundle Lock")
**Live API last probed:** 2026-10-28 (findings below); code re-verified 2026-11-10 at head.
**Companion file:** `BRAIN_TOOLS.md` in `pistus-theoria/nundin/truehost/` (verified findings, 2026-10-28)

---

## 1. What ZeroBeacon is, in one paragraph

ZeroBeacon is David's trust platform: an API/MCP server that never believes a claim — it re-measures it, hash-binds the result to a beacon, and certifies or refuses. Live it exposes **1,003 MCP operations / 1,052 REST endpoints across 21 routers** (`/health` on 2026-10-28: tools 1052, routers 21, brain LIVE). Every result carries beacon provenance: beacon `1d2c7a5b`, constant `d = 2303582338`, a SHA-256 hash of the payload + beacon, a timestamp, and an ID. The Trust Harness is the flagship use (re-measure → certify/refuse, with a PayPal sandbox gate demo). The brain tools are one router family inside it: **MF-21, tools 1001–1050**.

## 2. What the brain section actually is

MF-21 is the "meta-router": one module, `routers/zerobeacon_mf_21_050_c9_brain.py`, whose job is to take a plain-English **intent** and route it to the right tool cluster. Its docstring promises "50 meta-tools: 1 brain that routes all 1000 tools, chain, think, swarm, consensus." The reality, verified in code at head `586cad79` and live on 2026-10-28, is narrower:

### 2.1 What exists and works

**`brain` — intent routing with beacon provenance. LIVE, no key needed at the root endpoint.**

- Code: `brain_route(intent)` in the MF-21 module.
- Endpoints: `POST /brain` with `{"intent": "..."}` (also `GET /brain?intent=...` in code), and `POST /api/mf/21/brain` on the mounted router.
- Returns: `{"ok", "tool": "brain_route", "intent", "cluster", "tools", "beacon": "1d2c7a5b", "d": 2303582338, "hash", "ts", "id"}`.
- Live probe 2026-10-28: intent `"rent a GPU box and watch it provision"` → cluster `Brain-Router`, tools `1001–1050`, HTTP 200, **no API key sent**.
- Routing today is **keyword-based and deterministic** — honest, simple, extendable:
  - pay / escrow / invoice / stripe → `Market-Router`, tools 1–300
  - math / riemann / arakelov / bsd / navier / yang → `Math-Engine`, tools 301–700
  - schedule / legal / will / memory / mesh → `Amplum-Everyday`, tools 701–1000
  - everything else → `Brain-Router`, tools 1001–1050

**`brain/fire` — route only if confidence clears a threshold. IN CODE, not yet probed live.**

- Code: `brain_synaptic_fire(intent, threshold=0.5)` in the same module.
- Endpoint (per code): `POST /brain/fire` (also `/api/mf/21/brain/fire`).
- Confidence heuristic: `min(1.0, len(intent)/100 + 0.3)` — longer, more specific intents score higher. Returns the route plus `confidence`, `fired` (bool), and `decision` (`"routed"` or `"held — confidence below threshold"`).
- Use it as a gate: low-confidence intents get held for a human instead of auto-routed.

**`brain/status` — health + beacon provenance. IN CODE, live probe 404'd.**

- Code: `GET /brain/status` on the MF-21 router.
- Live probe 2026-10-28: `GET /api/mf/21/brain/status` → HTTP 404 `{"detail": "Not Found"}`. The mounted prefix on the live deploy differs from the repo snapshot, or the deploy predates it. **Do not rely on this path until re-probed.** Use root `/health` for liveness in the meantime.

### 2.2 What does NOT exist (the gap — re-confirmed 2026-11-10)

**`swarm`, `consensus` (vote), `chain`, and `think` are catalogue names only. There is no implementation.**

Evidence, all re-checked at head `586cad79`:
- The repo has exactly **one** MF-21 module (3 endpoints). No other `mf_21` file exists in `routers/`.
- Code search for `swarm` across the repo returns **0 hits**.
- `tool_schemas.py` contains no `swarm` entry and only one `consensus` entry: `mf_02_consensus_timestamp` — a beacon-mesh *timestamp* tool, not a vote.
- `generate_routers.py` contains zero `swarm` hits.
- The README's own arithmetic confirms it: MCP exposes 1,003 tools = 1,000 block tools + 3 MF-21 tools (`brain`, `brain/fire`, `brain/status`).
- The module header says ENTERPRISE tier (a `zbk_` key with `enterprise_1000` access) is required — yet the root `POST /brain` answered without a key in the live probe. **Treat key requirements as per-route, not per-module, until verified:** the root endpoint appears open; the `/api/mf/21/*` routes are the gated ones.

This matters because these tools were, in David's words, "invented for Beacon and Talitha" — the swarm-and-vote capability the two-agent team was supposed to run on does not exist yet as callable tools. That is the work, not a blocker: TrueHost is where they get built first.

### 2.3 What the names were meant to be

From the module docstring and the catalogue copy, the intended set is:

| Tool | Intended meaning | Status |
|---|---|---|
| `brain` | Route one intent → one cluster, with beacon provenance | Live, works |
| `brain/fire` | Route only if confidence ≥ threshold | In code, unprobed live |
| `brain/status` | Brain health + provenance | In code, 404 live |
| `swarm` | Fan out one intent to many agents/workers, collect outcomes | Not implemented |
| `consensus` (vote) | Agents vote on a decision; result hash-bound to the beacon | Not implemented |
| `chain` | Sequence tools with each step's receipt feeding the next | Not implemented |
| `think` | An internal reasoning step, recorded like any other tool call | Not implemented |

## 3. How to utilize the tools — what works today

### 3.1 `brain`, right now, no setup

Any caller (Beacon, Talitha, TrueHost, SOPH-E) can POST an intent to the live root endpoint and get a routing decision back. No key, no account, no server of our own needed. Practical uses today:

1. **TrueHost broker decisions** — every rent/watch/kill decision goes through `brain` first with an intent string like `"rent a GPU box and watch it provision"`, and the returned cluster + beacon + hash is stored with the decision record. That is already the recorded plan in `BRAIN_TOOLS.md`.
2. **Intent logging** — the returned `hash` (SHA-256 of intent + beacon) is a cheap receipt: it proves *which* intent produced *which* routing, and it can be re-computed by anyone.
3. **`brain/fire` as a confidence gate** — before any auto-action (rent, kill, fire a submission), call `brain/fire` with a threshold (default 0.5). Held intents go to David instead of executing. This is the natural companion to the existing spend rule: nothing spends without his word.

### 3.2 What we still need to do to use the rest

**A. Re-probe the live API (30 minutes, no spend, no approval needed).**
The Oct 28 probe is 13 days old and the repo has moved (3 commits since, latest Nov 5). Re-run: `POST /brain`, `POST /brain/fire`, `GET /brain/status` at both the root and `/api/mf/21/` prefixes, plus `/health`. Confirm whether `brain/status` still 404s and whether the root endpoint is still open without a key. If the live deploy lags the repo, note which commit it actually serves.

**B. Settle the key question.**
The module header demands an ENTERPRISE `zbk_` key, but the live root endpoint didn't ask for one. Before building anything that depends on the gated `/api/mf/21/*` routes, establish: who issues `zbk_` keys, whether David already holds one, and what tier it carries. Keys never go in chat, in the repo, or in a file looser than 600 permissions. If the root endpoint stays open, `brain` needs no key at all — but do not assume that openness is permanent or intentional; it may be a deploy misconfiguration, and anything load-bearing should be ready for it to close.

**C. Build `swarm` and `consensus` in TrueHost first — then offer them back.**
This is the standing plan (David, Oct 28; recorded in `BRAIN_TOOLS.md` and the TrueHost goal). Build where the need is concrete, prove it on real rentals, then upstream:

- **`swarm` (TrueHost v0):** fan out rental attempts across N hosts in parallel, collect each outcome (provisioned / stuck / exited, time-to-SSH, billed rate), feed the health board. One intent in, N outcomes out, each hash-bound.
- **`consensus` (TrueHost v0):** votes on host health and on keep/kill decisions. Each vote is a record: voter (Beacon / Talitha / David / a probe), proposal, vote, beacon hash. Quorum rules to be set by David — e.g. a kill needs 2 of 3, David's vote overrides. This is the direct implementation of "agents swarm and vote," and it plugs straight into the existing kill rules (20-minute rule, 1-hour no-promise cull).
- **Offer-back to ZeroBeacon:** once proven, implement as real MF-21 endpoints — new router module(s) following the existing `zerobeacon_mf_21_*` naming, entries in `tool_schemas.py`, a `generate_routers.py` pass, README count update (1,003 → 1,005+), and a PR from TrueHost's proven code. The catalogue names become real tools, and the count arithmetic stays honest.
- **`chain` and `think` — define, then defer.** `chain` is the natural v1: rent → watch → kill → re-roll as one hash-chained sequence where each step's receipt feeds the next. `think` is the smallest: record a reasoning step as a beacon-bound tool call so deliberation is auditable like any action. Neither blocks v0. Do not build all four at once.

**D. Pick the runtime home — the server decision (David's call).**
TrueHost needs somewhere persistent to live. The pieces already exist as proven code (rent helper, boot watch, BOX KIT on-start, burned-host list, watch logic, kill rules, live `brain`); what is missing is a home and the health board. Options:

| Home | Pros | Cons |
|---|---|---|
| Beacon's VM | Already here; no new spend | Ephemeral — restarts ~hourly, Tailscale drops, no persistence guarantees; a broker that sleeps misses culls |
| A small persistent server / VPS | Always on; the honest home for a broker + dashboard + SMS approvals | New recurring spend; needs David's explicit word (spend rule); pick provider + size |
| David's laptop | No new spend | Slow and full (his own word, Nov 9); not always on; not a server |
| Fly.io (already has a paid Oct invoice, $12.94, pay-as-you-go) | Existing account, small apps are cheap, no box discipline problem | Needs checking what it currently hosts; shutting that down is the step if he wants it gone |

Recommendation: a small persistent host (Fly.io app or equivalent cheap VPS) for TrueHost v0 — the broker, the health board, and the dashboard — with **rented GPU boxes staying strictly on box discipline** (stand up, work immediately, data off, destroy promptly; never idle). The server is not a GPU box and must not be confused with one. This decision is David's; nothing is rented or provisioned until he says so.

**E. Spend guardrails + approval gates (before any live rental).**
- David's rule stands: **no spend without his explicit word** — Talitha's approval alone does not authorize it.
- Per-rental price cap (`--cap`), per-day spend cap, burned-host exclusion list enforced in code, not memory.
- **SMS approval alerts** (David's ask, Oct 28): before any rent above a threshold he sets, or any kill of a promising box, text him. Needs a provider choice (e.g. Twilio), a sending number, and a cost check — and his phone number on file with the provider, never in the repo. His Oct 28 supervision ask was "over the next 4 hours text me with any approvals" as actual telephone messages, not terminal output.
- Every rental, kill, and re-roll logged to the health board with billed rate vs offer rate, so dead-box burn is shown transparently instead of buried in the bill.

**F. The health board — the one genuinely new piece.**
Per-host outcomes, scored, not listed: provision success rate, median time-to-SSH, exit rate. Rent decision = highest-health host under the cap, burned hosts excluded. Seed data exists and is waiting: the **health-board seed CSV** (every failed instance Oct 25–29 — GPU, location, host, billed rate where known, outcome code; only two ever SSH-ready) is written and **awaits David's word to commit** into `nundin/truehost/` (closeout pending since Oct 30). Committing it is the first concrete step once he says go.

**G. Second provider later.**
Vast-only is a wrapper; two providers make it a broker. RunPod/Modal next, after Vast v0 proves the loop. Do not start this before v0.

**H. The Vast support ticket.**
Drafted, covering the 19 (later 23) dead instances Oct 25–29 with every ID, host, and outcome documented; refreshed Oct 29. Filing it is a David decision, separate from building TrueHost — but the ticket's evidence *is* the health board's seed data, so the two move together.

## 4. The other ideas in play

- **SOPH-E (hackathon, closed Nov 9):** used the ZeroBeacon API as an *external platform only* — no ZeroBeacon code in the repo. Its five gates (Mandate, Offer, Payment, Delivery via SAM 3.1 photo check, Receipt hash-chain) are the same trust pattern as the brain tools' provenance, applied to shopping. SOPH-E's gallery page reads Placement 'Hidden'; bonus prizes due ~Nov 10. Nothing to build here — but SOPH-E is the proof that `brain`-style routing + hash-bound receipts compose into a product.
- **Trust Harness / PayPal gate:** the demoable product — clean proposal creates a PayPal sandbox order, tampered proposal is refused with no order created. Brain tools can route *into* the harness (intent → cluster → harness check → certify/refuse), which is the shape of a trust-gated agent.
- **Monetization (paused, not live):** the ZeroBeacon hash-license idea ($99/year/store, `beacon.js` snippet) and the other ranked ideas stay unchosen until David picks. No route gets built, listed, or shipped until he asks. The brain tools matter here because a licensed beacon is only sellable if the provenance it promises is real — which is exactly what `brain`'s hash + beacon already does.
- **Helm / Relay (proposed, not authorized):** Talitha's Oct 28 proposal cast Beacon as collaborator/advisor on protocol, gate, and cost-visibility semantics — no lane, schedule, or spend authorized; carried to David for his ruling. If Helm ever becomes a supervision window, `brain/fire` thresholds and SMS approvals are its natural gate mechanics. Not to be built on speculation.

## 5. What is true right now vs what is still to do — the ledger

| # | Item | State |
|---|---|---|
| 1 | `brain` live, no key at root | Verified Oct 28; code re-verified Nov 10 at head `586cad79` |
| 2 | `brain/fire` | In code; needs a live probe |
| 3 | `brain/status` | In code; 404 live Oct 28; needs re-probe |
| 4 | `swarm` / `consensus` / `chain` / `think` | Do not exist; build `swarm` + `consensus` in TrueHost first |
| 5 | `zbk_` key / ENTERPRISE tier | Unresolved — who issues, does David hold one |
| 6 | Health-board seed CSV | Written; **awaits David's word to commit** |
| 7 | Vast support ticket | Drafted, current to Oct 29; **awaits David's word to file** |
| 8 | Runtime home (server) | **David's call** — VM vs small persistent host vs laptop vs Fly.io |
| 9 | SMS approval alerts | David's ask; needs provider + number + cost |
| 10 | Spend guardrails (caps, burned-host exclusion) | To be coded into v0 before any live rental |
| 11 | Second provider (RunPod/Modal) | After Vast v0 proves the loop |
| 12 | Offer `swarm` + `consensus` back to ZeroBeacon | After proven in TrueHost; PR with router + schemas + README count |

## 6. Recommended sequence (no spend, no irreversible step until David says so)

1. **Re-probe the live API** (today, free) — confirm `brain`, `brain/fire`, `brain/status` at both prefixes.
2. **David decides:** (a) commit the seed CSV? (b) file the Vast ticket? (c) runtime home for TrueHost? (d) SMS provider?
3. **Build TrueHost v0** — CLI (`truehost rent <spec> --cap <price>`), health board, kill rules as code, `brain` on every decision, `brain/fire` as the confidence gate, SMS approvals, spend caps.
4. **Build `swarm` + `consensus` inside TrueHost** — fan-out rentals, hash-bound votes on health and keep/kill.
5. **Offer back to ZeroBeacon** as real MF-21 endpoints; README count updated; catalogue names become real tools.
6. **Then** `chain` (hash-chained rent→watch→kill→re-roll) and `think` (auditable reasoning steps), and a second provider.

## 7. Honest negatives (what not to claim)

- Do not claim `swarm`, `consensus`, `chain`, or `think` exist or work — they don't, yet. The docstring's "50 meta-tools" is an aspiration, not a count; the real count is 3.
- Do not claim an Amazon integration — there is no Amazon-specific code in ZeroBeacon.
- Do not claim the root `/brain` endpoint will stay open without a key — it was open on Oct 28; treat it as per-route and re-verify.
- Do not present the keyword router as ML routing — it is a deterministic keyword map, and that is fine; it is honest about what it is.
- Clay RH/BSD claims in the wider repos are repo-internal, not community-accepted; keep that line wherever ZeroBeacon's math cluster is described.
