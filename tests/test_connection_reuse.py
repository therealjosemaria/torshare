"""Stage A: HTTP/1.1 persistent connections (synthetic fixtures, fake SOCKS5 instead of Tor).

Reuse is proven by counting connections, not by looking at Session objects:
 - server side: connections accepted by the HTTP server;
 - client side: CONNECT requests that reach the (fake) SOCKS proxy.
"""
import http.client
import os
import socket
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock, patch

from test_security_regressions import (
    ONION_B, ONION_C, PAYLOAD, PROXY_ENV, FakeSocks, Listener, app, Base,
)


class CountingServer(ThreadingHTTPServer):
    accepted = 0

    def get_request(self):
        conn = super().get_request()
        type(self).accepted += 1
        return conn


class ReuseBase(Base):
    def setUp(self):
        super().setUp()
        CountingServer.accepted = 0
        self.server = CountingServer(("127.0.0.1", 0), app.Handler)
        t = threading.Thread(target=self.server.serve_forever, daemon=True)
        t.start()

        def stop():
            self.server.shutdown()
            t.join(5)
            self.server.server_close()

        self.addCleanup(stop)


class ServerFraming(ReuseBase):
    def request(self, conn, path, headers=None):
        conn.request("GET", path, headers=headers or {})
        r = conn.getresponse()
        return r, r.read()

    def test_many_requests_share_one_connection(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        for path, code in [("/list", 200), ("/file/sample.bin", 200), ("/file/nope", 404),
                           ("/peers", 200), ("/file/.hidden", 404), ("/nothing", 404)]:
            r, body = self.request(conn, path)
            self.assertEqual(r.version, 11, path)
            self.assertEqual(r.status, code, path)
            self.assertEqual(int(r.getheader("Content-Length")), len(body), path)
            self.assertNotEqual((r.getheader("Connection") or "").lower(), "close", path)
        sock = conn.sock
        r, body = self.request(conn, "/list")
        self.assertIs(conn.sock, sock)  # http.client did not have to reconnect
        conn.close()
        self.assertEqual(CountingServer.accepted, 1)

    def test_client_connection_close_is_honoured(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as s:
            s.sendall(b"GET /list HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
            data = b""
            while chunk := s.recv(65536):  # ends only because the server closed the socket
                data += chunk
        self.assertTrue(data.startswith(b"HTTP/1.1 200"))

    def test_announced_request_body_closes_connection(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as s:
            s.sendall(b"GET /list HTTP/1.1\r\nHost: x\r\nContent-Length: 5\r\n\r\nhello")
            data = b""
            while chunk := s.recv(65536):
                data += chunk  # recv returns b"" only if the server closed the connection
        self.assertTrue(data.startswith(b"HTTP/1.1 200"))
        self.assertEqual(data.count(b"HTTP/1.1"), 1, "body bytes must not be parsed as a second request")

    def test_pipelined_requests_answered_in_order(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as s:
            s.sendall(b"GET /peers HTTP/1.1\r\nHost: x\r\n\r\nGET /nothing HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
            data = b""
            while chunk := s.recv(65536):
                data += chunk
        first, second = data.find(b"HTTP/1.1 200"), data.find(b"HTTP/1.1 404")
        self.assertTrue(0 <= first < second)

    def test_idle_connection_is_dropped_after_timeout(self):
        with patch.object(app.Handler, "timeout", 0.4):
            conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            self.request(conn, "/list")
            time.sleep(1.0)
            with self.assertRaises((http.client.HTTPException, ConnectionError, OSError)):
                self.request(conn, "/list")
            conn.close()
            fresh = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            self.assertEqual(self.request(fresh, "/list")[0].status, 200)
            fresh.close()

    def test_truncated_file_closes_connection_instead_of_misframing(self):
        # The file shrinks after the size was read: fewer bytes than Content-Length
        # are available. The server must close rather than keep a poisoned stream.
        big = self.share / "shrink.bin"
        big.write_bytes(b"x" * 100000)
        real_open = app.open_shared

        def shrinking(name):
            res = real_open(name)
            if name == "shrink.bin":
                os.truncate(big, 10)
            return res

        with patch.object(app, "open_shared", shrinking):
            conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            conn.request("GET", "/file/shrink.bin")
            r = conn.getresponse()
            with self.assertRaises(http.client.IncompleteRead):
                r.read()
            conn.close()


class ClientReuse(ReuseBase):
    def setUp(self):
        super().setUp()
        self.socks = FakeSocks(self.server.server_port)
        t = threading.Thread(target=self.socks.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (self.socks.shutdown(), self.socks.server_close(), t.join(5)))
        self.rogue = Listener()
        self.addCleanup(self.rogue.close)
        env = {k: f"http://127.0.0.1:{self.rogue.port}" for k in PROXY_ENV}
        patches = [patch.dict(os.environ, env),
                   patch.object(app, "HOME", self.root / "home"),
                   patch.object(app, "SOCKS_PORT", self.socks.port)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        app.close_clients()
        self.addCleanup(app.close_clients)

    def test_list_and_file_in_one_download_use_one_tor_connection(self):
        app.download(ONION_B, "sample.bin")
        self.assertEqual((self.root / "home" / "downloads" / "sample.bin").read_bytes(), PAYLOAD)
        self.assertEqual(self.socks.requested_hosts, [ONION_B])  # a single CONNECT carried both requests
        self.assertEqual(CountingServer.accepted, 1)
        self.assertEqual(self.rogue.connections, 0)

    def test_repeated_requests_reuse_the_connection(self):
        for _ in range(4):
            self.assertEqual(app.get(ONION_B, "/list").status_code, 200)
        self.assertEqual(self.socks.requested_hosts, [ONION_B])

    def test_unconsumed_stream_is_released_with_close(self):
        r = app.get(ONION_B, "/file/sample.bin", stream=True)
        self.assertEqual(r.status_code, 200)
        r.close()  # abandon mid-body: that connection cannot be reused
        self.assertEqual(app.get(ONION_B, "/list").status_code, 200)
        self.assertEqual(len(self.socks.requested_hosts), 2)

    def test_fully_read_stream_returns_connection_to_pool(self):
        with app.get(ONION_B, "/file/sample.bin", stream=True) as r:
            self.assertEqual(len(r.content), len(PAYLOAD))
        app.get(ONION_B, "/list")
        self.assertEqual(len(self.socks.requested_hosts), 1)

    def test_server_closing_connection_triggers_transparent_reconnect(self):
        app.get(ONION_B, "/list", headers={"Connection": "close"})
        self.assertEqual(app.get(ONION_B, "/list").status_code, 200)
        self.assertEqual(len(self.socks.requested_hosts), 2)

    def test_sessions_are_scoped_per_peer(self):
        s_b = app._client(ONION_B)
        s_c = app._client(ONION_C)
        self.assertIsNot(s_b, s_c)
        self.assertIs(app._client(ONION_B), s_b)
        app.get(ONION_B, "/list")
        app.get(ONION_C, "/list")
        app.get(ONION_B, "/list")
        self.assertEqual(self.socks.requested_hosts, [ONION_B, ONION_C])  # distinct destinations, B reused

    def test_session_cache_is_bounded_and_evicted_sessions_closed(self):
        first = app._client(ONION_B)
        first.close = MagicMock(wraps=first.close)
        for i in range(app.MAX_CLIENTS + 2):
            app._client(f"{chr(ord('d') + i % 20)}{'a' * 55}.onion" if i < 20 else f"{'e' * 55}{i}.onion")
        self.assertLessEqual(len(app._clients), app.MAX_CLIENTS)
        first.close.assert_called()

    def test_cached_session_keeps_security_properties(self):
        s = app._client(ONION_B)
        self.assertFalse(s.trust_env)
        self.assertEqual(s.headers["Accept-Encoding"], "identity")
        for _ in range(2):
            r = app.get(ONION_B, "/list", proxies={"http": f"http://127.0.0.1:{self.rogue.port}"})
            self.assertEqual(r.status_code, 200)
        self.assertEqual(self.rogue.connections, 0)
        self.assertEqual(self.socks.requested_hosts, [ONION_B])

    def test_cache_does_not_cross_socks_ports(self):
        app.get(ONION_B, "/list")
        with patch.object(app, "SOCKS_PORT", 1):  # a different (dead) proxy must not reuse the live connection
            with self.assertRaises(Exception):
                app.get(ONION_B, "/list", timeout=3)
        self.assertEqual(len(self.socks.requested_hosts), 1)


class TorConfig(unittest.TestCase):
    def test_start_tor_requests_socks_auth_isolation(self):
        captured = {}

        def fake_launch(config, **kw):
            captured.update(config)
            return MagicMock()

        with patch.object(app.shutil, "which", return_value="/bin/tor"), \
                patch.object(app, "launch_tor_with_config", fake_launch), \
                patch.object(app, "Controller"), \
                patch.object(app, "HOME", __import__("pathlib").Path(__import__("tempfile").mkdtemp())):
            app.start_tor()
        self.assertIn("IsolateSOCKSAuth", captured["SocksPort"].split())


if __name__ == "__main__":
    unittest.main(verbosity=2)
