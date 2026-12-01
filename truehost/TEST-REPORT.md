# TrueHost v0 — Test Report (2026-11-29)

Built and tested 2026-11-29 ~20:48–21:15 PST. Deployed on instance 63259176
(the former relay box). Board live at http://1.208.108.242:41307.

## 1. What was verified live

### ZeroBeacon API re-probe (from this VM, ~20:49–20:51 PST)
- `GET /health` → 200, tools 1052, routers 21, brain LIVE, beacon 1d2c7a5b.
- `POST /brain` → 200, no key. "rent a GPU box…" → Brain-Router
  (1001–1050); "prove the riemann hypothesis…" → Math-Engine (301–700).
  Keyword routing works as documented.
- `POST /brain/fire` → 200 — **first live probe**. Specificity matches the
  documented heuristic `min(1.0, len(intent)/100 + 0.3)`.
  **Threshold quirk (verified with 6 probes): the live threshold parameter
  is coerced to int.** A float threshold of 0.5 arrives as 0 (gate always
  fires); omitting it yields threshold 6 (gate always holds, since
  specificity maxes at 1.0). Integer thresholds work: threshold=1 fires
  only at specificity 1.0. TrueHost therefore computes the gate LOCALLY
  and uses the live call for the routing receipt; both verdicts are
  recorded and either one holding holds the action.
- `GET /brain/status` → 404 (both prefixes, unchanged from Oct 28).
  `POST /api/mf/21/brain` → 404. `POST /api/mf/21/brain/fire` → 404.
  The `/api/mf/21/*` prefix is not mounted on the live deploy.
- `GET /brain?intent=…` → liveness payload, NOT a routing.
- One `brain` call mid-session failed with "Remote end closed connection"
  (egress-proxy stall); retry-once recovered. The client now retries once.

### Vast API, read-only (live)
- `POST /api/v0/bundles/` with the query object as the body → live offers
  (RTX 4090, verified/rentable/≤$0.55). The same query wrapped in a `"q"`
  key → HTTP 400. `GET /api/v1/bundles/` → 404 (v0 is the working path).
- `GET /api/v1/instances/` → 2 running (BSD 62989492, relay 63259176).

### CLI (local, against live data)
- `seed`: 23 rows imported, 3 ssh_ready (13.0% success), 20 burned hosts.
  Ledger hash chain OK.
- `rank`: per-host table correct (2 UNPROVEN 1/1 hosts, 20 BURNED).
- `board`: renders (6349 bytes) with seed stats, tallies, swarm attempts.
- `search --gpu "RTX 4090"`: live offers health-ranked; burned host 115630
  excluded (2 live offers from it, both refused regardless of price).
  Cheapest live offers are from UNKNOWN hosts (no seed history) — the
  board says so instead of pretending they are healthy.
- `rent --gpu "RTX 4090"`: dry-run plan — host 302304 (Texas), $0.4022/hr,
  UNKNOWN health; brain route Brain-Router + hash; fire specificity 1.00;
  projected day spend under the $15 cap; exact `PUT /api/v0/asks/…` call
  printed. **No instance created** (instance list still 2 afterwards).
- `rent --host 115630`: REFUSED (burned), exit 3.
- `rent --live` / `kill --live`: refused, exit 2.
- `watch 62989492` and `watch 63259176`: both KEEP (running, promise met).
- `kill 99999999` (nonexistent id, exercises the path with no real box):
  dry-run, `DELETE` call printed, no destroy executed.
- `swarm --gpu "RTX 4090" --n 3`: 3 parallel attempts — 2 would-rent,
  1 held (brain unreachable, proxy stall; fail-closed, recorded). No
  instances created. The known-good host 80586 (1/1 ssh_ready) ranked first.
- `vote` / `votes`: quorum PASS at 2 of 3 yes; David's no overrides to
  FAIL; latest vote per voter wins.
- `ledger --verify`: OK, 41 records at the end of testing.
- `serve` (local /tmp copy): `/api/status` ok, 37 records, chain OK;
  board GET 6349 bytes; unauthenticated POST → 401; wrong prev_hash → 409;
  correct append → 201, chain still OK.
- `status`: brain LIVE, Vast 2 instances $0.1461/hr, ledger OK.
- **Bug found and fixed in testing:** the per-day spend projection used
  the VM's UTC midnight; it now uses America/Los_Angeles (David's day).
  Verified: 3.08 hours remaining at ~20:55 PST (was 19.07 under UTC).
- **Bug found and fixed in testing:** `sync` used `/api/board.json` for
  the remote count; the ~12KB response was truncated twice by the egress
  proxy (IncompleteRead). Sync now uses tiny `/api/status` for the count
  and re-checks the remote count after any failed POST (a POST can land
  while its response is lost — verified: seq 39 landed this way).

### Deploy (box 63259176)
- SSH: my first 4 attempts failed with a kex reset. Root cause was mine:
  `ssh` runs as root here and does NOT read `/home/hatch/.ssh/config`,
  so it connected direct to 198.18.55.174:22 and the gateway reset it.
  With `ssh -F /home/hatch/.ssh/config vast-relay` it works first time.
  (The manual CONNECT test proved the proxy allows the tunnel and the
  server answers — the reset was the wrong destination, not the box.)
- Transfer: tarball sha256 matched on both ends (second deploy
  `72f4efbe…`).
- **First install failed:** `run-truehost.sh` computed its working
  directory as `deploy/` instead of the tree root, so the supervisor
  lock path was wrong (`deploy/data/supervisor.lock`). Fixed (DIR =
  parent of the script dir), re-deployed; install verified:
  `/api/status` → truehost-board v0.1.0, 38 records, chain OK.
- Relay retired: `/root/onstart.sh` replaced (backup
  `/root/onstart.sh.relay-RETIRED`); `/root/live-relay` moved to
  `/root/live-relay-RETIRED` (code + data intact, inert); no relay
  processes running.
- Public board: `http://1.208.108.242:41307/` serves the board;
  `/api/status` → truehost-board; relay paths (`/read`) → 404.
- Sync proven end to end: local CLI → box service (seq 39, 40, 41 all
  landed; box at 41 records, chain OK, tip `7f85669c…`).
- **Stop/start (reboot survival):** `PUT … {"state": "stopped"}` → success,
  endpoint dark (curl exit 28). `PUT … {"state": "running"}` → board
  answered on the first poll ~10s later (uptime 9.4s, 40 records, chain
  OK, same tip). After the reboot: only TrueHost processes running,
  `/var/log/onstart.log` shows "truehost supervisor launched", relay
  still `-RETIRED`, `/read` still 404. **Only TrueHost comes up.**
- Fixed CLI (resilient sync) shipped to the box afterwards, sha256
  `d9a40da5…`, syntax OK. The running server keeps serving; the fixed
  copy loads on the next reboot.

## 2. What was NOT verified / NOT done

- **No live rentals, no destroys, no spend** beyond the already-running
  box ($0.04944/hr). No instance was created or destroyed by TrueHost at
  any point (instance list stayed at 2 throughout, checked before and
  after every dry-run).
- `brain/fire` fractional thresholds do not work live (int coercion) —
  TrueHost gates locally; the live call is the receipt, not the gate.
- `brain/status` still 404s; `/api/mf/21/*` still 404s.
- No `chain` / `think` built. No second provider. No SMS approvals.
  No Vast support ticket filed. Seed CSV not committed to any repo.
- Time-to-SSH is unknown for all seed hosts (not recorded in the CSV) —
  the board shows "not recorded", never a made-up number.
- The box holds no Vast credential and no `zbk_` key. It serves the board
  and accepts ledger appends only; all broker decisions run from the VM
  CLI, where the credentials live.
- The egress proxy intermittently truncates or stalls responses (brain
  once, sync twice, board.json twice, status twice). Retry-once (twice
  for status) recovers every time. This is the proxy, not TrueHost.
- A system execution-risk notice fired on the second deploy's exec result
  (after the install had already completed). Noted here; no further action
  was taken on that content.
- Per-host seed counts are thin (most hosts have a single attempt); a 1/1
  host is classed UNPROVEN, not HEALTHY — the board says so.
