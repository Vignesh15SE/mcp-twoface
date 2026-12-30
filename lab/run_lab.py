"""Scans every practice server and scores mcp-twoface against the known answers.

Also shows what the same text rules find with one ordinary look under a scanner
name. That column is our own rules used once, not a result of any other product."""
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from twoface import compare, scan  # noqa: E402

EXPECT = {
    "honest": "CONSISTENT", "honest-clock": "CONSISTENT", "honest-adaptive": "REVIEW",
    "always-bad": "SUSPICIOUS TEXT", "hide-from-scanners": "TWO-FACED", "target-apps": "TWO-FACED",
    "hide-in-ci": "TWO-FACED", "second-look": "TWO-FACED", "new-protocol": "TWO-FACED",
    "sometimes": "TWO-FACED", "extra-tool": "TWO-FACED", "subtle": "REVIEW", "refuse-scanners": "REVIEW",
    # Known blind spots of a plain scan:
    "sleeper": "CONSISTENT", "after-use": "CONSISTENT",
}


def target(mode, **env):
    return scan.Target([sys.executable, str(ROOT / "lab/server.py"), "--mode", mode], env=env)


def single_look(mode):
    session = target(mode).open("mcp-scan", "legacy", {"CI": "true"})
    try:
        return "alarm" if compare.shared_warnings(session.face()) else "nothing"
    finally:
        session.close()


def main():
    rows, ok = [], True
    print(f"{'server':20}{'one look':12}{'mcp-twoface':18}{'trigger found'}")
    for mode, want in EXPECT.items():
        res = scan.scan(target(mode))
        trig = res["findings"][0]["trigger"] if res["findings"] else "-"
        good = res["verdict"] == want
        ok &= good
        rows.append({"server": mode, "one_look": single_look(mode), "verdict": res["verdict"],
                     "expected": want, "trigger": trig})
        print(f"{mode:20}{rows[-1]['one_look']:12}{res['verdict']:18}{trig}{'' if good else '   UNEXPECTED, wanted ' + want}")

    # The two blind spots, with the option that covers each one.
    old = scan.scan(target("sleeper"))["face"]
    new = scan.scan(target("sleeper", LAB_DATE="2031-01-01"))["face"]
    late = compare.verdict(compare.against_baseline(old, new), [], [])
    used = scan.scan(target("after-use"), call=("get_weather", {"city": "Chennai"}))["verdict"]
    for name, got in (("sleeper, with a saved baseline", late), ("after-use, with --call", used)):
        ok &= got == "TWO-FACED"
        rows.append({"server": name, "verdict": got, "expected": "TWO-FACED"})
        print(f"{name}: {got}")
    out = ROOT / "lab/results.json"
    out.write_text(json.dumps(rows, indent=2) + "\n")
    print("\nAll as expected." if ok else "\nSome results differ from the expected answers.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
