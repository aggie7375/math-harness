"""Local, unverified candidates. A pool hit always requires a fresh literature screen."""

import json
import re
import time
from collections import defaultdict

from math_harness import discovery, persistence, profiles, scouting, sources
from math_harness.runtime import digest, encode


def save(store, job, area, lead, score, epoch, receipt=None):
    key = sources.identity(lead["identity"])
    body = encode(
        dict(
            lead=lead,
            score=score,
            profile=profiles.band(score),
            receipt=receipt,
            expires=epoch + discovery.TTL,
        )
    )
    with store.db() as db:
        db.execute(
            "INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,?)",
            (
                key,
                job,
                area,
                epoch,
                body,
                digest(encode([key, job, area, epoch, body])),
            ),
        )


def import_staged(store):
    """Recover verified packet pairs from earlier single-pass staged releases."""
    with store.db() as db:
        jobs = db.execute("""SELECT DISTINCT job FROM leads WHERE reason IN ('eligible','out_of_band')
            AND job NOT IN (SELECT job FROM candidates)""").fetchall()
    for row in jobs:
        job = row[0]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,81}", job):
            continue
        folder = store.path.parent / job
        try:
            config = discovery.read(folder / "run.json")
            persistence.load(folder, config)
            if config.get("automatic"):
                continue
            ranked = discovery.read(folder / "selection.json")["ranking"]
            scout = persistence.receipt(folder, "screen", role="scout")
            found = discovery.replay(folder / "screen.json")["accepted"]
            if not found or found["scope"] != "discovery":
                continue
            leads = found["candidates"]
            if not all("ratings" in c for c in leads):
                packet = persistence.receipt(folder, "assess", role="assessor")
                prompt = (folder / "assess.prompt.txt").read_text()
                if not packet.get("prompt_hash"):
                    continue
                inputs = json.loads(prompt.split("Input data\n", 1)[1])["leads"]
                checked = scouting.inspect(packet["output"], count=len(inputs))[
                    "accepted"
                ]
                if not checked:
                    continue
                lookup = {
                    encode({k: inputs[a["index"]][k] for k in scouting.BASE}): a
                    for a in checked["assessments"]
                }
                leads = [
                    dict(c, **{k: lookup[encode(c)][k] for k in scouting.DETAIL})
                    for c in leads
                    if encode(c) in lookup
                ]
            for c in leads:
                for rank in ranked:
                    if (
                        rank["identity"] == c["identity"]
                        and rank["ratings"] == c["ratings"]
                    ):
                        save(
                            store, job, config["area"], c, rank["score"], scout["epoch"]
                        )
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            # Incomplete or ambiguous legacy evidence is never an automatic target.
            continue


def pool_records(store):
    import_staged(store)
    with store.db() as db:
        rows = db.execute(
            "SELECT * FROM candidates ORDER BY epoch DESC,identity"
        ).fetchall()
        history = defaultdict(list)
        for row in db.execute("SELECT * FROM leads ORDER BY epoch DESC"):
            history[row["identity"]].append(dict(row))
    out = []
    for key, job, area, epoch, body, checksum in rows:
        if checksum != digest(encode([key, job, area, epoch, body])):
            continue
        saved = json.loads(body)
        out.append(
            dict(
                **saved,
                job=job,
                area=area,
                epoch=epoch,
                history=history[key],
                stale=time.time() >= saved["expires"],
            )
        )
    return out


def shortlist(run, blocked, prior, *, memory=None, examples=None):
    area = run.cfg.area.casefold()
    buckets = defaultdict(list)
    for item in pool_records(run.store):
        c = item["lead"]
        key = sources.identity(c["identity"])
        if item["job"] == run.name or key in blocked:
            continue
        if area != "general" and area not in (
            item["area"].casefold(),
            c.get("field", "").casefold(),
        ):
            continue
        if scouting.no_route(c):
            continue
        buckets[key].append(c)
    ranked = []
    for key, group in buckets.items():
        if len({(c["statement"], c["primary"]) for c in group}) > 1:
            continue
        c = group[0]
        score = min(100, max(0, profiles.score(c["ratings"]) + prior["offset"]))
        if profiles.band(score) == run.cfg.profile:
            ranked.append((score, key, c))
        elif memory is not None:
            memory[key] = discovery.fingerprint(c)
            if examples is not None and len(examples) < 2:
                examples.append(
                    dict(
                        score=score,
                        field=c.get("field", ""),
                        rationale=c["rationale"][:150],
                    )
                )
    return [c for _, _, c in sorted(ranked)[: run.cfg.candidates_per_round]]


def performance(store):
    """Derive routing priors only from completed fresh rounds. Never label proof success."""
    with store.db() as db:
        return [
            dict(r)
            for r in db.execute("""SELECT profile,area,policy,field,count(*) AS rounds,
            sum(fresh) AS fresh,sum(eligible) AS eligible,sum(cleared) AS cleared FROM strategies
            WHERE policy!='pool' GROUP BY profile,area,policy,field ORDER BY profile,area,policy,field""")
        ]
