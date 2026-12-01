"""ZeroBeacon brain client (MF-21), as probed live 2026-11-29.

VERIFIED LIVE (https://zerobeacon.ai, no key, 2026-11-29 ~20:49 PST):
- GET  /health                     -> 200, tools 1052, routers 21, brain LIVE
- POST /brain                      -> 200, keyword routing (pay->Market-Router,
  math->Math-Engine, schedule/legal->Amplum-Everyday, else Brain-Router),
  returns cluster + beacon 1d2c7a5b + hash + id.
- POST /brain/fire                 -> 200, FIRST live probe. Returns specificity
  = min(1.0, len(intent)/100 + 0.3) and fired/decision.
- GET  /brain/status               -> 404 (both prefixes, unchanged from Oct 28)
- POST /api/mf/21/brain            -> 404 (prefix not mounted live)
- POST /api/mf/21/brain/fire       -> 404 (prefix not mounted live)
- GET  /brain?intent=...           -> liveness payload, NOT a routing.

LIVE THRESHOLD QUIRK (verified with 6 probes): the /brain/fire threshold
parameter is coerced to int on the live deploy. A float threshold of 0.5
arrives as 0 (gate always fires); omitting it yields threshold 6 (gate
always holds, since specificity maxes at 1.0). Integer thresholds work:
threshold=1 fires only at specificity 1.0. TrueHost therefore does NOT
trust the live threshold parameter for fractional thresholds: the gate
decision is computed LOCALLY with the documented formula and the configured
threshold, and the live call is made with threshold=0 so it mints the
routing receipt. Both the live verdict and the local verdict are recorded;
if either says hold, the action is held (fail closed).
"""
import json
import time
import urllib.error
import urllib.request

DEFAULT_TIMEOUT = 30
# The VM egress proxy stalls occasionally (a request can sit ~2.5 min in the
# proxy path and the far end closes it). One retry is the standing rule:
# a single failure is a proxy stall until proven otherwise.
RETRY_ONCE = True


def specificity(intent):
    """The documented confidence heuristic: min(1.0, len(intent)/100 + 0.3)."""
    return min(1.0, len(intent) / 100.0 + 0.3)


class BrainUnavailable(Exception):
    pass


def _post(base, path, payload):
    url = base.rstrip("/") + path
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    last_exc = None
    for attempt in (1, 2) if RETRY_ONCE else (1,):
        try:
            with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read().decode())
            except Exception:
                body = {"detail": "HTTP %d" % e.code}
            return e.code, body
        except Exception as e:  # timeout, proxy stall, DNS
            last_exc = e
            if attempt == 1:
                time.sleep(5)
    raise BrainUnavailable(str(last_exc))


def _get(base, path):
    url = base.rstrip("/") + path
    req = urllib.request.Request(url, method="GET")
    last_exc = None
    for attempt in (1, 2) if RETRY_ONCE else (1,):
        try:
            with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read().decode())
            except Exception:
                body = {"detail": "HTTP %d" % e.code}
            return e.code, body
        except Exception as e:
            last_exc = e
            if attempt == 1:
                time.sleep(5)
    raise BrainUnavailable(str(last_exc))


def health(base):
    """Liveness only. Returns (status, body)."""
    return _get(base, "/health")


def route(base, intent):
    """POST /brain. Returns the routing receipt dict. Raises BrainUnavailable."""
    status, body = _post(base, "/brain", {"intent": intent})
    if status != 200:
        raise BrainUnavailable("POST /brain HTTP %d: %s" % (status, body))
    return body


def fire(base, intent, threshold=0.5):
    """Confidence gate.

    Calls live /brain/fire with threshold=0 (see module docstring: the live
    threshold parameter is int-coerced, so a fractional threshold cannot be
    passed through). Computes the gate locally with the documented formula
    and the caller's threshold. Returns a dict with both verdicts; the
    binding decision is `fired` (local AND live).
    """
    status, live = _post(base, "/brain/fire", {"intent": intent, "threshold": 0})
    if status != 200:
        raise BrainUnavailable("POST /brain/fire HTTP %d: %s" % (status, live))
    spec = specificity(intent)
    local_fired = spec >= threshold
    live_fired = bool(live.get("fired"))
    return {
        "intent": intent,
        "threshold": threshold,
        "specificity": round(spec, 4),
        "local_fired": local_fired,
        "local_decision": "routed" if local_fired else "held — specificity below threshold",
        "live": live,
        "live_fired": live_fired,
        "fired": local_fired and live_fired,
        "decision": (
            "routed"
            if (local_fired and live_fired)
            else "held — %s"
            % (
                "specificity below threshold"
                if not local_fired
                else "live endpoint held"
            )
        ),
    }
