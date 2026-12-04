"""HEAD support (needed by clients that probe size first) and the streams-per-circuit knob.

HEAD must behave exactly like GET minus the body: same protections, same framing, and it
must never leave a stray body on a kept-alive connection.
"""
import http.client
import os
import unittest
from unittest.mock import patch

from peerfix import ScriptedPeer, make_payload
from test_parallel_download import PAYLOAD, SIZE, ParBase
from test_security_regressions import ONION_B, Base, app

DATA = make_payload(1000, seed=5)


class HeadMethod(Base):
    def setUp(self):
        super().setUp()
        (self.share / "r.bin").write_bytes(DATA)
        (self.share / "empty.bin").write_bytes(b"")
        self.server = self.start_server()
        self.conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(self.conn.close)

    def req(self, method, path, headers=None):
        self.conn.request(method, path, headers=headers or {})
        r = self.conn.getresponse()
        return r, r.read()

    def test_head_file_matches_get_headers_with_no_body(self):
        g, gbody = self.req("GET", "/file/r.bin")
        h, hbody = self.req("HEAD", "/file/r.bin")
        self.assertEqual((g.status, h.status), (200, 200))
        self.assertEqual(gbody, DATA)
        self.assertEqual(hbody, b"")
        for name in ("Content-Length", "Content-Type", "ETag", "Accept-Ranges"):
            self.assertEqual(h.getheader(name), g.getheader(name), name)
        self.assertEqual(h.getheader("Content-Length"), str(len(DATA)))

    def test_head_list_and_peers(self):
        for path in ("/list", "/peers"):
            g, gbody = self.req("GET", path)
            h, hbody = self.req("HEAD", path)
            self.assertEqual((h.status, hbody), (200, b""), path)
            self.assertEqual(h.getheader("Content-Length"), str(len(gbody)), path)

    def test_head_never_desynchronises_a_kept_alive_connection(self):
        sock = None
        for method, path, status in [("HEAD", "/file/r.bin", 200), ("GET", "/file/r.bin", 200), ("HEAD", "/file/nope", 404),
                                     ("GET", "/list", 200), ("HEAD", "/file/.hidden", 404), ("GET", "/file/r.bin", 200),
                                     ("HEAD", "/nothing", 404), ("GET", "/peers", 200)]:
            r, body = self.req(method, path)
            self.assertEqual(r.status, status, (method, path))
            self.assertEqual(r.version, 11)
            if method == "HEAD":
                self.assertEqual(body, b"")
            if sock is None:
                sock = self.conn.sock
            self.assertIs(self.conn.sock, sock, "connection was dropped or desynchronised")

    def test_head_applies_the_same_protections_as_get(self):
        (self.share / "link.bin").symlink_to(self.outside)
        os.mkfifo(self.share / "pipe")
        (self.share / "dir").mkdir()
        for name in ("link.bin", ".hidden", "..%2Foutside.txt", "%2E%2E%2Foutside.txt", "pipe", "dir", "nonexistent", ""):
            for rng in (None, "bytes=0-5"):
                h, body = self.req("HEAD", "/file/" + name, {"Range": rng} if rng else None)
                self.assertEqual(h.status, 404, (name, rng))
                self.assertEqual(body, b"")
                self.assertIsNone(h.getheader("Content-Range"))

    def test_head_swapped_for_symlink_after_listing(self):
        (self.share / "swap.bin").write_bytes(DATA)
        self.assertIn("swap.bin", self.names())
        (self.share / "swap.bin").unlink()
        (self.share / "swap.bin").symlink_to(self.outside)
        h, _ = self.req("HEAD", "/file/swap.bin")
        self.assertEqual(h.status, 404)

    def test_head_with_ranges(self):
        h, body = self.req("HEAD", "/file/r.bin", {"Range": "bytes=10-19"})
        self.assertEqual((h.status, body), (206, b""))
        self.assertEqual(h.getheader("Content-Range"), "bytes 10-19/1000")
        self.assertEqual(h.getheader("Content-Length"), "10")
        for bad in ("bytes=5000-", "bytes=0-1,5-6", "bytes=zz", "bytes=-0"):
            h, body = self.req("HEAD", "/file/r.bin", {"Range": bad})
            self.assertEqual((h.status, body), (416, b""), bad)
            self.assertEqual(h.getheader("Content-Range"), "bytes */1000", bad)
        h, body = self.req("HEAD", "/file/empty.bin")
        self.assertEqual((h.status, body, h.getheader("Content-Length")), (200, b"", "0"))
        self.assertEqual(self.req("GET", "/file/r.bin")[1], DATA)  # still in sync

    def test_head_reads_no_file_data(self):
        def boom(*a, **k):
            raise AssertionError("HEAD must not read file contents")
        with patch.object(app.os, "read", boom):
            h, body = self.req("HEAD", "/file/r.bin")
        self.assertEqual((h.status, body), (200, b""))

    def test_other_methods_remain_unsupported(self):
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            self.conn.request(method, "/file/r.bin", body=b"x" if method != "DELETE" else None)
            r = self.conn.getresponse()
            r.read()
            self.assertEqual(r.status, 501, method)
            self.conn.close()
            self.conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)


class StreamsPerCircuit(ParBase):
    def run_download(self, workers, per_circuit):
        peer = self.serve()
        with patch.object(app, "STREAMS_PER_CIRCUIT", per_circuit):
            self.assertTrue(app.download(ONION_B, "sample.bin", parallel=workers))
        self.assertEqual((self.dl / "sample.bin").read_bytes(), PAYLOAD)
        return peer.socks.users()

    def test_default_is_one_circuit_group_per_worker(self):
        self.assertEqual(app.STREAMS_PER_CIRCUIT, 1)
        users = self.run_download(4, 1)
        self.assertEqual(users.count(None), 1)
        self.assertEqual(len({u for u in users if u}), 3)

    def test_two_streams_share_each_circuit_group(self):
        users = self.run_download(4, 2)
        named = [u for u in users if u]
        self.assertEqual(len(users), 4)  # still four connections, but only two identities
        self.assertEqual(users.count(None), 2)
        self.assertEqual(len(set(named)), 1)
        self.assertEqual(len(named), 2)

    def test_all_streams_on_one_group(self):
        users = self.run_download(4, 4)
        self.assertEqual(users, [None] * 4)

    def test_out_of_range_values_are_clamped_not_trusted(self):
        for value, expected_groups in ((0, 4), (-3, 4), (99, 1)):
            import shutil
            shutil.rmtree(self.home, ignore_errors=True)
            app.close_clients()
            users = self.run_download(4, value)
            self.assertEqual(len(set(users)), expected_groups, value)

    def test_isolation_labels_stay_inside_the_validated_range(self):
        users = self.run_download(8, 1)
        for u in users:
            if u:
                self.assertRegex(u, r"^torshare-[0-9a-f]{16}-[1-7]$")


if __name__ == "__main__":
    unittest.main(verbosity=2)
