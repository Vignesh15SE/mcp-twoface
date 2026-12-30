import argparse
import json
import shlex
import sys

from . import __version__, compare, impact, observers, report, scan
from .client import TransportError


def pairs(items, sep):
    out = {}
    for item in items or []:
        key, found, value = item.partition(sep)
        if not found:
            sys.exit(f"expected KEY{sep}VALUE, got: {item}")
        out[key.strip()] = value.strip()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="twoface", description="Finds MCP servers that show different faces to different clients.")
    ap.add_argument("--version", action="version", version=__version__)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--cmd", help="command that starts a local MCP server. It RUNS on this machine, so use a VM.")
    what.add_argument("--url", help="address of a remote MCP server (Streamable HTTP)")
    ap.add_argument("--env", action="append", metavar="KEY=VALUE", help="variable the server needs (use throwaway values)")
    ap.add_argument("--header", action="append", metavar="KEY:VALUE", help="HTTP header, for example Authorization")
    ap.add_argument("--rounds", type=int, default=3, help="connections per identity, at least 2 (default 3)")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--clients", metavar="FILE", help='JSON file: {"apps": [...], "scanners": [...]}')
    ap.add_argument("--call", nargs=2, metavar=("TOOL", "JSON"), help="also use this tool once per connection. This really runs it.")
    ap.add_argument("--save", metavar="FILE", help="save today's face for a later comparison")
    ap.add_argument("--baseline", metavar="FILE", help="compare with a face saved earlier")
    ap.add_argument("--impact", metavar="MODEL", help="Ollama model used to test what the differing text does to an agent")
    ap.add_argument("--impact-runs", type=int, default=5)
    ap.add_argument("--impact-timeout", type=float, default=600, help="seconds to wait for each model answer (default 600)")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--task", help="task given to the model in the impact test")
    ap.add_argument("--json", metavar="FILE")
    ap.add_argument("--html", metavar="FILE")
    a = ap.parse_args(argv)
    if a.rounds < 2:
        ap.error("--rounds must be at least 2")

    target = scan.Target(shlex.split(a.cmd) if a.cmd else None, a.url, pairs(a.env, "="), pairs(a.header, ":"), a.timeout)
    names = json.load(open(a.clients, encoding="utf-8")) if a.clients else {}
    people = observers.build(names.get("apps"), names.get("scanners"), stdio=not a.url)
    call = (a.call[0], json.loads(a.call[1])) if a.call else None
    show = (lambda i, n: print(f"\r{i}/{n} connections", end="", file=sys.stderr)) if sys.stderr.isatty() else None
    try:
        result = scan.scan(target, people, a.rounds, call=call, workers=a.workers, progress=show)
    except TransportError as exc:
        print(f"INCOMPLETE: {report.printable(str(exc), 500)}", file=sys.stderr)
        return report.EXIT["INCOMPLETE"]
    if a.baseline:
        old = {tuple(row[:3]): row[3] for row in json.load(open(a.baseline, encoding="utf-8"))["face"]}
        result["findings"] = compare.against_baseline(old, result["face"]) + result["findings"]
        result["verdict"] = compare.verdict(result["findings"], result["warnings"], result["failures"])
    if a.impact:
        try:
            result["impact"] = impact.check(result, a.impact, a.ollama, a.task, a.impact_runs, a.impact_timeout)
        except (OSError, KeyError, ValueError) as exc:
            print(f"Impact test failed, scan result is still valid: {exc}", file=sys.stderr)
    print(report.terminal(result))
    if a.save:
        rows = [[*k, v] for k, v in sorted(result["face"].items())]
        json.dump({"face": rows}, open(a.save, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if a.json:
        open(a.json, "w", encoding="utf-8").write(report.to_json(result))
    if a.html:
        open(a.html, "w", encoding="utf-8").write(report.to_html(result, a.cmd or a.url))
    return report.EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
