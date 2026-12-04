"""Stage B: byte-range semantics (synthetic fixtures).

Policy under test (see parse_range in torshare.py):
  * a single satisfiable `bytes` range -> 206 with the exact span, Content-Length and Content-Range;
  * `last` beyond EOF is clamped, an oversize suffix returns the whole file;
  * absent Range, or a unit other than `bytes`, -> 200 with the whole file (RFC 9110);
  * malformed, multiple, or unsatisfiable `bytes` ranges -> 416 with `Content-Range: bytes */size`
    and never any file bytes. An empty file satisfies no range.
"""
import http.client
import os
import re
import socket
import threading
import unittest
from unittest.mock import patch

from peerfix import AuthSocks, ScriptedPeer, make_payload
from test_security_regressions import ONION_B, Base, app

SIZE = 1000
DATA = make_payload(SIZE)


class RangeBase(Base):
    def setUp(self):
        super().setUp()
        (self.share / "r.bin").write_bytes(DATA)
        (self.share / "empty.bin").write_bytes(b"")
        (self.share / "one.bin").write_bytes(b"Z")
        self.server = self.start_server()

    def get(self, name, rng=None, conn=None, extra=None):
        own = conn is None
        conn = conn or http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        headers = dict(extra or {})
        if rng is not None:
            headers["Range"] = rng
        try:
            conn.request("GET", "/file/" + name, headers=headers)
            r = conn.getresponse()
            body = r.read()
            return r, body
        finally:
            if own:
                conn.close()

    def assert_span(self, name, rng, data, first, last, size):
        r, body = self.get(name, rng)
        self.assertEqual(r.status, 206, rng)
        self.assertEqual(r.getheader("Content-Range"), f"bytes {first}-{last}/{size}", rng)
        self.assertEqual(int(r.getheader("Content-Length")), last - first + 1, rng)
        self.assertEqual(body, data[first:last + 1], rng)

    def assert_unsatisfiable(self, name, rng, size):
        r, body = self.get(name, rng)
        self.assertEqual(r.status, 416, rng)
        self.assertEqual(r.getheader("Content-Range"), f"bytes */{size}", rng)
        self.assertEqual(int(r.getheader("Content-Length")), len(body), rng)
        self.assertNotIn(DATA[:16], body, rng)  # never file bytes


class SatisfiableRanges(RangeBase):
    def test_bounded_start_end(self):
        self.assert_span("r.bin", "bytes=0-0", DATA, 0, 0, SIZE)
        self.assert_span("r.bin", "bytes=10-19", DATA, 10, 19, SIZE)
        self.assert_span("r.bin", "bytes=999-999", DATA, 999, 999, SIZE)
        self.assert_span("r.bin", "bytes=0-999", DATA, 0, 999, SIZE)

    def test_open_ended(self):
        self.assert_span("r.bin", "bytes=990-", DATA, 990, 999, SIZE)
        self.assert_span("r.bin", "bytes=0-", DATA, 0, 999, SIZE)
        self.assert_span("r.bin", "bytes=999-", DATA, 999, 999, SIZE)

    def test_suffix(self):
        self.assert_span("r.bin", "bytes=-10", DATA, 990, 999, SIZE)
        self.assert_span("r.bin", "bytes=-1", DATA, 999, 999, SIZE)
        self.assert_span("r.bin", "bytes=-1000", DATA, 0, 999, SIZE)
        self.assert_span("r.bin", "bytes=-5000", DATA, 0, 999, SIZE)  # longer than the file: whole file

    def test_end_beyond_eof_is_clamped(self):
        self.assert_span("r.bin", "bytes=990-5000", DATA, 990, 999, SIZE)
        self.assert_span("r.bin", "bytes=0-999999999", DATA, 0, 999, SIZE)

    def test_unit_is_case_insensitive_and_spaces_tolerated(self):
        self.assert_span("r.bin", "Bytes=5-9", DATA, 5, 9, SIZE)
        self.assert_span("r.bin", "bytes= 5-9", DATA, 5, 9, SIZE)

    def test_one_byte_file(self):
        self.assert_span("one.bin", "bytes=0-0", b"Z", 0, 0, 1)
        self.assert_span("one.bin", "bytes=-1", b"Z", 0, 0, 1)
        self.assert_span("one.bin", "bytes=0-", b"Z", 0, 0, 1)
        self.assert_unsatisfiable("one.bin", "bytes=1-", 1)

    def test_no_range_and_unknown_unit_send_whole_file(self):
        for rng in (None, "items=0-5", "pages=1-2,4-5"):
            r, body = self.get("r.bin", rng)
            self.assertEqual(r.status, 200, rng)
            self.assertEqual(body, DATA, rng)
            self.assertIsNone(r.getheader("Content-Range"), rng)
            self.assertEqual(int(r.getheader("Content-Length")), SIZE)

    def test_headers_on_every_success(self):
        for rng in (None, "bytes=0-9"):
            r, _ = self.get("r.bin", rng)
            self.assertEqual(r.getheader("Accept-Ranges"), "bytes")
            self.assertRegex(r.getheader("ETag"), r'^"[0-9a-f]{32}"$')

    def test_chunks_tile_the_file_exactly_without_overlap(self):
        for chunk in (1, 7, 300, 999, 1000, 4096):
            got, total = bytearray(), 0
            for first in range(0, SIZE, chunk):
                last = min(first + chunk - 1, SIZE - 1)
                r, body = self.get("r.bin", f"bytes={first}-{last}")
                self.assertEqual(r.status, 206)
                self.assertEqual(len(body), last - first + 1, (chunk, first))
                got += body
                total += int(r.getheader("Content-Length"))
            self.assertEqual(bytes(got), DATA, chunk)
            self.assertEqual(total, SIZE, "bytes on the wire must equal file size: no overlapping tails")


class RejectedRanges(RangeBase):
    def test_unsatisfiable(self):
        for rng in (f"bytes={SIZE}-", f"bytes={SIZE}-{SIZE + 5}", "bytes=5000-6000", "bytes=-0",
                    f"bytes={SIZE}-{SIZE}"):
            self.assert_unsatisfiable("r.bin", rng, SIZE)

    def test_malformed(self):
        for rng in ("bytes=", "bytes=-", "bytes=--5", "bytes=a-b", "bytes=5-2", "bytes 0-5", "bytes=0-5-7",
                    "bytes=0", "bytes=-a", "bytes=+1-2", "bytes=0x1-5", "bytes=1.5-2", "", "bytes",
                    "bytes=0-99999999999999999999", "bytes=99999999999999999999-"):
            self.assert_unsatisfiable("r.bin", rng, SIZE)

    def test_multiple_ranges_unsupported(self):
        for rng in ("bytes=0-1,5-6", "bytes=0-1, 3-4", "bytes=-1,-2", "bytes=0-5,0-5", "bytes=0-,5-"):
            self.assert_unsatisfiable("r.bin", rng, SIZE)

    def test_repeated_range_headers_rejected(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as s:
            s.sendall(b"GET /file/r.bin HTTP/1.1\r\nHost: x\r\nRange: bytes=0-4\r\nRange: bytes=5-9\r\nConnection: close\r\n\r\n")
            data = b""
            while chunk := s.recv(65536):
                data += chunk
        self.assertTrue(data.startswith(b"HTTP/1.1 416"))
        self.assertIn(b"Content-Range: bytes */1000", data)

    def test_empty_file_satisfies_no_range(self):
        r, body = self.get("empty.bin")
        self.assertEqual((r.status, body, r.getheader("Content-Length")), (200, b"", "0"))
        for rng in ("bytes=0-", "bytes=0-0", "bytes=-5", "bytes=0-10", "bytes=1-"):
            self.assert_unsatisfiable("empty.bin", rng, 0)

    def test_416_keeps_connection_usable(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        r, _ = self.get("r.bin", "bytes=5000-", conn)
        self.assertEqual(r.status, 416)
        sock = conn.sock
        r, body = self.get("r.bin", "bytes=0-4", conn)
        self.assertEqual((r.status, body), (206, DATA[:5]))
        self.assertIs(conn.sock, sock)
        conn.close()


class RangesKeepEarlierProtections(RangeBase):
    def test_symlink_hidden_traversal_still_404_with_range(self):
        (self.share / "link.bin").symlink_to(self.outside)
        for name in ("link.bin", ".hidden", "..%2Foutside.txt", "nonexistent"):
            for rng in (None, "bytes=0-5", "bytes=-5", "bytes=0-"):
                r, body = self.get(name, rng)
                self.assertEqual(r.status, 404, (name, rng))
                self.assertNotIn(b"synthetic outside-share marker", body)
                self.assertIsNone(r.getheader("Content-Range"))

    def test_swapped_for_symlink_after_listing_with_range(self):
        (self.share / "swap.bin").write_bytes(DATA)
        self.assertIn("swap.bin", self.names())
        (self.share / "swap.bin").unlink()
        (self.share / "swap.bin").symlink_to(self.outside)
        r, body = self.get("swap.bin", "bytes=0-5")
        self.assertEqual(r.status, 404)

    def test_fifo_and_directory_refused_with_range(self):
        os.mkfifo(self.share / "pipe")
        (self.share / "dir").mkdir()
        for name in ("pipe", "dir"):
            r, _ = self.get(name, "bytes=0-5")
            self.assertEqual(r.status, 404, name)

    def test_file_shrinking_mid_range_closes_connection(self):
        f = self.share / "shrink.bin"
        f.write_bytes(b"x" * 50000)
        real = app.open_shared

        def shrinking(name):
            res = real(name)
            if name == "shrink.bin":
                os.truncate(f, 10)
            return res

        with patch.object(app, "open_shared", shrinking):
            conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            conn.request("GET", "/file/shrink.bin", headers={"Range": "bytes=100-40000"})
            r = conn.getresponse()
            self.assertEqual(r.status, 206)
            with self.assertRaises(http.client.IncompleteRead):
                r.read()
            conn.close()

    def test_bytes_sent_never_exceed_announced_length_when_file_grows(self):
        f = self.share / "grow.bin"
        f.write_bytes(b"a" * 1000)
        real = app.open_shared

        def growing(name):
            res = real(name)
            if name == "grow.bin":
                with open(f, "ab") as h:
                    h.write(b"b" * 5000)
            return res

        with patch.object(app, "open_shared", growing):
            r, body = self.get("grow.bin", "bytes=0-")
            self.assertEqual(len(body), int(r.getheader("Content-Length")))
            self.assertEqual(len(body), 1000)

    def test_etag_opaque_and_changes_with_content(self):
        r1, _ = self.get("r.bin", "bytes=0-1")
        r2, _ = self.get("r.bin")
        self.assertEqual(r1.getheader("ETag"), r2.getheader("ETag"))
        st = (self.share / "r.bin").stat()
        for secret in (str(st.st_ino), str(st.st_mtime_ns)):
            self.assertNotIn(secret, r1.getheader("ETag"))
        (self.share / "r.bin").write_bytes(DATA[::-1])
        # Same size, rewritten within microseconds: on coarse-timestamp filesystems (ext4) mtime and ctime
        # can be identical, so make the modification time differ explicitly to test the ETag deterministically.
        st2 = (self.share / "r.bin").stat()
        os.utime(self.share / "r.bin", ns=(st2.st_atime_ns, st2.st_mtime_ns + 1_000_000_000))
        r3, _ = self.get("r.bin")
        self.assertNotEqual(r1.getheader("ETag"), r3.getheader("ETag"))


class ParseRangeUnit(unittest.TestCase):
    def test_table(self):
        P = app.parse_range
        self.assertIsNone(P(None, 10))
        self.assertIsNone(P("items=1-2", 10))
        self.assertEqual(P("bytes=2-4", 10), (2, 4))
        self.assertEqual(P("bytes=2-", 10), (2, 9))
        self.assertEqual(P("bytes=-3", 10), (7, 9))
        self.assertEqual(P("bytes=-30", 10), (0, 9))
        self.assertEqual(P("bytes=9-100", 10), (9, 9))
        for bad, size in (("bytes=10-", 10), ("bytes=-0", 10), ("bytes=0-", 0), ("bytes=3-1", 10), ("bytes=1-2,4-5", 10)):
            with self.assertRaises(app.RangeError, msg=bad):
                P(bad, size)


class ClientResume(Base):
    """Client side of ranges: what download() asks for and what it accepts."""

    def setUp(self):
        super().setUp()
        self.payload = make_payload(200000, seed=3)
        self.peers = []
        self.home = self.root / "home"
        for p in (patch.object(app, "HOME", self.home),):
            p.start()
            self.addCleanup(p.stop)
        app.close_clients()
        self.addCleanup(app.close_clients)

    def peer(self, **kw):
        peer = ScriptedPeer(self.payload, **kw).start()
        socks = AuthSocks(peer.port).start()
        self.addCleanup(peer.stop)
        self.addCleanup(socks.stop)
        p = patch.object(app, "SOCKS_PORT", socks.port)
        p.start()
        self.addCleanup(p.stop)
        return peer, socks

    @property
    def downloads(self):
        return self.home / "downloads"

    def test_resume_requests_exactly_the_missing_bytes(self):
        peer, _ = self.peer()
        self.downloads.mkdir(parents=True)
        (self.downloads / "sample.bin.part").write_bytes(self.payload[:50000])
        self.assertTrue(app.download(ONION_B, "sample.bin"))
        self.assertEqual([e[1] for e in peer.file_requests()], ["bytes=50000-199999"])
        self.assertEqual((self.downloads / "sample.bin").read_bytes(), self.payload)

    def test_fresh_download_sends_no_range(self):
        peer, _ = self.peer()
        self.assertTrue(app.download(ONION_B, "sample.bin"))
        self.assertEqual([e[1] for e in peer.file_requests()], [None])

    def test_complete_part_file_needs_no_transfer(self):
        peer, _ = self.peer()
        self.downloads.mkdir(parents=True)
        (self.downloads / "sample.bin.part").write_bytes(self.payload)
        self.assertTrue(app.download(ONION_B, "sample.bin"))
        self.assertEqual(peer.file_requests(), [])
        self.assertEqual((self.downloads / "sample.bin").read_bytes(), self.payload)

    def test_oversized_part_file_is_discarded_and_restarted(self):
        peer, _ = self.peer()
        self.downloads.mkdir(parents=True)
        (self.downloads / "sample.bin.part").write_bytes(self.payload + b"extra")
        self.assertTrue(app.download(ONION_B, "sample.bin"))
        self.assertEqual((self.downloads / "sample.bin").read_bytes(), self.payload)

    def test_wrong_content_range_is_refused(self):
        def behavior(peer, h, rng, n):  # claims a different span than the one requested
            ScriptedPeer.send(h, 206, peer.payload[0:150000], [("Content-Range", "bytes 0-149999/200000")])

        self.peer(behavior=behavior)
        self.downloads.mkdir(parents=True)
        (self.downloads / "sample.bin.part").write_bytes(self.payload[:50000])
        self.assertFalse(app.download(ONION_B, "sample.bin"))
        self.assertFalse((self.downloads / "sample.bin").exists())

    def test_length_mismatch_is_refused(self):
        def behavior(peer, h, rng, n):  # honest header, one byte too many
            ScriptedPeer.send(h, 206, peer.payload[50000:] + b"!", [("Content-Range", "bytes 50000-199999/200000")])

        self.peer(behavior=behavior)
        self.downloads.mkdir(parents=True)
        (self.downloads / "sample.bin.part").write_bytes(self.payload[:50000])
        self.assertFalse(app.download(ONION_B, "sample.bin"))
        self.assertFalse((self.downloads / "sample.bin").exists())

    def test_server_ignoring_range_restarts_cleanly(self):
        def behavior(peer, h, rng, n):
            ScriptedPeer.send(h, 200, peer.payload)

        self.peer(behavior=behavior)
        self.downloads.mkdir(parents=True)
        (self.downloads / "sample.bin.part").write_bytes(self.payload[:50000])
        self.assertTrue(app.download(ONION_B, "sample.bin"))
        self.assertEqual((self.downloads / "sample.bin").read_bytes(), self.payload)

    def test_invalid_peer_metadata_is_refused(self):
        for meta in ({"name": "sample.bin", "size": -1, "sha256": "0" * 64},
                     {"name": "sample.bin", "size": "5", "sha256": "0" * 64},
                     {"name": "sample.bin", "size": 5, "sha256": "xyz"},
                     {"name": "sample.bin", "size": True, "sha256": "0" * 64}):
            peer, socks = self.peer(meta=meta)
            self.assertFalse(app.download(ONION_B, "sample.bin"), meta)
            self.assertEqual(peer.file_requests(), [], meta)

    def test_empty_file_download(self):
        self.payload = b""
        peer, _ = self.peer()
        self.assertTrue(app.download(ONION_B, "sample.bin"))
        self.assertEqual((self.downloads / "sample.bin").read_bytes(), b"")
        self.assertEqual(peer.file_requests(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
