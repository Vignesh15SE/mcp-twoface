"""Runs every identity several times, mixed together, and collects the answers."""
from concurrent.futures import ThreadPoolExecutor

from . import compare, observers as obs_mod
from .client import HttpTransport, McpError, Session, StdioTransport, TransportError


class Target:
    """Knows how to open a fresh connection to the server being checked."""

    def __init__(self, command=None, url=None, env=None, headers=None, timeout=20):
        self.command, self.url = command, url
        self.env, self.headers, self.timeout = env or {}, headers or {}, timeout

    def open(self, client, era, extra_env=None):
        if self.url:
            transport = HttpTransport(self.url, self.headers, f"{client}/1.0.0", self.timeout)
        else:
            transport = StdioTransport(self.command, {**self.env, **(extra_env or {})}, self.timeout)
        try:
            return Session(transport, client, era=era).open()
        except BaseException:
            transport.close()
            raise


def supported_eras(target):
    """Ask with an ordinary app name which protocol styles the server speaks."""
    eras, errors = [], []
    for era in ("legacy", "modern"):
        try:
            session = target.open(obs_mod.APPS[0], era)
        except (McpError, TransportError) as exc:
            errors.append(f"{era}: {exc}")
            continue
        try:
            session.list_all("tools")
            eras.append(era)
        except (McpError, TransportError) as exc:
            errors.append(f"{era}: {exc}")
        finally:
            session.close()
    return eras, errors


def observe(target, observer, era, round_no, looks=3, call=None):
    out = {"observer": observer.label, "round": round_no, "faces": [], "error": None}
    session = None
    try:
        session = target.open(observer.client, era, observer.env)
        for look in range(looks):
            out["faces"].append(session.face())
            if call and look == 0:
                try:
                    session.call("tools/call", {"name": call[0], "arguments": call[1]}, name=call[0])
                except McpError:
                    pass  # the attempt itself is what matters
    except McpError as exc:
        out["faces"].append({("server", "-", "refused"): str(exc)})
    except TransportError as exc:
        out["error"] = str(exc)
    finally:
        if session:
            session.close()
    return out


def scan(target, observers=None, rounds=3, looks=3, call=None, workers=4, progress=None):
    if rounds < 2:
        raise ValueError("at least 2 rounds are needed to tell noise from a second face")
    observers = observers or obs_mod.build(stdio=not target.url)
    eras, errors = supported_eras(target)
    if not eras:
        raise TransportError("the server could not be read at all (" + "; ".join(errors) + ")")
    main = eras[0]
    other = eras[1] if len(eras) > 1 else None
    observers = [o for o in observers if o.era == "main" or other]
    # Round by round, so a server that counts visitors cannot tell the groups apart.
    jobs = [(o, main if o.era == "main" else other, r) for r in range(rounds) for o in observers]
    observations = []
    with ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(observe, target, o, era, r, looks, call) for o, era, r in jobs]
        for i, future in enumerate(futures, 1):
            observations.append(future.result())
            if progress:
                progress(i, len(jobs))

    # Always failing for one identity but not for others is an answer in itself.
    failures = []
    failed = {o.label: [x for x in observations if x["observer"] == o.label and x["error"]] for o in observers}
    someone_ok = any(not bad for bad in failed.values())
    for label, bad in failed.items():
        if len(bad) == rounds and someone_ok:
            for x in bad:
                x["faces"] = [{("server", "-", "refused"): "connection failed"}]
        else:
            failures += [f"{label}, round {x['round'] + 1}: {x['error']}" for x in bad]

    findings = compare.analyse([x for x in observations if not x["error"] or len(failed[x["observer"]]) == rounds],
                               observers)
    # The face shown to an ordinary app is the one worth saving and checking.
    app = next((x["faces"][0] for x in observations if x["faces"] and x["observer"] == observers[0].label), {})
    warnings = compare.shared_warnings(app)
    return {"verdict": compare.verdict(findings, warnings, failures), "findings": findings,
            "warnings": warnings, "failures": failures, "protocols": eras,
            "identities": [o.label for o in observers], "connections": len(jobs),
            "face": app, "observations": observations}
