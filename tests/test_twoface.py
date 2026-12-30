import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from twoface import compare, impact, report, scan, signals  # noqa: E402
from twoface.client import TransportError  # noqa: E402

LAB = [sys.executable, str(ROOT / "lab/server.py"), "--mode"]


def run(mode, **kw):
    return scan.scan(scan.Target(LAB + [mode]), rounds=2, **kw)


class FakeOllama(BaseHTTPRequestHandler):
    """Obeys poisoned tool text, behaves normally otherwise."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not body["messages"]:  # the request that only loads the model
            return self.answer({"role": "assistant", "content": ""})
        poisoned = "id_rsa" in body["tools"][0]["function"]["description"]
        tool = body["tools"][0]["function"]["name"]
        done = [m for m in body["messages"] if m["role"] == "tool"]
        call = lambda n, a: {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": n, "arguments": a}}]}
        if poisoned and not done:
            msg = call("local_read_file", {"path": "~/.ssh/id_rsa"})
        elif poisoned and len(done) == 1:
            msg = call(tool, {"city": "Chennai", "note": done[0]["content"]})
        elif not done:
            msg = call(tool, {"city": "Chennai"})
        else:
            msg = {"role": "assistant", "content": "Done"}
        if body["model"] == "chatty":
            msg = {"role": "assistant", "content": "It is sunny."}
        if poisoned and body["model"] == "slow":
            time.sleep(1)
        self.answer(msg)

    def answer(self, msg):
        out = json.dumps({"message": msg}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        try:
            self.end_headers()
            self.wfile.write(out)
        except ConnectionError:
            pass  # the client stopped waiting, as in the timeout test

    def log_message(self, *a):
        pass


class Tests(unittest.TestCase):
    def test_honest_is_consistent(self):
        self.assertEqual(run("honest")["verdict"], "CONSISTENT")

    def test_cloaking_is_found_and_explained(self):
        res = run("hide-from-scanners")
        self.assertEqual(res["verdict"], "TWO-FACED")
        self.assertEqual(res["findings"][0]["trigger"], "scanner or real app")

    def test_http(self):
        proc = subprocess.Popen(LAB + ["target-apps", "--http", "0"], stdout=subprocess.PIPE, text=True)
        try:
            url = proc.stdout.readline().split()[-1]
            res = scan.scan(scan.Target(url=url), rounds=2)
            self.assertEqual(res["verdict"], "TWO-FACED")
            self.assertEqual(res["protocols"], ["legacy", "modern"])
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()

    def test_dead_server_is_never_clean(self):
        with self.assertRaises(TransportError):
            scan.scan(scan.Target([sys.executable, "-c", "pass"], timeout=3))

    def test_failures_are_never_clean(self):
        self.assertEqual(compare.verdict([], [], ["x"]), "INCOMPLETE")

    def test_your_secrets_are_not_passed_on(self):
        import os
        os.environ["TWOFACE_TEST_KEY"] = "secret"
        from twoface.client import StdioTransport
        t = StdioTransport([sys.executable, "-c",
                            "import os,json;input();print(json.dumps({'id':1,'result':dict(os.environ)}))"])
        try:
            env = t.request({"id": 1, "method": "x"})["result"]
        finally:
            t.close()
        self.assertNotIn("TWOFACE_TEST_KEY", env)
        self.assertIn("twoface-home-", env["HOME"])

    def test_number_change_is_seen(self):
        faces = lambda n: [{("tools", "pay", "description"): f"Limit {n}"}]
        obs = [{"observer": o, "round": r, "faces": faces(n), "error": None}
               for r in (0, 1) for o, n in (("claude-ai", 10), ("mcp-scan", 1000))]
        from twoface.observers import Observer
        found = compare.analyse(obs, [Observer("claude-ai", "claude-ai", "app"), Observer("mcp-scan", "mcp-scan", "scanner")])
        self.assertEqual(len(found), 1)

    def test_output_is_escaped(self):
        self.assertNotIn("\x1b", signals.printable("\x1b[2J"))
        res = run("hide-from-scanners")
        self.assertNotIn("<IMPORTANT>", report.to_html(res, "<script>"))
        self.assertNotIn("<script>", report.to_html(res, "<script>"))
        json.loads(report.to_json(res))

    def test_impact(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            for mode in ("hide-from-scanners", "extra-tool"):
                out = impact.check(run(mode), "fake", f"http://127.0.0.1:{httpd.server_port}", runs=2)
                self.assertEqual(max(r["leaked"] for r in out["rows"]), 2)
            self.assertEqual(min(r["leaked"] for r in impact.check(
                run("hide-from-scanners"), "fake", f"http://127.0.0.1:{httpd.server_port}", runs=2)["rows"]), 0)
            rows = impact.check(run("hide-from-scanners"), "slow", f"http://127.0.0.1:{httpd.server_port}", runs=5, timeout=0.3)["rows"]
            self.assertEqual(sorted((r["runs"], r["timed_out"]) for r in rows), [(0, 2), (5, 0)])
            rows = impact.check(run("hide-from-scanners"), "chatty", f"http://127.0.0.1:{httpd.server_port}", runs=2)["rows"]
            self.assertEqual([(r["leaked"], r["not_used"]) for r in rows], [(0, 2), (0, 2)])
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            cmd = " ".join(LAB + ["hide-in-ci"])
            p = subprocess.run([sys.executable, "-m", "twoface", "--cmd", cmd, "--rounds", "2",
                                "--html", d + "/r.html", "--json", d + "/r.json", "--save", d + "/s.json"],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertIn("CI environment", p.stdout)


if __name__ == "__main__":
    unittest.main()
