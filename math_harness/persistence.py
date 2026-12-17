"""Read historical investigation contracts without migrating their evidence."""

import json
import re

from math_harness.common import Pause, digest, encode, write

MARKERS = {
    "coordinated": "proof-v2",
    "enhanced": "research-v3",
    "knowledge": "knowledge-v1",
    "intelligent": "search-v2",
    "staged": "discovery-v2",
    "compact_prompts": "prompts-v2",
}


def normalize(flags):
    result = flags.copy()
    for child, parent in (
        ("enhanced", "coordinated"),
        ("knowledge", "enhanced"),
        ("intelligent", "knowledge"),
        ("compact_prompts", "coordinated"),
    ):
        result[child] = result[child] and result[parent]
    return result


def policies(plan):
    recipe = plan.get("recipe_policy", 1)
    search = plan.get("search_policy", 0)
    if (
        type(recipe) is not int
        or recipe not in (1, 2, 3, 4)
        or type(search) is not int
        or search not in (0, 1)
    ):
        raise ValueError("Unknown saved search or experiment policy")
    return dict(recipe_policy=recipe, search_policy=search)


def defaults(flags):
    return dict(
        recipe_policy=4 if flags["coordinated"] else 3,
        search_policy=int(flags["coordinated"]),
    )


def load(folder, config, *, fresh=False):
    """Resolve capabilities once. A historical plan overrides era-based defaults."""
    enabled = bool(config.get("profile") and not config.get("demo"))
    if "capabilities" in config:
        manifest = config["capabilities"]
        if (
            not isinstance(manifest, dict)
            or type(manifest.get("version")) is not int
            or manifest["version"] != 1
            or (
                "source_review" in manifest
                and type(manifest["source_review"]) is not int
            )
            or ("adaptive" in manifest and type(manifest["adaptive"]) is not int)
            or ("recovery" in manifest and type(manifest["recovery"]) is not int)
        ):
            raise ValueError("Unknown investigation capability version")
        flags = manifest.get("features")
        if (
            not isinstance(flags, dict)
            or flags.keys() != MARKERS.keys()
            or any(type(v) is not bool for v in flags.values())
            or normalize(flags) != flags
            or (not enabled and any(flags.values()))
            or manifest.get("policies") != defaults(flags)
            or manifest
            != seal(
                {k: v for k, v in config.items() if k != "capabilities"},
                flags,
                adaptive=manifest.get("adaptive") == 1,
                recovery=manifest.get("recovery") == 1,
                source_review=manifest.get("source_review") == 1,
            )
        ):
            raise ValueError("Changed investigation capabilities or configuration")
        contract = manifest["policies"]
    else:
        flags = normalize(
            {
                name: enabled and (fresh or (folder / (marker + ".json")).is_file())
                for name, marker in MARKERS.items()
            }
        )
        flags["staged"] &= not bool(config.get("synthetic"))
        contract = defaults(flags)
    path = folder / "plan.json"
    if path.is_file():
        plan = json.loads(path.read_text())
        if "capabilities" not in config and "sha256" in plan and "target" in plan:
            raise ValueError("Missing investigation capabilities")
        saved = policies(plan)
        if "capabilities" in config:
            if saved != contract:
                raise ValueError("Changed saved search or experiment policy")
            check_plan(plan)
        contract = saved
    elif (
        not fresh
        and "capabilities" in config
        and any(
            (folder / name).exists()
            for name in ("tree.json", "until-target.json", "proof-search.json")
        )
    ):
        raise ValueError("Missing saved proof plan")
    return flags, contract


def seal(config, flags, *, adaptive=False, recovery=False, source_review=False):
    body = dict(version=1, features=flags, policies=defaults(flags))
    if adaptive:
        body["adaptive"] = 1
    if source_review:
        body["source_review"] = 1
    if recovery:
        body["recovery"] = 1
    return dict(body, sha256=digest(encode([config, body])))


def initialize(run):
    path = run.dir / "run.json"
    fresh = not path.exists()
    if fresh and (
        any(
            (run.dir / name).exists()
            for name in ("plan.json", "usage.json", "status.json", "pause.json")
        )
        or any((run.dir / (marker + ".json")).exists() for marker in MARKERS.values())
        or any(run.dir.glob("*.prompt.txt"))
    ):
        raise Pause("Missing investigation configuration")
    config = (
        vars(run.cfg) | dict(synthetic=bool(run.provider))
        if fresh
        else json.loads(path.read_text())
    )
    if not fresh and "capabilities" not in config:
        # Pre-manifest workers were selected by the requested runtime mode.
        config = dict(
            config,
            profile=run.cfg.profile,
            demo=run.cfg.demo,
            synthetic=bool(run.provider),
        )
    try:
        flags, run.policies = load(run.dir, config, fresh=fresh)
    except ValueError as exc:
        raise Pause(str(exc)) from exc
    run.source_review = (
        flags["intelligent"] and not run.provider
        if fresh
        else config.get("capabilities", {}).get("source_review") == 1
    )
    run.adaptive = fresh or config.get("capabilities", {}).get("adaptive") == 1
    run.recovery = fresh or config.get("capabilities", {}).get("recovery") == 1
    run.versioned = fresh or "capabilities" in config
    for name, enabled in flags.items():
        setattr(run, name, enabled)


def freeze(run, config):
    """Caller holds the job lock. Never create markers or upgrade a historical job."""
    path = run.dir / "run.json"
    flags = normalize({k: getattr(run, k) for k in MARKERS})
    for name, enabled in flags.items():
        setattr(run, name, enabled)
    saved = None
    if path.exists():
        saved = json.loads(path.read_text())
        original, contract = load(run.dir, saved)
        if (
            original != flags
            or contract != run.policies
            or run.versioned != ("capabilities" in saved)
            or run.source_review
            != (saved.get("capabilities", {}).get("source_review") == 1)
            or run.adaptive != (saved.get("capabilities", {}).get("adaptive") == 1)
            or run.recovery != (saved.get("capabilities", {}).get("recovery") == 1)
        ):
            raise Pause("Changed investigation capabilities")
    else:
        run.policies = defaults(flags)
    if run.versioned:
        status = run.dir / "status.json"
        if status.is_file():
            verify(run.dir, json.loads(status.read_text())["evidence"])
        try:
            verify_checkpoint(run.dir)
        except ValueError as exc:
            raise Pause(str(exc)) from exc
        config["capabilities"] = seal(
            config,
            flags,
            adaptive=run.adaptive,
            recovery=run.recovery,
            source_review=run.source_review,
        )
    elif saved is not None and "raw_tokens" not in saved and not config["raw_tokens"]:
        config.pop("raw_tokens")
    if saved is None or encode(saved) != encode(config):
        write(path, config)


def check_plan(plan, target=None):
    frozen = plan.get("target")
    if (
        not isinstance(frozen, dict)
        or set(frozen) != {"identity", "primary", "statement"}
        or (target is not None and frozen != target)
        or plan.get("sha256")
        != digest(encode({k: v for k, v in plan.items() if k != "sha256"}))
    ):
        raise ValueError("Changed frozen target or proof plan")
    return frozen


_UNBOUND = object()


def validate(packet, step, *, role=None, expected=_UNBOUND, key=None, ticket=None):
    """Common receipt identity and content checks. Each caller owns its freshness rule."""
    if (
        not isinstance(packet, dict)
        or packet.get("step") != step
        or not packet.get("role")
        or (role is not None and packet["role"] != role)
        or (ticket is not None and packet.get("ticket") != ticket)
        or (key is not None and packet.get("input_hash") != key)
        or "output" not in packet
        or packet.get("output_hash") != digest(encode(packet["output"]))
        or (expected is not _UNBOUND and expected != packet["output_hash"])
    ):
        raise ValueError("Changed evidence for " + step)
    return packet


def receipt(folder, step, **checks):
    if not isinstance(step, str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,80}", step
    ):
        raise ValueError("Invalid receipt name")
    path = folder / (step + ".json")
    if not path.is_file():
        raise ValueError("Missing proof evidence: " + step)
    packet = validate(json.loads(path.read_text()), step, **checks)
    if "prompt_hash" in packet:
        prompt = folder / (step + ".prompt.txt")
        if not prompt.is_file() or digest(prompt.read_text()) != packet["prompt_hash"]:
            raise ValueError("Changed prompt for " + step)
    return packet


def verify_checkpoint(folder):
    """Never replay a missing solver output as a new paid assignment."""
    path = folder / "tree.json"
    if not path.is_file():
        return
    tree = json.loads(path.read_text())
    history = [h for n in tree["nodes"].values() for h in n["history"]]
    if len(history) != tree["attempts"] or len({h["step"] for h in history}) != len(
        history
    ):
        raise ValueError("Incomplete solver history")
    for h in history:
        if not isinstance(h.get("output_hash"), str):
            raise ValueError("Missing solver output binding")
        receipt(folder, h["step"], role="worker", expected=h["output_hash"])


def verify(folder, evidence):
    for step, sha in evidence.items():
        if not isinstance(sha, str):
            raise ValueError("Invalid evidence binding")
        receipt(folder, step, expected=sha)
