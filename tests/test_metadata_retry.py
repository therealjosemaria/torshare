"""The file-list lookup before a download: at most one retry, only for transient Tor/SOCKS failures.

Found over real Tor: in 2 of 135 recent attempts TorShare's /list request failed in Tor (a SOCKS general failure after
29 s, and a connect timeout) and the download ended although the next attempt worked. A scripted SOCKS proxy stands in
for Tor and can fail, hold or pass each CONNECT. Clocks are scaled (timeouts of 0.5 s, retry delay 0.05 s).
Nothing is ever retried when the local Tor proxy is unreachable, and nothing the peer answered is retried.
"""
import contextlib
import io
import json
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from peerfix import ScriptedPeer
from test_parallel_download import PAYLOAD, ParBase
from test_security_regressions import ONION_B, app, free_port


class ScriptedSocks(socketserver.ThreadingTCPServer):
    """Fake SOCKS5: decide(n, user) per CONNECT -> 'ok' | 'silent' | ('fail', reply code)."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, target_port, decide):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.target_port, self.decide = target_port, decide
        self.connects, self.lock, self.stop_event = [], threading.Lock(), threading.Event()
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server_address[1]

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()
        self.shutdown()
        self.server_close()
        self.thread.join(5)


class _Handler(socketserver.BaseRequestHandler):
    def _read(self, n):
        buf = b""
        while len(buf) < n:
            part = self.request.recv(n - len(buf))
            if not part:
                raise ConnectionError
            buf += part
        return buf

    def handle(self):
        c, srv = self.request, self.server
        try:
            _, n = self._read(2)
            methods, user = self._read(n), None
            if 2 in methods:
                c.sendall(b"\x05\x02")
                self._read(1)
                user = self._read(self._read(1)[0]).decode()
                self._read(self._read(1)[0])
                c.sendall(b"\x01\x00")
            else:
                c.sendall(b"\x05\x00")
            _, _, _, atyp = self._read(4)
            host = self._read(self._read(1)[0]).decode() if atyp == 3 else ""
            self._read(2)
            with srv.lock:
                srv.connects.append((host, user))
                k = len(srv.connects)
            action = srv.decide(k, user)
            if action == "silent":
                srv.stop_event.wait(10)
                return
            if action != "ok":
                c.sendall(bytes([5, action[1], 0, 1, 0, 0, 0, 0, 0, 0]))
                return
            up = socket.create_connection(("127.0.0.1", srv.target_port), timeout=10)
            c.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        except Exception:
            return

        def pump(a, b):
            try:
                while True:
                    d = a.recv(65536)
                    if not d:
                        break
                    b.sendall(d)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        t = threading.Thread(target=pump, args=(up, c), daemon=True)
        t.start()
        pump(c, up)
        t.join(5)
        up.close()


class ListServer:
    """Answers /list with a fixed status and body; the first `hold` requests get no answer at all."""

    def __init__(self, body, status=200, hold=0):
        self.requests, self.release = 0, threading.Event()
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                me.requests += 1
                if me.requests <= hold:
                    me.release.wait(3)
                    self.close_connection = True
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


GOOD_LIST = json.dumps([{"name": "sample.bin", "size": 3, "sha256": "a" * 64}]).encode()


class MetaBase(ParBase):
    def setUp(self):
        super().setUp()
        for p in (patch.object(app, "META_TIMEOUT", 0.5), patch.object(app, "META_RETRY_DELAY", 0.05)):
            p.start()
            self.addCleanup(p.stop)

    def socks_to(self, port, decide):
        s = ScriptedSocks(port, decide).start()
        self.addCleanup(s.stop)
        p = patch.object(app, "SOCKS_PORT", s.port)
        p.start()
        self.addCleanup(p.stop)
        return s

    def peer(self, **kw):
        peer = ScriptedPeer(PAYLOAD, **kw).start()
        self.addCleanup(peer.stop)
        return peer

    def run_download(self, parallel=1):
        buf = io.StringIO()
        t0 = time.monotonic()
        with contextlib.redirect_stdout(buf):
            try:
                ok = app.download(ONION_B, "sample.bin", parallel=parallel)
                exc = None
            except Exception as e:  # download() lets network errors reach the prompt, which explains them
                ok, exc = False, e
        return ok, exc, buf.getvalue(), time.monotonic() - t0

    def lists(self, peer):
        return [e for e in peer.log if e[0] == "/list"]


class TransientThenSuccess(MetaBase):
    def test_one_socks_general_failure_then_success(self):
        peer = self.peer()
        socks = self.socks_to(peer.port, lambda k, u: ("fail", 1) if k == 1 else "ok")
        ok, exc, out, _ = self.run_download()
        self.assertTrue(ok, (exc, out))
        self.assertEqual(app.LAST_META_STATS["attempts"], 2)
        self.assertEqual(app.LAST_META_STATS["retried_after"], ["ConnectionError"])
        self.assertIn("trying once more", out)
        self.assertEqual(len(self.lists(peer)), 1)
        self.assert_downloaded()
        self.assertEqual(self.rogue.connections, 0)
        self.assertEqual({h for h, _ in socks.connects}, {ONION_B})

    def test_one_connect_timeout_then_success_with_parallel_download(self):
        peer = self.peer()
        self.socks_to(peer.port, lambda k, u: "silent" if k == 1 else "ok")
        ok, exc, out, elapsed = self.run_download(parallel=4)
        self.assertTrue(ok, (exc, out))
        self.assertEqual(app.LAST_META_STATS["attempts"], 2)
        self.assertEqual(app.LAST_META_STATS["retried_after"], ["ConnectTimeout"])
        self.assertLess(elapsed, 3)
        self.assert_downloaded()

    def test_list_read_timeouts_are_bounded_including_the_http_librarys_own_retry(self):
        ls = ListServer(GOOD_LIST, hold=2)
        self.addCleanup(ls.stop)
        self.socks_to(ls.server.server_port, lambda k, u: "ok")
        meta = app.fetch_meta(ONION_B, "sample.bin")
        self.assertEqual(meta["size"], 3)
        self.assertEqual(app.LAST_META_STATS["attempts"], 2)
        # first attempt = the request plus urllib3's single read retry (both held); second attempt answered
        self.assertEqual(ls.requests, 3)


class RepeatedOffline(MetaBase):
    def test_peer_offline_gives_up_after_two_attempts_every_time(self):
        peer = self.peer()
        socks = self.socks_to(peer.port, lambda k, u: ("fail", 1))
        for k in range(3):
            ok, exc, out, elapsed = self.run_download()
            self.assertFalse(ok)
            self.assertIsInstance(exc, app.requests.exceptions.ConnectionError)
            self.assertEqual(app.LAST_META_STATS["attempts"], 2)
            self.assertLess(elapsed, 2)
        self.assertEqual(len(socks.connects), 6, "exactly two CONNECTs per download")
        self.assertEqual(len(self.lists(peer)), 0)
        self.assertEqual(self.rogue.connections, 0)
        self.assert_not_published()

    def test_no_retry_once_the_window_has_passed(self):
        peer = self.peer()
        socks = self.socks_to(peer.port, lambda k, u: ("fail", 1))
        with patch.object(app, "META_RETRY_WINDOW", 0.0):
            ok, exc, out, _ = self.run_download()
        self.assertFalse(ok)
        self.assertEqual(app.LAST_META_STATS["attempts"], 1)
        self.assertEqual(len(socks.connects), 1)

    def test_dead_local_tor_proxy_is_not_retried_and_never_bypassed(self):
        dead = free_port()
        attempts = []
        real = socket.socket.connect

        def spy(sock, addr, *a, **k):
            attempts.append(addr)
            return real(sock, addr, *a, **k)

        with patch.object(app, "SOCKS_PORT", dead), patch.object(socket.socket, "connect", spy):
            ok, exc, out, _ = self.run_download(parallel=4)
        self.assertFalse(ok)
        self.assertIsNotNone(exc)
        self.assertEqual(app.LAST_META_STATS["attempts"], 1)
        self.assertEqual(attempts, [("127.0.0.1", dead)])
        self.assertEqual(self.rogue.connections, 0)
        self.assertNotIn("trying once more", out)


class AnswersAreNeverRetried(MetaBase):
    def test_malformed_json_is_not_retried(self):
        ls = ListServer(b"<html>not json</html>")
        self.addCleanup(ls.stop)
        self.socks_to(ls.server.server_port, lambda k, u: "ok")
        with self.assertRaises(app.requests.exceptions.JSONDecodeError):
            app.fetch_meta(ONION_B, "sample.bin")
        self.assertEqual((app.LAST_META_STATS["attempts"], ls.requests), (1, 1))

    def test_invalid_metadata_is_not_retried(self):
        peer = self.peer(meta={"name": "sample.bin", "size": -1, "sha256": "x"})
        self.socks_to(peer.port, lambda k, u: "ok")
        ok, exc, out, _ = self.run_download()
        self.assertFalse(ok)
        self.assertIn("invalid metadata", out)
        self.assertEqual(app.LAST_META_STATS["attempts"], 1)
        self.assertEqual(len(self.lists(peer)), 1)

    def test_http_refusal_is_not_retried(self):
        for status in (403, 401, 500):
            ls = ListServer(b"no", status=status)
            self.addCleanup(ls.stop)
            app.close_clients()
            self.socks_to(ls.server.server_port, lambda k, u: "ok")
            ok, exc, out, _ = self.run_download()
            self.assertFalse(ok)
            self.assertIn(f"HTTP {status}", out)
            self.assertEqual((app.LAST_META_STATS["attempts"], ls.requests), (1, 1))

    def test_defaults(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("ts_fresh_defaults", app.__file__)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual((m.META_TIMEOUT, m.META_ATTEMPTS, m.META_RETRY_WINDOW, m.META_RETRY_DELAY), (60, 2, 90.0, 2.0))
