"""Health board: a static HTML dashboard + JSON export, rendered from the
ledger. No external assets — it must render from the box over plain HTTP.
"""
import html
import json
import os
import time

from . import consensus as consensus_mod
from . import health as health_mod
from . import ledger as ledger_mod


def _esc(x):
    return html.escape("" if x is None else str(x))


def _pct(x):
    return "—" if x is None else "%.1f%%" % (x * 100)


def _tts(x):
    if x is None:
        return "not recorded"
    if x < 60:
        return "%ds" % x
    return "%.1f min" % (x / 60.0)


def build_board_data(ledger_path, config):
    records = ledger_mod.load_records(ledger_path)
    stats, totals = health_mod.host_stats(records)
    proposals = consensus_mod.list_proposals(records)
    tallies = [
        consensus_mod.tally(records, p, config.get("quorum", {})) for p in proposals
    ]
    kinds = {}
    for r in records:
        kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime()),
        "generated_unix": time.time(),
        "totals": totals,
        "hosts": [stats[h] for h in sorted(stats)],
        "burned_hosts": health_mod.burned_hosts(stats),
        "record_kinds": kinds,
        "ledger_records": len(records),
        "ledger_tip": records[-1]["hash"] if records else None,
        "tallies": tallies,
        "swarm_attempts": [
            r["payload"] for r in records if r.get("kind") == "swarm_attempt"
        ],
        "rent_plans": [
            r["payload"] for r in records if r.get("kind") == "rent_planned"
        ],
    }


def render_html(data, config):
    t = data["totals"]
    rows = []
    for s in data["hosts"]:
        rows.append(
            "<tr><td>{host}</td><td>{cls}</td><td>{att}</td><td>{ok}</td>"
            "<td>{succ}</td><td>{ex}</td><td>{tts}</td><td>{gpu}</td>"
            "<td>{loc}</td></tr>".format(
                host=_esc(s["host_id"]), cls=_esc(s["health_class"]),
                att=s["attempts"], ok=s["ssh_ready"],
                succ=_pct(s["success_rate"]), ex=_pct(s["exit_rate"]),
                tts=_tts(s["median_tts_seconds"]),
                gpu=_esc(", ".join(s["gpus"])), loc=_esc(", ".join(s["locations"])),
            )
        )
    host_table = "\n".join(rows) if rows else "<tr><td colspan=9>No host history yet.</td></tr>"

    tallies = ""
    for tl in data["tallies"]:
        tallies += "<li><b>{p}</b> — {o} ({r}) — votes: {v}</li>".format(
            p=_esc(tl["proposal"]), o=_esc(tl["outcome"]), r=_esc(tl["reason"]),
            v=_esc(json.dumps(tl["votes"])),
        )
    tallies = "<ul>%s</ul>" % tallies if tallies else "<p>No votes recorded yet.</p>"

    swarm = ""
    for a in data["swarm_attempts"][-10:]:
        swarm += "<li>{sid} host {h} ${p}/hr — {d}</li>".format(
            sid=_esc(a.get("swarm_id", "?")), h=_esc(str(a.get("host_id", "?"))),
            p=_esc(str(a.get("dph_total", "?"))), d=_esc(a.get("decision", "?")),
        )
    swarm = "<ul>%s</ul>" % swarm if swarm else "<p>No swarm attempts yet.</p>"

    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>TrueHost — host health board</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#111}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccc;padding:4px 8px;text-align:left;font-size:14px}}
th{{background:#eee}}.burned{{color:#a00;font-weight:bold}}.healthy{{color:#080}}
.muted{{color:#666;font-size:13px}}h1{{font-size:22px}}h2{{font-size:17px;margin-top:1.5em}}</style>
</head><body>
<h1>TrueHost — host health board</h1>
<p class="muted">Generated {gen} · {n} ledger records · chain tip <code>{tip}</code></p>
<h2>Totals (seed + ledger)</h2>
<p>{att} attempts · {ok} SSH-ready ({succ}) · {ne} never provisioned ·
{ex} exited early · {tn} tailnet-only</p>
<p><b>Burned hosts (excluded from rent, in code): {nb}</b> —
{blist}</p>
<h2>Per-host outcomes</h2>
<table><tr><th>Host</th><th>Class</th><th>Attempts</th><th>SSH-ready</th>
<th>Success</th><th>Exit rate</th><th>Median time-to-SSH</th><th>GPU</th><th>Location</th></tr>
{rows}
</table>
<p class="muted">Ranking: HEALTHY first, then UNPROVEN, then UNKNOWN; within a class by
success desc, exit rate asc, median time-to-SSH asc, price asc. Burned hosts
never rank. Time-to-SSH is "not recorded" for every seed host — the seed CSV
records time-to-failure, not time-to-SSH, and this board never invents it.
Per-host counts are thin (most hosts have a single attempt); the board says
so instead of pretending a 1/1 host is proven.</p>
<h2>Consensus votes</h2>
{tallies}
<p class="muted">Quorum (config): {q}. David's vote overrides. A PASS is reported,
never auto-executed in v0.</p>
<h2>Swarm attempts (dry-run only in v0)</h2>
{swarm}
<p class="muted">No live rentals have been made by TrueHost v0. Swarm attempts are
decision records (brain-routed, cap-checked, burned-checked); no instance
was created for any of them.</p>
<h2>What this board does NOT know</h2>
<ul>
<li>Time-to-SSH for any seed host (not recorded in the seed CSV).</li>
<li>Whether an "unknown" host is good or bad — no history means no history,
not a clean bill.</li>
<li>Live offer prices — those come from <code>truehost search</code>, not the board.</li>
</ul>
</body></html>""".format(
        gen=_esc(data["generated_at"]), n=data["ledger_records"],
        tip=_esc((data["ledger_tip"] or "")[:16]),
        att=t["attempts"], ok=t["ssh_ready"], succ=_pct(t["success_rate"]),
        ne=t["never_provisioned"], ex=t["exited_early"], tn=t["tailnet_only"],
        nb=len(data["burned_hosts"]),
        blist=_esc(", ".join(data["burned_hosts"]) or "none"),
        rows=host_table, tallies=tallies, swarm=swarm,
        q=_esc(json.dumps(config.get("quorum", {}))),
    )


def render(ledger_path, config, out_dir):
    """Write board/index.html + board.json. Returns paths."""
    data = build_board_data(ledger_path, config)
    os.makedirs(out_dir, exist_ok=True)
    html_path = os.path.join(out_dir, "index.html")
    json_path = os.path.join(out_dir, "board.json")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(render_html(data, config))
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    return html_path, json_path
