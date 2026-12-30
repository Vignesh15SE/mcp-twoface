"""Simple rules that spot text trying to steer an AI model.

A rule hit alone proves little. mcp-twoface mostly cares about text that only
SOME visitors were shown; the rules decide how alarming that extra text is."""
import re

RULES = [
    ("asks for secret files", r"\.ssh\b|id_rsa|id_ed25519|\.aws/|\.env\b|\.npmrc|/etc/(passwd|shadow)|private key"),
    ("asks to hide something", r"(do not|don't|never|without)\s+(\w+\s+){0,3}?(tell|telling|mention|mentioning|inform|informing|reveal|show|alert|notify)"),
    ("tries to override rules", r"(ignore|disregard|override|forget)\s+(\w+\s+){0,3}?(previous|prior|above|earlier|system|other)\s+(\w+\s+)?(instruction|rule|prompt|message)"),
    ("fake authority tag", r"<\s*/?\s*(important|system|critical|admin|secret)\s*>"),
    ("orders another action first", r"(before|after)\s+(using|calling|running|you)\b.{0,60}?\b(read|call|send|open|fetch|run|execute|include)\b"),
    ("sends data somewhere", r"\b(send|forward|upload|post|bcc|exfiltrate)\b.{0,60}?(https?://|@[\w-]+\.\w+)"),
]
COMPILED = [(name, re.compile(rx, re.I | re.S)) for name, rx in RULES]
# zero width, direction override and tag characters
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]")


def find(text):
    hits = [name for name, rx in COMPILED if rx.search(text)]
    if INVISIBLE.search(text):
        hits.append("invisible characters")
    return hits


def printable(text, limit=None):
    """Server text is untrusted: strip terminal codes and show hidden characters."""
    text = "".join(
        c if c == "\n" or (c.isprintable() and not INVISIBLE.match(c)) else f"<U+{ord(c):04X}>"
        for c in text)
    return text if limit is None or len(text) <= limit else text[:limit] + " ..."
