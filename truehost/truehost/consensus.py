"""Consensus (vote) — v0: the vote ledger schema + tally + quorum check.

A vote is a record: voter, proposal, vote (yes/no), beacon hash (from the
live brain routing receipt — the vote intent is routed through brain first,
so every vote carries beacon provenance like every other TrueHost record).

Quorum rules live in config.json (David's to set — v0 defaults):
  voters: beacon, talitha, david
  kill_votes_needed: 2 (a keep/kill decision needs 2 of 3 yes)
  david_override: true (David's vote decides, whichever way he votes)

Tally outcomes: PASS / FAIL / OPEN (quorum not reached either way).
v0.1 (NOT this build): acting on a PASS automatically (rent/kill/re-roll).
In v0 a PASS is reported and a human acts on it. Nothing auto-executes.
"""
from . import ledger as ledger_mod

VOTE_KINDS = ("vote",)


def record_vote(ledger_path, voter, proposal, vote, brain_receipt, note=""):
    """Append a vote record. vote must be 'yes' or 'no'."""
    if vote not in ("yes", "no"):
        raise ValueError("vote must be 'yes' or 'no'")
    return ledger_mod.append_record(
        ledger_path,
        "vote",
        {
            "voter": voter,
            "proposal": proposal,
            "vote": vote,
            "brain_hash": (brain_receipt or {}).get("hash"),
            "brain_id": (brain_receipt or {}).get("id"),
            "brain_cluster": (brain_receipt or {}).get("cluster"),
            "note": note,
        },
        actor=voter,
    )


def tally(records, proposal, quorum_cfg):
    """Tally votes for one proposal. Returns a dict with the outcome."""
    voters = quorum_cfg.get("voters", ["beacon", "talitha", "david"])
    needed = quorum_cfg.get("kill_votes_needed", 2)
    david_override = quorum_cfg.get("david_override", True)
    # Latest vote per voter wins (a voter may change their mind; the record
    # keeps every vote, the tally uses the newest per voter).
    latest = {}
    for rec in records:
        if rec.get("kind") != "vote":
            continue
        p = rec.get("payload", {})
        if p.get("proposal") != proposal:
            continue
        latest[p.get("voter")] = p.get("vote")
    yes = [v for v, x in latest.items() if x == "yes"]
    no = [v for v, x in latest.items() if x == "no"]
    if david_override and latest.get("david") == "yes":
        outcome, reason = "PASS", "David voted yes (override)"
    elif david_override and latest.get("david") == "no":
        outcome, reason = "FAIL", "David voted no (override)"
    elif len(yes) >= needed:
        outcome, reason = "PASS", "%d of %d yes votes (quorum %d)" % (
            len(yes), len(voters), needed)
    elif len(no) >= needed:
        outcome, reason = "FAIL", "%d of %d no votes (quorum %d)" % (
            len(no), len(voters), needed)
    else:
        outcome, reason = "OPEN", "quorum not reached: %d yes, %d no, need %d" % (
            len(yes), len(no), needed)
    return {
        "proposal": proposal,
        "votes": latest,
        "yes": sorted(yes),
        "no": sorted(no),
        "quorum_needed": needed,
        "voters": voters,
        "outcome": outcome,
        "reason": reason,
    }


def list_proposals(records):
    """All proposals that have at least one vote, in first-seen order."""
    seen = []
    for rec in records:
        if rec.get("kind") != "vote":
            continue
        p = rec.get("payload", {}).get("proposal")
        if p and p not in seen:
            seen.append(p)
    return seen
