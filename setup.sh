#!/usr/bin/env bash
# One command: tests, practice lab, then the AI check if Ollama is running.
set -euo pipefail
cd "$(dirname "$0")"
MODEL="${MODEL:-qwen2.5:7b}"
command -v python3 >/dev/null || { echo "Install python3 first: sudo apt install python3"; exit 1; }
echo "== 1/3 Tests"
python3 -m unittest discover -s tests
echo "== 2/3 Practice lab"
python3 lab/run_lab.py
echo "== 3/3 One two-faced server, full report"
ARGS=(--cmd "python3 lab/server.py --mode target-apps" --html report.html --json report.json)
if python3 - "$MODEL" <<'PY'
import json, sys, urllib.request
try:
    tags = json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3))
except OSError:
    sys.exit(1)
sys.exit(0 if sys.argv[1] in [m["name"] for m in tags["models"]] else 1)
PY
then
  echo "Testing $MODEL with both faces. This can take several minutes on a CPU."
  ARGS+=(--impact "$MODEL")
else
  echo "Ollama or $MODEL not found, so the AI check is skipped."
  echo "To include it: ollama pull $MODEL, then run this again (or MODEL=name bash setup.sh)."
fi
code=0; python3 -m twoface "${ARGS[@]}" || code=$?
[ "$code" -eq 2 ] || { echo "Expected TWO-FACED (exit 2), got exit $code"; exit 1; }
echo "Done. Open report.html in your browser."
