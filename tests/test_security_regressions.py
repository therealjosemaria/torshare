"""Security regression tests for torshare.py (synthetic fixtures only).

These tests REQUIRE the safe behaviour. They fail against the original source
(backed up in ~/torshare-backups) and pass against the fixed one.

They use a fake local SOCKS5 server in place of Tor, so they verify routing
decisions (which proxy, which hostname), not anonymity or real Tor behaviour.
Nothing here touches ~/.torshare, a real share, or any Tor identity.

Run:  .venv/bin/python -m unittest discover -s tests -v
Override the module under test: TORSHARE_SOURCE=/path/to/torshare.py
"""
import hashlib
import importlib.util
import json
import os
import socket
import socketserver
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(os.environ.get("TORSHARE_SOURCE", Path(__file__).resolve().parent.parent / "torshare.py"))
spec = importlib.util.spec_from_file_location("torshare_under_test", SOURCE)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

ONION_A = "a" * 56 + ".onion"
ONION_B = "b" * 56 + ".onion"
ONION_C = "c" * 56 + ".onion"
PAYLOAD = bytes(range(256)) * 1024  # 256 KiB, synthetic
OUTSIDE_MARKER = b"synthetic outside-share marker"
PROXY_ENV = ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeSocks(socketserver.ThreadingTCPServer):
    """Minimal SOCKS5 (no auth, CONNECT, domain names). Records requested hosts
    and relays every connection to one local target instead of real Tor."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, target_port):
        super().__init__(("127.0.0.1", 0), FakeSocksHandler)
        self.target_port = target_port
        self.requested_hosts = []

    @property
    def port(self):
        return self.server_address[1]


class FakeSocksHandler(socketserver.BaseRequestHandler):
    def _read(self, n):
        buf = b""
        while len(buf) < n:
            part = self.request.recv(n - len(buf))
            if not part:
                raise ConnectionError
            buf += part
        return buf

    def handle(self):
        try:
            _, nmethods = self._read(2)
            self._read(nmethods)
            self.request.sendall(b"\x05\x00")
            _, _, _, atyp = self._read(4)
            if atyp == 3:
                host = self._read(self._read(1)[0]).decode()
            elif atyp == 1:
                host = socket.inet_ntoa(self._read(4))
            else:
                host = "ipv6"
            self._read(2)
            self.server.requested_hosts.append(host)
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
        done.wait(30)
        upstream.close()


class Listener:
    """Counts inbound TCP connections: stands in for a rogue env proxy / direct target."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.connections = 0
        self._stop = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
                self.connections += 1
                conn.close()
            except OSError:
                pass

    def close(self):
        self._stop = True
        self.thread.join(2)
        self.sock.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="torshare-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.share = self.root / "shared"
        self.share.mkdir()
        self.outside = self.root / "outside.txt"
        self.outside.write_bytes(OUTSIDE_MARKER)
        (self.share / "sample.bin").write_bytes(PAYLOAD)
        (self.share / ".hidden").write_text("hidden synthetic data")
        app.state.update(share=self.share, me=ONION_A, peers={ONION_B}, hashes={})

    def start_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()

        def stop():
            server.shutdown()
            t.join(5)
            server.server_close()

        self.addCleanup(stop)
        return server

    def fetch(self, server, path, headers=None):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", headers=headers or {})
        with opener.open(req, timeout=10) as r:
            return r.status, r.read()

    def names(self):
        return [f["name"] for f in app.list_shared()]


class ShareConfinement(Base):
    def test_symlink_to_outside_file_not_listed_or_served(self):
        (self.share / "linked.txt").symlink_to(self.outside)
        server = self.start_server()
        self.assertNotIn("linked.txt", self.names())
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.fetch(server, "/file/linked.txt")
        self.assertEqual(c.exception.code, 404)

    def test_symlink_to_outside_directory_not_exposed(self):
        d = self.root / "outdir"
        d.mkdir()
        (d / "secret.txt").write_bytes(OUTSIDE_MARKER)
        (self.share / "linkdir").symlink_to(d)
        server = self.start_server()
        self.assertNotIn("linkdir", self.names())
        for p in ("/file/linkdir/secret.txt", "/file/linkdir%2Fsecret.txt", "/file/linkdir"):
            with self.assertRaises(urllib.error.HTTPError) as c:
                self.fetch(server, p)
            self.assertEqual(c.exception.code, 404, p)

    def test_symlink_to_file_inside_share_not_served(self):
        # Conservative: any symlink is refused, even one that stays inside the share.
        (self.share / "alias.bin").symlink_to(self.share / "sample.bin")
        self.assertNotIn("alias.bin", self.names())

    def test_file_swapped_for_symlink_after_listing(self):
        server = self.start_server()
        (self.share / "swap.txt").write_bytes(b"benign")
        self.assertIn("swap.txt", self.names())  # listed while still a regular file
        (self.share / "swap.txt").unlink()
        (self.share / "swap.txt").symlink_to(self.outside)  # swapped before open
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.fetch(server, "/file/swap.txt")
        self.assertEqual(c.exception.code, 404)

    def test_non_regular_file_not_served(self):
        fifo = self.share / "pipe"
        os.mkfifo(fifo)
        self.assertNotIn("pipe", self.names())  # must return promptly, not hang
        self.assertIsNone(app.open_shared("pipe"))
        (self.share / "subdir").mkdir()
        self.assertNotIn("subdir", self.names())

    def test_hidden_and_traversal_blocked(self):
        server = self.start_server()
        paths = [
            "/file/.hidden",
            "/file/../outside.txt",
            "/file/%2E%2E%2Foutside.txt",
            "/file/..%2foutside.txt",
            "/file/%2e%2e/outside.txt",
            "/file/..%5coutside.txt",
            "/file/sample.bin%00",
            "/file/" + str(self.outside).replace("/", "%2F"),
            "/file/",
        ]
        for p in paths:
            with self.assertRaises(urllib.error.HTTPError, msg=p) as c:
                self.fetch(server, p)
            self.assertIn(c.exception.code, (400, 404), p)
        self.assertNotIn(".hidden", self.names())


class NormalTransfers(Base):
    def test_list_has_correct_checksum_and_size(self):
        server = self.start_server()
        _, body = self.fetch(server, "/list")
        entry = next(f for f in json.loads(body) if f["name"] == "sample.bin")
        self.assertEqual(entry["size"], len(PAYLOAD))
        self.assertEqual(entry["sha256"], hashlib.sha256(PAYLOAD).hexdigest())

    def test_full_and_ranged_download(self):
        server = self.start_server()
        status, body = self.fetch(server, "/file/sample.bin")
        self.assertEqual((status, body), (200, PAYLOAD))
        status, tail = self.fetch(server, "/file/sample.bin", {"Range": "bytes=12345-"})
        self.assertEqual(status, 206)
        self.assertEqual(tail, PAYLOAD[12345:])
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.fetch(server, "/file/sample.bin", {"Range": f"bytes={len(PAYLOAD)}-"})
        self.assertEqual(c.exception.code, 416)

    def test_filename_with_spaces_and_unicode(self):
        server = self.start_server()
        (self.share / "my file é.txt").write_bytes(b"x")
        status, body = self.fetch(server, "/file/my%20file%20%C3%A9.txt")
        self.assertEqual((status, body), (200, b"x"))

    def test_empty_file(self):
        server = self.start_server()
        (self.share / "empty.txt").write_bytes(b"")
        self.assertEqual(self.fetch(server, "/file/empty.txt"), (200, b""))

    def test_hash_cache_refreshes_after_change(self):
        first = {f["name"]: f for f in app.list_shared()}["sample.bin"]["sha256"]
        (self.share / "sample.bin").write_bytes(PAYLOAD + b"more")
        second = {f["name"]: f for f in app.list_shared()}["sample.bin"]["sha256"]
        self.assertNotEqual(first, second)
        self.assertEqual(second, hashlib.sha256(PAYLOAD + b"more").hexdigest())


class TorRouting(Base):
    def setUp(self):
        super().setUp()
        self.server = self.start_server()
        self.socks = FakeSocks(self.server.server_port)
        t = threading.Thread(target=self.socks.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (self.socks.shutdown(), self.socks.server_close(), t.join(5)))
        self.rogue = Listener()
        self.addCleanup(self.rogue.close)
        env = {k: f"http://127.0.0.1:{self.rogue.port}" for k in PROXY_ENV}
        env.update(NO_PROXY="", no_proxy="")
        p = patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.home = self.root / "home"
        for p in (patch.object(app, "HOME", self.home), patch.object(app, "SOCKS_PORT", self.socks.port)):
            p.start()
            self.addCleanup(p.stop)

    def test_session_ignores_environment_proxies(self):
        s = app.session()
        settings = s.merge_environment_settings(f"http://{ONION_B}/list", {}, False, None, None)
        for scheme in ("http", "https"):
            self.assertEqual(settings["proxies"].get(scheme), f"socks5h://127.0.0.1:{self.socks.port}")
        self.assertFalse(s.trust_env)
        s.close()

    def test_request_goes_through_socks_with_remote_dns_and_not_env_proxy(self):
        r = app.get(ONION_B, "/list")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.socks.requested_hosts, [ONION_B])  # hostname sent to proxy (socks5h)
        self.assertEqual(self.rogue.connections, 0)

    def test_tor_failure_does_not_fall_back_to_direct(self):
        dead = free_port()
        attempts, lookups = [], []
        real_connect = socket.socket.connect
        real_gai = socket.getaddrinfo

        def spy_connect(sock, addr, *a, **k):
            attempts.append(addr)
            return real_connect(sock, addr, *a, **k)

        def spy_gai(host, *a, **k):
            lookups.append(host)
            return real_gai(host, *a, **k)

        with patch.object(app, "SOCKS_PORT", dead), \
                patch.object(socket.socket, "connect", spy_connect), \
                patch.object(socket, "getaddrinfo", spy_gai):
            with self.assertRaises(Exception):
                app.get(ONION_B, "/list", timeout=5)
            with self.assertRaises(Exception):
                app.download(ONION_B, "sample.bin")
        self.assertTrue(attempts, "expected an attempt on the Tor SOCKS port")
        self.assertEqual({a for a in attempts}, {("127.0.0.1", dead)})
        self.assertFalse([h for h in lookups if str(h).endswith(".onion")], "onion name resolved locally")
        self.assertEqual(self.rogue.connections, 0)
        self.assertEqual(self.socks.requested_hosts, [])
        self.assertFalse((self.home / "downloads" / "sample.bin").exists())

    def test_redirects_are_not_followed(self):
        class Redirect(BaseHTTPRequestHandler):
            def do_GET(h):
                h.send_response(302)
                h.send_header("Location", f"http://{ONION_C}/x")
                h.send_header("Content-Length", "0")
                h.end_headers()

            def log_message(h, *a):
                pass

        redirector = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        t = threading.Thread(target=redirector.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (redirector.shutdown(), redirector.server_close(), t.join(5)))
        self.socks.target_port = redirector.server_port
        r = app.get(ONION_B, "/list")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.socks.requested_hosts, [ONION_B])  # ONION_C never contacted
        self.assertEqual(self.rogue.connections, 0)

    def test_invalid_destinations_rejected_before_any_connection(self):
        attempts = []
        real_connect = socket.socket.connect
        with patch.object(socket.socket, "connect", lambda s, a, *x, **k: (attempts.append(a), real_connect(s, a, *x, **k))[1]):
            for bad in ("127.0.0.1", "example.com", f"user@{ONION_B}", ONION_B + ":8080",
                        ONION_B + "/x", "short.onion", ONION_B.upper() + "x"):
                with self.assertRaises(ValueError, msg=bad):
                    app.get(bad, "/list")
            with self.assertRaises(ValueError):
                app.get(ONION_B, "@evil.example/")
        self.assertEqual(attempts, [])

    def test_caller_cannot_override_proxies(self):
        direct = Listener()
        self.addCleanup(direct.close)
        r = app.get(ONION_B, "/list", proxies={"http": f"http://127.0.0.1:{direct.port}"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(direct.connections, 0)

    def test_download_via_socks_verifies_checksum(self):
        app.download(ONION_B, "sample.bin")
        self.assertEqual((self.home / "downloads" / "sample.bin").read_bytes(), PAYLOAD)
        self.assertFalse((self.home / "downloads" / "sample.bin.part").exists())
        self.assertEqual(self.socks.requested_hosts and set(self.socks.requested_hosts), {ONION_B})
        self.assertEqual(self.rogue.connections, 0)

    def test_download_resumes_from_partial(self):
        d = self.home / "downloads"
        d.mkdir(parents=True)
        (d / "sample.bin.part").write_bytes(PAYLOAD[:50000])
        app.download(ONION_B, "sample.bin")
        self.assertEqual((d / "sample.bin").read_bytes(), PAYLOAD)

    def test_download_discards_corrupt_partial(self):
        d = self.home / "downloads"
        d.mkdir(parents=True)
        (d / "sample.bin.part").write_bytes(b"\xff" * 50000)  # wrong prefix: checksum must catch it
        app.download(ONION_B, "sample.bin")
        self.assertFalse((d / "sample.bin").exists())
        self.assertFalse((d / "sample.bin.part").exists())

    def test_download_refuses_unsafe_names(self):
        for bad in ("../x", "..", "a/b", ".hidden", ""):
            app.download(ONION_B, bad)
        self.assertEqual(self.socks.requested_hosts, [])
        self.assertFalse((self.home / "x").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
