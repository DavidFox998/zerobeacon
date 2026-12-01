"""Read-only Vast.ai access, through the approved connector helper.

Only two endpoints are ever called:
- POST /api/v0/bundles/  (offer search; body is the query object itself,
  NOT wrapped in a "q" key — wrapping it returns HTTP 400, verified
  2026-11-29. The v1 bundles path 404s; v0 is the working one.)
- GET  /api/v1/instances/ (live instance list)

No create, no destroy, no spend. Any command that would create or destroy
an instance is dry-run only in v0 and says so.
"""
import json
import subprocess

VAST_API = "/home/hatch/workspace/custom-connectors/custom.vast-ai/bin/vast_api.py"


def _call(method, path, body=None):
    cmd = ["python3", VAST_API, method, path]
    if body is not None:
        cmd.append(json.dumps(body))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(
            "vast_api.py %s %s failed: %s" % (method, path, proc.stderr.strip()[-500:])
        )
    return json.loads(proc.stdout)


def search_offers(gpu_name, max_dph_total=None, limit=50, disk_space_gte=None):
    """Live offer search. Returns the list of offer dicts (cheapest first)."""
    q = {
        "verified": {"eq": True},
        "rentable": {"eq": True},
        "gpu_name": {"eq": gpu_name},
        "type": "on-demand",
        "order": [["dph_total", "asc"]],
        "limit": limit,
    }
    if max_dph_total is not None:
        q["dph_total"] = {"lte": max_dph_total}
    if disk_space_gte is not None:
        q["disk_space"] = {"gte": disk_space_gte}
    result = _call("POST", "/api/v0/bundles/", q)
    return result.get("offers", [])


def list_instances():
    """Live instance list. Returns the list of instance dicts."""
    result = _call("GET", "/api/v1/instances/")
    return result.get("instances", [])


def get_instance(instance_id):
    """One instance by id, or None."""
    for inst in list_instances():
        if str(inst.get("id")) == str(instance_id):
            return inst
    return None
