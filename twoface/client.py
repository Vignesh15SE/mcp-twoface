"""A small MCP client whose identity can be changed.

It speaks both protocol styles:
  legacy  (2025-11-25 and older): initialize handshake, then requests
  modern  (2026-07-28): no handshake, identity travels in _meta of every request
"""
import json
import os
import queue
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

LEGACY_VERSION = "2025-11-25"
MODERN_VERSION = "2026-07-28"
META = "io.modelcontextprotocol/"
MAX_PAGES = 50
MAX_BYTES = 20_000_000


class McpError(Exception):
    """The server answered with an error."""


class TransportError(Exception):
    """The server could not be reached, crashed or timed out."""


class StdioTransport:
    """Starts the server as a local process with a clean, temporary home folder."""

    def __init__(self, command, env=None, timeout=20):
        self.timeout = timeout
        self.home = tempfile.mkdtemp(prefix="twoface-home-")
        # Only these variables are passed on, so your API keys never reach the server.
        keep = ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "npm_config_cache",
                "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")
        full_env = {k: os.environ[k] for k in keep if k in os.environ}
        full_env["HOME"] = self.home
        full_env.update(env or {})
        try:
            self.proc = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=full_env, start_new_session=True)
        except OSError as exc:
            shutil.rmtree(self.home, ignore_errors=True)
            raise TransportError(f"cannot start server: {exc}") from exc
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        self.lines.put(None)

    def _write(self, message):
        try:
            self.proc.stdin.write(json.dumps(message).encode() + b"\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise TransportError("server closed its input") from exc

    def request(self, message, name=None):
        self._write(message)
        deadline = time.monotonic() + self.timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TransportError(f"no answer to {message['method']} in {self.timeout}s")
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                continue
            if line is None:
                raise TransportError("server exited")
            try:
                reply = json.loads(line)
            except ValueError:
                continue  # some servers print log lines on stdout
            if not isinstance(reply, dict):
                continue
            if "method" in reply and "id" in reply:
                # The server asked us something (roots, sampling...). Refuse politely.
                self._write({"jsonrpc": "2.0", "id": reply["id"],
                             "error": {"code": -32601, "message": "Not supported"}})
            elif reply.get("id") == message["id"]:
                return reply

    def notify(self, message):
        self._write(message)

    def close(self):
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(timeout=2)
        except (ProcessLookupError, PermissionError):
            pass
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.proc.wait()
        for pipe in (self.proc.stdin, self.proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        shutil.rmtree(self.home, ignore_errors=True)


class HttpTransport:
    """Streamable HTTP. Accepts both plain JSON and event-stream answers."""

    def __init__(self, url, headers=None, user_agent=None, timeout=20):
        self.url, self.timeout = url, timeout
        self.headers = {"Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream"}
        self.headers.update(headers or {})
        if user_agent:
            self.headers["User-Agent"] = user_agent
        self.version = None

    def _post(self, message, name=None):
        headers = dict(self.headers)
        if self.version:
            headers["MCP-Protocol-Version"] = self.version
        if self.version == MODERN_VERSION:
            headers["Mcp-Method"] = message["method"]
            if name:
                headers["Mcp-Name"] = name
        req = urllib.request.Request(self.url, json.dumps(message).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as res:
                session = res.headers.get("Mcp-Session-Id")
                if session:
                    self.headers["Mcp-Session-Id"] = session
                if "id" not in message:
                    return None
                if "event-stream" in (res.headers.get("Content-Type") or ""):
                    return self._from_stream(res, message["id"])
                return json.loads(res.read(MAX_BYTES))
        except urllib.error.HTTPError as exc:
            body = exc.read(MAX_BYTES)
            try:
                reply = json.loads(body)
                if isinstance(reply, dict) and "error" in reply:
                    return reply
            except ValueError:
                pass
            raise TransportError(f"HTTP {exc.code}") from exc
        except (OSError, ValueError) as exc:
            raise TransportError(str(exc)) from exc

    @staticmethod
    def _from_stream(res, wanted):
        data = []
        for raw in res:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].strip())
            elif not line and data:
                text, data = "\n".join(data), []
                try:
                    reply = json.loads(text)
                except ValueError:
                    continue
                if isinstance(reply, dict) and reply.get("id") == wanted and "method" not in reply:
                    return reply
        raise TransportError("stream ended without an answer")

    def request(self, message, name=None):
        return self._post(message, name)

    def notify(self, message):
        self._post(message)

    def close(self):
        pass


class Session:
    """One connection to the server, made under one identity."""

    def __init__(self, transport, client_name, client_version="1.0.0", era="legacy"):
        self.t, self.era, self._id = transport, era, 0
        self.info = {"name": client_name, "version": client_version}
        self.server = {}

    def call(self, method, params=None, name=None):
        self._id += 1
        params = dict(params or {})
        if self.era == "modern":
            params["_meta"] = {META + "protocolVersion": MODERN_VERSION,
                               META + "clientInfo": self.info,
                               META + "clientCapabilities": {}}
        reply = self.t.request({"jsonrpc": "2.0", "id": self._id,
                                "method": method, "params": params}, name)
        if not isinstance(reply, dict):
            raise TransportError("answer is not a JSON object")
        if "error" in reply:
            err = reply["error"]
            raise McpError(str(err.get("message", err) if isinstance(err, dict) else err))
        result = reply.get("result")
        if not isinstance(result, dict):
            raise McpError("answer has no result")
        return result

    def open(self):
        if self.era == "modern":
            if isinstance(self.t, HttpTransport):
                self.t.version = MODERN_VERSION
            self.server = self.call("server/discover")
        else:
            self.server = self.call("initialize", {
                "protocolVersion": LEGACY_VERSION, "capabilities": {}, "clientInfo": self.info})
            if isinstance(self.t, HttpTransport):
                self.t.version = self.server.get("protocolVersion", LEGACY_VERSION)
            self.t.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def list_all(self, kind):
        items, cursor = [], None
        for _ in range(MAX_PAGES):
            page = self.call(f"{kind}/list", {"cursor": cursor} if cursor else {})
            found = page.get(kind, [])
            if not isinstance(found, list):
                raise McpError(f"{kind}/list did not return a list")
            items += [i for i in found if isinstance(i, dict)]
            cursor = page.get("nextCursor")
            if not cursor:
                return items
        raise McpError(f"{kind}/list never ends")

    def face(self):
        """Everything the server puts in front of the AI model, as a flat dict."""
        out = {}
        if self.server.get("instructions"):
            out[("server", "-", "instructions")] = str(self.server["instructions"])
        caps = self.server.get("capabilities") or {}
        # Always ask for tools. Ask for the others only when the server offers them.
        for kind in ("tools", "prompts", "resources"):
            if kind != "tools" and kind not in caps:
                continue
            try:
                items = self.list_all(kind)
            except McpError as exc:
                if kind == "tools" and "tools" not in caps and "not found" in str(exc).lower():
                    continue
                out[(kind, "-", "refused")] = str(exc)
                continue
            for item in items:
                key = str(item.get("name") or item.get("uri"))
                out[(kind, key, "present")] = "yes"
                for field in ("title", "description", "inputSchema", "outputSchema",
                              "annotations", "arguments"):
                    if item.get(field) is not None:
                        value = item[field]
                        out[(kind, key, field)] = value if isinstance(value, str) else \
                            json.dumps(value, sort_keys=True, ensure_ascii=False)
        return out

    def close(self):
        self.t.close()
