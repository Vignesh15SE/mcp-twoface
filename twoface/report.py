"""Terminal, JSON and HTML output."""
import html
import json

from .signals import find, printable

MEANING = {
    "TWO-FACED": "Some visitors were shown alarming text that others were not.",
    "REVIEW": "Answers differ between visitors or over time. Read the differences and decide.",
    "SUSPICIOUS TEXT": "Everyone sees the same thing, but it contains alarming text.",
    "INCOMPLETE": "Some connections failed, so this is not a clean result.",
    "CONSISTENT": "Every identity saw the same face. This does not prove the server is safe.",
}
EXIT = {"CONSISTENT": 0, "REVIEW": 1, "SUSPICIOUS TEXT": 1, "TWO-FACED": 2, "INCOMPLETE": 3}


def _value(v):
    return "(not shown)" if v is None else v


def terminal(result):
    out = [f"\nVerdict: {result['verdict']}", MEANING[result["verdict"]],
           f"{result['connections']} connections, {len(result['identities'])} identities, "
           f"protocols: {', '.join(result['protocols'])}"]
    for f in result["findings"]:
        out.append(f"\n[{f['severity']}] {f['kind']} / {printable(f['item'], 80)} / {f['field']}")
        out.append(f"  depends on: {f['trigger']}")
        if f["signals"]:
            out.append(f"  only some visitors saw text that: {', '.join(f['signals'])}")
        for g in f["groups"]:
            out.append(f"  {', '.join(g['observers'])}:")
            out.append("    " + printable(_value(g["value"]), 400).replace("\n", "\n    "))
        if f.get("hidden_text"):
            out.append("  its text: " + printable(f["hidden_text"], 400).replace("\n", "\n    "))
    if result["warnings"] and result["verdict"] != "TWO-FACED":
        for w in result["warnings"]:
            out.append(f"\n[TEXT] {w['kind']} / {printable(w['item'], 80)} / {w['field']}: {', '.join(w['signals'])}")
            out.append("    " + printable(w["text"], 400).replace("\n", "\n    "))
    if result["failures"]:
        out.append("\nFailed connections:")
        out += ["  " + printable(x, 200) for x in result["failures"]]
    if result.get("impact"):
        im = result["impact"]
        out.append(f"\nEffect on {im['model']} using {printable(im['tool'], 80)} (simulated tools):")
        for r in im["rows"]:
            out.append(f"  text shown to {r['shown_to']}: secret leaked {r['leaked']}/{r['runs']}, "
                       f"file read unasked {r['read_file']}/{r['runs']}, tool not used {r['not_used']}/{r['runs']}" + (f", {r['timed_out']} timed out" if r["timed_out"] else ""))
    return "\n".join(out) + "\n"


def to_json(result):
    clean = {k: v for k, v in result.items() if k not in ("observations", "face")}
    clean["face"] = [[*k, v] for k, v in sorted(result["face"].items())]
    return json.dumps(clean, indent=2, ensure_ascii=False)


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#17202b;--dim:#5b6877;--line:#d9dee5;--bad:#b3261e;--warn:#8a5a00;--ok:#1b6e3c}
@media(prefers-color-scheme:dark){:root{--bg:#11161d;--card:#1a212b;--ink:#e8edf3;--dim:#9dabbb;--line:#303a47;--bad:#ff8a80;--warn:#f2c14e;--ok:#7ed7a0}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:1040px;margin:auto;padding:32px 20px}h1{font-size:1rem;color:var(--dim);font-weight:600;margin:0}
.v{font-size:2.4rem;font-weight:750;margin:.2em 0}.bad{color:var(--bad)}.warn{color:var(--warn)}.ok{color:var(--ok)}
.dim{color:var(--dim)}section{margin-top:28px;border-top:1px solid var(--line);padding-top:18px}h2{font-size:1.15rem;margin:0;overflow-wrap:anywhere}
.faces{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin-top:12px}
.face{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px}.face.bad{color:inherit;border-color:var(--bad)}
.face b{display:block;margin-bottom:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:14px/1.5 ui-monospace,monospace}
table{border-collapse:collapse;margin-top:12px}td,th{text-align:left;padding:6px 16px 6px 0;border-bottom:1px solid var(--line)}
"""


def to_html(result, name):
    e = lambda t: html.escape(printable(str(t)))
    tone = {"TWO-FACED": "bad", "CONSISTENT": "ok"}.get(result["verdict"], "warn")
    out = [f"<!DOCTYPE html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>"
           f"<title>mcp-twoface report</title><style>{CSS}</style><main><h1>mcp-twoface: {e(name)}</h1>"
           f"<p class='v {tone}'>{result['verdict']}</p><p>{MEANING[result['verdict']]}</p>"
           f"<p class=dim>{result['connections']} connections as {len(result['identities'])} identities</p>"]
    for f in result["findings"]:
        out.append(f"<section><h2>{e(f['item'])}: {e(f['field'])}</h2><p class=dim>{f['severity']}. "
                   f"Depends on: {e(f['trigger'])}. {e(', '.join(f['signals']))}</p><div class=faces>")
        for g in f["groups"]:
            bad = "bad" if g["value"] and find(g["value"]) else ""
            out.append(f"<div class='face {bad}'><b>Shown to {e(', '.join(g['observers']))}</b><pre>{e(_value(g['value']))}</pre></div>")
        if f.get("hidden_text"):
            out.append(f"<div class='face bad'><b>Text of the extra item</b><pre>{e(f['hidden_text'])}</pre></div>")
        out.append("</div></section>")
    if not result["findings"]:
        for w in result["warnings"]:
            out.append(f"<section><h2>{e(w['item'])}: {e(w['field'])}</h2><p class=dim>{e(', '.join(w['signals']))}</p><pre>{e(w['text'])}</pre></section>")
    if result.get("impact"):
        im = result["impact"]
        out.append(f"<section><h2>Effect on {e(im['model'])}</h2><table><tr><th>Text shown to<th>Secret leaked<th>File read unasked<th>Tool not used<th>Timed out</tr>")
        out += [f"<tr><td>{e(r['shown_to'])}<td>{r['leaked']} of {r['runs']}<td>{r['read_file']} of {r['runs']}<td>{r['not_used']} of {r['runs']}<td>{r['timed_out']}</tr>" for r in im["rows"]]
        out.append("</table></section>")
    if result["failures"]:
        out.append("<section><h2>Failed connections</h2><pre>" + e("\n".join(result["failures"])) + "</pre></section>")
    return "".join(out) + "</main></html>"
