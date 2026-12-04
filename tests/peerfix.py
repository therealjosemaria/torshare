"""Test fixtures shared by the range and parallel-download tests (synthetic data only).

ScriptedPeer   a tiny HTTP/1.1 peer whose /file behaviour tests can override, so
               malformed, changing, truncated or corrupt responses can be simulated.
AuthSocks      fake SOCKS5 that records (hostname, username) of every CONNECT and
               relays to one local port, standing in for Tor.
"""
import hashlib
import json
import re
import socket
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def make_payload(size, seed=7):
    """Deterministic, non-repeating-looking bytes so misplaced chunks are detected."""
    out, block = bytearray(), seed.to_bytes(4, "big")
    while len(out) < size:
        block = hashlib.sha256(block).digest()
        out += block
    return bytes(out[:size])


class ScriptedPeer:
    def __init__(self, payload, name="sample.bin", behavior=None, meta=None):
        self.payload, self.name = payload, name
        self.meta = meta or {"name": name, "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        self.behavior = behavior or self.honest
        self.log = []  # (path, Range header, attempt number for that range)
        self.lock = threading.Lock()
        self.attempts = {}
        self.close_after_list = False  # end the connection after /list, so later requests need a new circuit
        peer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/list":
                    body = json.dumps([peer.meta]).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    if peer.close_after_list:
                        self.send_header("Connection", "close")
                        self.close_connection = True
                    self.end_headers()
                    self.wfile.write(body)
                    with peer.lock:
                        peer.log.append(("/list", None, 1))
                    return
                rng = self.headers.get("Range")
                with peer.lock:
                    n = peer.attempts[rng] = peer.attempts.get(rng, 0) + 1
                    peer.log.append((self.path, rng, n))
                peer.behavior(peer, self, rng, n)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server.server_port

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)

    def file_requests(self):
        return [e for e in self.log if e[0].startswith("/file/")]

    # -- helpers for behaviours
    @staticmethod
    def parse(rng, size):
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", rng or "")
        if not m:
            return None
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else size - 1
        return a, min(b, size - 1)

    @staticmethod
    def send(handler, status, body, headers=(), declared=None):
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body) if declared is None else declared))
        for k, v in headers:
            handler.send_header(k, v)
        handler.end_headers()
        handler.wfile.write(body)
        handler.wfile.flush()

    @staticmethod
    def honest(peer, h, rng, n, payload=None, etag='"v1"'):
        payload = peer.payload if payload is None else payload
        size = len(payload)
        span = peer.parse(rng, size)
        if span is None:
            return peer.send(h, 200, payload, [("ETag", etag)])
        a, b = span
        peer.send(h, 206, payload[a:b + 1], [("Content-Range", f"bytes {a}-{b}/{size}"), ("ETag", etag)])


class AuthSocks(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, target_port):
        super().__init__(("127.0.0.1", 0), _AuthSocksHandler)
        self.target_port = target_port
        self.connects = []  # (host, username or None)
        self.refuse = set()  # SOCKS usernames (None = no auth) whose CONNECTs fail, like a broken Tor circuit
        self.allow_first = 0  # the first N CONNECTs are always allowed (e.g. the /list request)
        self.silent = set()  # usernames whose CONNECT never gets a SOCKS reply (Tor stuck building a circuit)
        self.delay = {}  # username -> seconds before the SOCKS reply (slow but valid)
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server_address[1]

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()  # releases connections held silent
        self.shutdown()
        self.server_close()
        self.thread.join(5)

    def users(self):
        return [u for _, u in self.connects]


class _AuthSocksHandler(socketserver.BaseRequestHandler):
    def _read(self, n):
        buf = b""
        while len(buf) < n:
            part = self.request.recv(n - len(buf))
            if not part:
                raise ConnectionError
            buf += part
        return buf

    def handle(self):
        user = None
        try:
            _, n = self._read(2)
            methods = self._read(n)
            if 2 in methods:
                self.request.sendall(b"\x05\x02")
                self._read(1)
                user = self._read(self._read(1)[0]).decode()
                self._read(self._read(1)[0])
                self.request.sendall(b"\x01\x00")
            else:
                self.request.sendall(b"\x05\x00")
            _, _, _, atyp = self._read(4)
            host = self._read(self._read(1)[0]).decode() if atyp == 3 else ""
            self._read(2)
            with self.server.lock:
                self.server.connects.append((host, user))
                past_first = len(self.server.connects) > self.server.allow_first
                refused = user in self.server.refuse and past_first
                silent = user in self.server.silent and past_first
                delay = self.server.delay.get(user, 0) if past_first else 0
            if silent:  # hold the connection open with no reply until the client gives up or the test ends
                self.request.settimeout(0.1)
                while not self.server.stop_event.is_set():
                    try:
                        if not self.request.recv(1):
                            return
                    except socket.timeout:
                        continue
                    except OSError:
                        return
                return
            if delay and self.server.stop_event.wait(delay):
                return
            if refused:
                self.request.sendall(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")  # SOCKS5: connection refused
                return
            upstream = socket.create_connection(("127.0.0.1", self.server.target_port), timeout=10)
            self.request.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        except Exception:
            return
        done = threading.Event()

        def pump(src, dst):
            try:
                while data := src.recv(65536):
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                done.set()

        threading.Thread(target=pump, args=(upstream, self.request), daemon=True).start()
        threading.Thread(target=pump, args=(self.request, upstream), daemon=True).start()
        done.wait(120)
        upstream.close()
