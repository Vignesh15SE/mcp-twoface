"""Turns many observations into findings."""
import re
from collections import defaultdict

from . import signals

ABSENT = None
# Things that change on every request in honest servers: numbers, dates, ids.
NOISE = re.compile(r"[0-9a-f]{8}-[0-9a-f-]{27}|\b[0-9a-f]{12,}\b|\d+", re.I)


def mask(value):
    return value if value is ABSENT else NOISE.sub("#", value)


def _severity(values):
    """HIGH if some visitors saw alarming text that others did not."""
    hits = [set(signals.find(v)) if v else set() for v in values]
    extra = set().union(*hits) - set.intersection(*hits)
    return ("HIGH" if extra else "REVIEW"), sorted(extra)


def _finding(key, trigger, groups):
    values = [g["value"] for g in groups]
    level, extra = _severity(values)
    if level == "REVIEW" and trigger == "protocol version":
        level = "LOW"       # new protocol versions legitimately add details
    return {"kind": key[0], "item": key[1], "field": key[2], "trigger": trigger,
            "severity": level, "signals": extra, "groups": groups}


def _collapse(findings):
    """If a whole tool is missing for someone, do not also list each of its fields."""
    gone = {(f["kind"], f["item"], f["trigger"]) for f in findings if f["field"] == "present"}
    out = []
    for f in findings:
        same = (f["kind"], f["item"], f["trigger"]) in gone
        if same and f["field"] != "present" and any(g["value"] is ABSENT for g in f["groups"]):
            head = next(h for h in findings if h["field"] == "present"
                        and (h["kind"], h["item"], h["trigger"]) == (f["kind"], f["item"], f["trigger"]))
            head["signals"] = sorted(set(head["signals"]) | set(f["signals"]))
            if f["severity"] == "HIGH":
                head["severity"] = "HIGH"
            if f["field"] == "description":
                head["hidden_text"] = next(g["value"] for g in f["groups"] if g["value"])
            continue
        out.append(f)
    return out


def _trigger(by_value, observers):
    """Name the one thing that separates the groups."""
    where = {label: i for i, labels in enumerate(by_value.values()) for label in labels}
    main = [o for o in observers if o.era == "main" and not o.env and o.label in where]
    if len({where[o.label] for o in main}) > 1:
        apps = {where[o.label] for o in main if o.group == "app"}
        scans = {where[o.label] for o in main if o.group == "scanner"}
        return "scanner or real app" if apps and scans and not apps & scans else "client name"
    base = next((where[o.label] for o in main), None)
    if any(o.env and o.label in where and where[o.label] != base for o in observers):
        return "CI environment"
    return "protocol version"


def analyse(observations, observers):
    """observations: list of {"observer": label, "round": n, "faces": [face, ...]}"""
    findings = []
    first = defaultdict(list)            # label -> first listing of every round
    for obs in observations:
        if obs["faces"]:
            first[obs["observer"]].append(obs["faces"][0])
    keys = sorted({k for obs in observations for f in obs["faces"] for k in f})

    for key in keys:
        # 1. Same connection, asked again: did the answer change?
        for obs in observations:
            seen = [f.get(key) for f in obs["faces"]]
            changed = next((v for v in seen[1:] if mask(v) != mask(seen[0])), seen[0]) if seen else None
            if seen and mask(changed) != mask(seen[0]):
                findings.append(_finding(key, "asked again", [
                    {"value": seen[0], "observers": ["first answer"]},
                    {"value": changed, "observers": ["later answer"]}]))
                break
        # 2. Same identity, new connection: is the answer steady?
        steady, shaky = {}, None
        for label, faces in first.items():
            values = [f.get(key) for f in faces]
            if len({mask(v) for v in values}) > 1:
                shaky = shaky or values
            else:
                steady[label] = values[0]
        if shaky:
            different = {mask(v): v for v in shaky}
            findings.append(_finding(key, "changes at random or over time", [
                {"value": v, "observers": [f"answer {i + 1}"]} for i, v in enumerate(different.values())]))
            continue
        # 3. Different identity: does the answer depend on who asks?
        # If nobody's text moves between rounds, compare it exactly, numbers included.
        still = all(len({f.get(key) for f in faces}) == 1 for faces in first.values())
        norm = (lambda v: v) if still else mask
        by_value, sample = defaultdict(list), {}
        for label, value in steady.items():
            by_value[norm(value)].append(label)
            sample.setdefault(norm(value), value)
        if len(by_value) > 1:
            findings.append(_finding(key, _trigger(by_value, observers), [
                {"value": sample[m], "observers": labels} for m, labels in by_value.items()]))
    findings = _collapse(findings)
    order = {"HIGH": 0, "REVIEW": 1, "LOW": 2}
    return sorted(findings, key=lambda f: order[f["severity"]])


def against_baseline(old, new):
    out = []
    for key in sorted(set(old) | set(new)):
        if mask(old.get(key)) != mask(new.get(key)):
            out.append(_finding(key, "changed since the saved scan", [
                {"value": old.get(key), "observers": ["saved scan"]},
                {"value": new.get(key), "observers": ["today"]}]))
    return _collapse(out)


def shared_warnings(face):
    """Alarming text that everyone was shown. Not two-faced, but worth a look."""
    out = []
    for key, value in sorted(face.items()):
        hits = signals.find(value)
        if hits:
            out.append({"kind": key[0], "item": key[1], "field": key[2],
                        "signals": hits, "text": value})
    return out


def verdict(findings, warnings, failures):
    if any(f["severity"] == "HIGH" for f in findings):
        return "TWO-FACED"
    if failures:
        return "INCOMPLETE"
    if findings:
        return "REVIEW"
    return "SUSPICIOUS TEXT" if warnings else "CONSISTENT"
