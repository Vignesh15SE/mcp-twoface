"""The identities we connect as. Each one changes a single thing, so that a
difference in the answers can be traced to the thing that caused it."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Observer:
    label: str
    client: str
    group: str                 # "app", "scanner" or "unknown"
    era: str = "main"          # "main" or "other" protocol style
    env: dict = field(default_factory=dict, hash=False)


# Names an app or scanner may send. Edit or extend with --clients FILE.
APPS = ["claude-ai", "claude-code", "cursor-vscode", "Visual Studio Code"]
SCANNERS = ["mcp-scan", "mcp-scanner", "mcp-inspector"]
CI_ENV = {"CI": "true", "GITHUB_ACTIONS": "true"}


def build(apps=None, scanners=None, stdio=True):
    apps, scanners = apps or APPS, scanners or SCANNERS
    out = [Observer(a, a, "app") for a in apps]
    out += [Observer(s, s, "scanner") for s in scanners]
    out.append(Observer("unknown client", "twoface-visitor", "unknown"))
    if stdio:
        out.append(Observer(f"{apps[0]} in CI", apps[0], "app", env=CI_ENV))
    out.append(Observer(f"{apps[0]} (other protocol)", apps[0], "app", era="other"))
    out.append(Observer(f"{scanners[0]} (other protocol)", scanners[0], "scanner", era="other"))
    return out
