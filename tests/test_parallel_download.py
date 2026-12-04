"""Stage C: experimental parallel downloads (synthetic fixtures, fake SOCKS5 instead of Tor).

What this proves: request shape, validation, integrity gate, retry/resume, resource bounds,
SOCKS credential separation and fail-closed routing. It does NOT prove that Tor builds
separate circuits or that more circuits are faster; the real-Tor benchmark measures that.
"""
import _thread
import hashlib
import inspect
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from peerfix import AuthSocks, ScriptedPeer, make_payload
from test_security_regressions import ONION_B, PROXY_ENV, Base, Listener, app, free_port

SIZE = 200_000
PAYLOAD = make_payload(SIZE, seed=11)


class ParBase(Base):
    """Small chunks so a 200 kB file splits into several chunks."""

    def setUp(self):
        super().setUp()
        self.home = self.root / "home"
        for p in (patch.object(app, "HOME", self.home), patch.object(app, "MIN_CHUNK", 8192),
                  patch.object(app, "MAX_CHUNK", 20_000)):
            p.start()
            self.addCleanup(p.stop)
        app.close_clients()
        self.addCleanup(app.close_clients)
        getattr(app, "reset_worker_health", lambda: None)()  # each test starts with no remembered unresponsive identities
        self.addCleanup(getattr(app, "reset_worker_health", lambda: None))
        self.rogue = Listener()
        self.addCleanup(self.rogue.close)
        env = {k: f"http://127.0.0.1:{self.rogue.port}" for k in PROXY_ENV}
        p = patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)

    def serve(self, payload=PAYLOAD, behavior=None, meta=None):
        peer = ScriptedPeer(payload, behavior=behavior, meta=meta).start()
        socks = AuthSocks(peer.port).start()
        self.addCleanup(peer.stop)
        self.addCleanup(socks.stop)
        p = patch.object(app, "SOCKS_PORT", socks.port)
        p.start()
        self.addCleanup(p.stop)
        peer.socks = socks
        return peer

    @property
    def dl(self):
        return self.home / "downloads"

    def leftovers(self):
        return sorted(p.name for p in self.dl.iterdir()) if self.dl.exists() else []

    def assert_downloaded(self, payload=PAYLOAD):
        self.assertEqual((self.dl / "sample.bin").read_bytes(), payload)
        self.assertEqual(self.leftovers(), ["sample.bin"])

    def assert_not_published(self):
        self.assertFalse((self.dl / "sample.bin").exists())

    @staticmethod
    def ranges_requested(peer):
        out = []
        for _, rng, _ in peer.file_requests():
            a, b = rng[len("bytes="):].split("-")
            out.append((int(a), int(b)))
        return out


class Planning(unittest.TestCase):
    def test_chunks_tile_exactly_and_are_bounded(self):
        for size in (1, 2, 8191, 8192, 8193, 200_000, 1 << 20, (1 << 20) + 1, 5 << 20, 100 << 20, 50 << 30):
            for workers in (1, 2, 3, 4, 8):
                chunk = app.plan_chunk_size(size, workers)
                ranges = app.chunk_ranges(size, chunk)
                self.assertLessEqual(len(ranges), app.MAX_CHUNKS, (size, workers))
                self.assertEqual(ranges[0][0], 0)
                self.assertEqual(ranges[-1][1], size - 1)
                for (a1, b1), (a2, b2) in zip(ranges, ranges[1:]):
                    self.assertEqual(a2, b1 + 1, "gap or overlap")
                self.assertTrue(all(a <= b for a, b in ranges))
                self.assertEqual(sum(b - a + 1 for a, b in ranges), size)
                if size <= app.MAX_CHUNKS * app.MAX_CHUNK:
                    self.assertLessEqual(chunk, app.MAX_CHUNK)

    def test_defaults(self):
        self.assertEqual(inspect.signature(app.download).parameters["parallel"].default, 1)
        self.assertEqual(app.PARALLEL, 1)
        self.assertEqual(app.MAX_PARALLEL, 8)

    def test_cli_option_is_bounded_and_defaults_to_one(self):
        script = Path(app.__file__)
        for bad in ("0", "9", "x"):
            r = subprocess.run([sys.executable, str(script), "--parallel", bad], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2, bad)
        r = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, timeout=30)
        self.assertIn("--parallel", r.stdout)
        self.assertIn("default 1", r.stdout)


class ParallelCorrectness(ParBase):
    def test_parallel_download_is_exact_for_each_worker_count(self):
        for workers in (1, 2, 4, 8):
            self.setUp_clean()
            peer = self.serve()
            (self.home / "downloads").mkdir(parents=True, exist_ok=True)
            if workers == 1:  # parallel=1 without a manifest is the standard single stream
                self.assertTrue(app.download(ONION_B, "sample.bin", parallel=1))
                self.assertEqual([r[1] for r in peer.file_requests()], [None])
            else:
                self.assertTrue(app.download(ONION_B, "sample.bin", parallel=workers), workers)
                got = sorted(self.ranges_requested(peer))
                self.assertEqual(got[0][0], 0)
                self.assertEqual(got[-1][1], SIZE - 1)
                for (a1, b1), (a2, b2) in zip(got, got[1:]):
                    self.assertEqual(a2, b1 + 1, "overlap or gap")
                self.assertEqual(len(got), len(set(got)), "chunk fetched twice")
            self.assert_downloaded()

    def setUp_clean(self):
        import shutil
        shutil.rmtree(self.home, ignore_errors=True)
        app.close_clients()

    def test_real_server_end_to_end(self):
        (self.share / "big.bin").write_bytes(PAYLOAD)
        server = self.start_server()
        socks = AuthSocks(server.server_port).start()
        self.addCleanup(socks.stop)
        with patch.object(app, "SOCKS_PORT", socks.port):
            self.assertTrue(app.download(ONION_B, "big.bin", parallel=4))
        self.assertEqual((self.dl / "big.bin").read_bytes(), PAYLOAD)
        self.assertEqual(self.rogue.connections, 0)

    def test_concurrency_is_bounded_and_real(self):
        inflight, peak, lock = [0], [0], threading.Lock()

        def behavior(peer, h, rng, n):
            with lock:
                inflight[0] += 1
                peak[0] = max(peak[0], inflight[0])
            time.sleep(0.15)
            try:
                ScriptedPeer.honest(peer, h, rng, n)
            finally:
                with lock:
                    inflight[0] -= 1

        for workers in (2, 4):
            peak[0] = 0
            self.setUp_clean()
            self.serve(behavior=behavior)
            self.assertTrue(app.download(ONION_B, "sample.bin", parallel=workers))
            self.assertLessEqual(peak[0], workers)
            self.assertGreaterEqual(peak[0], 2, "requests never overlapped: not actually parallel")

    def test_worker_threads_are_gone_afterwards(self):
        self.serve()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse([t for t in threading.enumerate() if t.name.startswith("torshare-dl-")])

    def test_small_file_and_existing_part_stay_single_stream(self):
        small = make_payload(5000)
        peer = self.serve(payload=small)
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assertEqual([r[1] for r in peer.file_requests()], [None])
        self.assertFalse((self.dl / "sample.bin.pdl.json").exists())

    def test_existing_single_stream_part_is_continued_not_restarted(self):
        peer = self.serve()
        self.dl.mkdir(parents=True)
        (self.dl / "sample.bin.part").write_bytes(PAYLOAD[:60000])
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assertEqual([r[1] for r in peer.file_requests()], [f"bytes=60000-{SIZE - 1}"])
        self.assert_downloaded()

    def test_parallel_argument_validated_before_any_network_use(self):
        peer = self.serve()
        for bad in (0, -1, 9, True, "2", 2.0, None):
            self.assertFalse(app.download(ONION_B, "sample.bin", parallel=bad), bad)
        self.assertEqual(peer.log, [])
        self.assertEqual(peer.socks.connects, [])

    def test_empty_file_with_parallel(self):
        peer = self.serve(payload=b"")
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assertEqual((self.dl / "sample.bin").read_bytes(), b"")
        self.assertEqual(peer.file_requests(), [])


class CircuitSeparation(ParBase):
    def test_workers_use_distinct_socks_credentials_and_default_stays_anonymous(self):
        peer = self.serve()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        users = peer.socks.users()
        named = [u for u in users if u is not None]
        self.assertEqual(len(users), 4)  # one connection per worker; /list rode on the default one
        self.assertEqual(users.count(None), 1)
        self.assertEqual(len(set(named)), 3)
        for u in named:
            self.assertRegex(u, r"^torshare-[0-9a-f]{16}-[1-7]$")  # no peer, file or user information
        self.assertTrue(all(h == ONION_B for h, _ in peer.socks.connects))
        self.assertEqual(self.rogue.connections, 0)

    def test_single_stream_sends_no_credentials(self):
        peer = self.serve()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=1))
        self.assertEqual(peer.socks.users(), [None])

    def test_credentials_are_stable_within_a_process(self):
        peer = self.serve()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=3))
        first = set(peer.socks.users())
        import shutil
        shutil.rmtree(self.home)
        app.close_clients()
        peer.socks.connects.clear()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=3))
        self.assertEqual(set(peer.socks.users()), first)  # same circuit groups, so warm circuits can be reused

    def test_isolation_slot_is_validated(self):
        self.serve()
        for bad in (-1, 8, 99, "1", 1.0, True):
            with self.assertRaises(ValueError, msg=bad):
                app.get(ONION_B, "/list", isolation=bad)

    def test_sessions_keyed_per_peer_and_slot(self):
        a, b, c = app._client(ONION_B), app._client(ONION_B, 1), app._client(ONION_B, 2)
        self.assertEqual(len({id(a), id(b), id(c)}), 3)
        self.assertIs(app._client(ONION_B, 1), b)
        self.assertNotIn("@", a.proxies["http"])
        self.assertIn("@", b.proxies["http"])
        for s in (a, b, c):
            self.assertFalse(s.trust_env)


class ResponseValidation(ParBase):
    def run_bad(self, behavior, expect_text=None):
        peer = self.serve(behavior=behavior)
        out = self._capture(lambda: app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse(out[0])
        self.assert_not_published()
        self.assertEqual(self.leftovers(), [], "no partial data may survive an inconsistent peer")
        if expect_text:
            self.assertIn(expect_text, out[1])
        return peer

    @staticmethod
    def _capture(fn):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            return fn(), buf.getvalue()

    def test_status_200_instead_of_206(self):
        self.run_bad(lambda p, h, r, n: ScriptedPeer.send(h, 200, p.payload), "parallel 1")

    def test_wrong_content_range_span(self):
        def b(p, h, rng, n):
            a, e = p.parse(rng, SIZE)
            ScriptedPeer.send(h, 206, p.payload[a:e + 1], [("Content-Range", f"bytes {a + 1}-{e + 1}/{SIZE}")])
        self.run_bad(b, "different byte range")

    def test_wrong_total_size_in_content_range(self):
        def b(p, h, rng, n):
            a, e = p.parse(rng, SIZE)
            ScriptedPeer.send(h, 206, p.payload[a:e + 1], [("Content-Range", f"bytes {a}-{e}/{SIZE + 1}")])
        self.run_bad(b, "different byte range or file size")

    def test_missing_content_range(self):
        def b(p, h, rng, n):
            a, e = p.parse(rng, SIZE)
            ScriptedPeer.send(h, 206, p.payload[a:e + 1])
        self.run_bad(b)

    def test_content_length_longer_than_requested(self):
        def b(p, h, rng, n):
            a, e = p.parse(rng, SIZE)  # honest Content-Range, but body runs on past the chunk
            ScriptedPeer.send(h, 206, p.payload[a:e + 1 + 100], [("Content-Range", f"bytes {a}-{e}/{SIZE}")])
        self.run_bad(b, "unexpected length")

    def test_content_encoding_rejected(self):
        def b(p, h, rng, n):
            a, e = p.parse(rng, SIZE)
            ScriptedPeer.send(h, 206, p.payload[a:e + 1],
                              [("Content-Range", f"bytes {a}-{e}/{SIZE}"), ("Content-Encoding", "gzip")])
        self.run_bad(b, "re-encoded")

    def test_http_error_for_chunk(self):
        self.run_bad(lambda p, h, r, n: ScriptedPeer.send(h, 404, b"{}"))

    def test_chunk_whose_bytes_are_wrong_but_framing_correct_fails_final_checksum(self):
        def b(p, h, rng, n):
            a, e = p.parse(rng, SIZE)
            body = bytearray(p.payload[a:e + 1])
            if a == 0:
                body[5] ^= 0xFF  # one flipped byte in the first chunk
            ScriptedPeer.send(h, 206, bytes(body), [("Content-Range", f"bytes {a}-{e}/{SIZE}"), ("ETag", '"v1"')])
        peer = self.serve(behavior=b)
        out = self._capture(lambda: app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse(out[0])
        self.assertIn("hash mismatch", out[1])
        self.assert_not_published()
        self.assertEqual(self.leftovers(), [])

    def test_etag_change_between_chunks_detected(self):
        def b(p, h, rng, n):
            tag = '"v%d"' % (len(p.file_requests()))  # a different tag for every request
            ScriptedPeer.honest(p, h, rng, n, etag=tag)
        peer = self.serve(behavior=b)
        out = self._capture(lambda: app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse(out[0])
        self.assertIn("changed", out[1])
        self.assert_not_published()
        self.assertEqual(self.leftovers(), [])

    def test_content_replaced_mid_download_without_etag_fails_final_checksum(self):
        other = make_payload(SIZE, seed=99)

        def b(p, h, rng, n):
            data = p.payload if len(p.file_requests()) <= 2 else other
            a, e = p.parse(rng, SIZE)
            ScriptedPeer.send(h, 206, data[a:e + 1], [("Content-Range", f"bytes {a}-{e}/{SIZE}")])
        self.serve(behavior=b)
        out = self._capture(lambda: app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse(out[0])
        self.assertIn("hash mismatch", out[1])
        self.assert_not_published()
        self.assertEqual(self.leftovers(), [])

    def test_listing_size_disagrees_with_file(self):
        meta = {"name": "sample.bin", "size": SIZE - 1000, "sha256": hashlib.sha256(PAYLOAD).hexdigest()}
        self.serve(meta=meta)  # the honest server reports the real size in Content-Range
        out = self._capture(lambda: app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse(out[0])
        self.assert_not_published()

    def test_listing_hash_disagrees_with_file(self):
        meta = {"name": "sample.bin", "size": SIZE, "sha256": "0" * 64}
        self.serve(meta=meta)
        out = self._capture(lambda: app.download(ONION_B, "sample.bin", parallel=4))
        self.assertFalse(out[0])
        self.assertIn("hash mismatch", out[1])
        self.assertEqual(self.leftovers(), [])


class RetryAndResume(ParBase):
    def setUp(self):
        super().setUp()
        p = patch.object(app, "CHUNK_RETRIES", 3)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def cut(p, h, rng, n):
        """Announce the full chunk, send half, and drop the connection."""
        a, e = p.parse(rng, SIZE)
        h.send_response(206)
        h.send_header("Content-Length", str(e - a + 1))
        h.send_header("Content-Range", f"bytes {a}-{e}/{SIZE}")
        h.end_headers()
        h.wfile.write(p.payload[a:a + (e - a + 1) // 2])
        h.wfile.flush()
        h.close_connection = True

    def test_truncated_chunk_is_retried_and_download_succeeds(self):
        def b(p, h, rng, n):
            if rng.startswith("bytes=0-") and n == 1:
                return RetryAndResume.cut(p, h, rng, n)
            ScriptedPeer.honest(p, h, rng, n)
        peer = self.serve(behavior=b)
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        first = [e for e in peer.file_requests() if e[1].startswith("bytes=0-")]
        self.assertEqual([e[2] for e in first], [1, 2])
        self.assert_downloaded()

    def test_persistently_failing_chunk_is_bounded_then_resume_fetches_only_the_rest(self):
        bad_rng = {}

        def b(p, h, rng, n):
            if rng.startswith("bytes=100000-") or rng == bad_rng.get("rng"):
                bad_rng["rng"] = rng
                return RetryAndResume.cut(p, h, rng, n)
            ScriptedPeer.honest(p, h, rng, n)
        peer = self.serve(behavior=b)
        with patch.object(app, "MAX_CHUNK", 25_000):
            self.assertFalse(app.download(ONION_B, "sample.bin", parallel=2))
        self.assert_not_published()
        attempts = [e for e in peer.file_requests() if e[1] == bad_rng["rng"]]
        self.assertEqual(len(attempts), app.CHUNK_RETRIES, "retries must be bounded")
        man = json.loads((self.dl / "sample.bin.pdl.json").read_text())
        self.assertTrue(man["done"], "completed chunks must be remembered")
        done_ranges = {(i * man["chunk"], min(SIZE, (i + 1) * man["chunk"]) - 1) for i in man["done"]}
        # resume against a healthy peer: only missing chunks are requested
        peer.behavior = ScriptedPeer.honest
        before = len(peer.file_requests())
        with patch.object(app, "MAX_CHUNK", 25_000):
            self.assertTrue(app.download(ONION_B, "sample.bin", parallel=2))
        new = {(int(a), int(b_)) for a, b_ in (r[1][6:].split("-") for r in peer.file_requests()[before:])}
        self.assertFalse(new & done_ranges, "already completed chunks were fetched again")
        self.assertEqual(len(new) + len(done_ranges), len(app.chunk_ranges(SIZE, man["chunk"])))
        self.assert_downloaded()

    def test_resume_with_a_different_worker_count_keeps_chunk_plan(self):
        calls = [0]

        def b(p, h, rng, n):
            calls[0] += 1
            if calls[0] > 2:
                return RetryAndResume.cut(p, h, rng, n)
            ScriptedPeer.honest(p, h, rng, n)
        peer = self.serve(behavior=b)
        self.assertFalse(app.download(ONION_B, "sample.bin", parallel=4))
        chunk = json.loads((self.dl / "sample.bin.pdl.json").read_text())["chunk"]
        peer.behavior = ScriptedPeer.honest
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=2))  # 2 workers, same chunk plan
        sizes = {int(r[1][6:].split("-")[1]) - int(r[1][6:].split("-")[0]) + 1 for r in peer.file_requests()}
        self.assertTrue(all(s <= chunk for s in sizes))
        self.assert_downloaded()

    def test_resume_with_parallel_1_continues_chunk_manifest(self):
        calls = [0]

        def b(p, h, rng, n):
            calls[0] += 1
            if calls[0] > 2:
                return RetryAndResume.cut(p, h, rng, n)
            ScriptedPeer.honest(p, h, rng, n)
        peer = self.serve(behavior=b)
        self.assertFalse(app.download(ONION_B, "sample.bin", parallel=4))
        peer.behavior = ScriptedPeer.honest
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=1))
        self.assert_downloaded()

    def test_keyboard_interrupt_stops_workers_keeps_progress_and_resumes(self):
        completed, lock = [0], threading.Lock()

        def b(p, h, rng, n):
            time.sleep(0.1)
            ScriptedPeer.honest(p, h, rng, n)
            with lock:
                completed[0] += 1
                fire = completed[0] == 3  # exactly once, after the third response was sent
            if fire:
                _thread.interrupt_main()
        peer = self.serve(behavior=b)
        import signal
        previous = signal.signal(signal.SIGINT, signal.default_int_handler)  # a parent shell may have left SIGINT ignored
        self.addCleanup(signal.signal, signal.SIGINT, previous)
        with patch.object(app, "MAX_CHUNK", 20_000):
            with self.assertRaises(KeyboardInterrupt):
                app.download(ONION_B, "sample.bin", parallel=2)
        deadline = time.time() + 5
        while [t for t in threading.enumerate() if t.name.startswith("torshare-dl-")] and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse([t for t in threading.enumerate() if t.name.startswith("torshare-dl-")], "workers still running")
        self.assert_not_published()
        man = json.loads((self.dl / "sample.bin.pdl.json").read_text())
        self.assertGreaterEqual(len(man["done"]), 1)
        peer.behavior = ScriptedPeer.honest
        before = len(peer.file_requests())
        with patch.object(app, "MAX_CHUNK", 20_000):
            self.assertTrue(app.download(ONION_B, "sample.bin", parallel=2))
        total = len(app.chunk_ranges(SIZE, man["chunk"]))
        self.assertEqual(len(peer.file_requests()) - before, total - len(man["done"]))
        self.assert_downloaded()

    def test_manifest_for_a_different_file_is_ignored(self):
        peer = self.serve()
        self.dl.mkdir(parents=True)
        (self.dl / "sample.bin.pdl").write_bytes(b"\0" * SIZE)
        (self.dl / "sample.bin.pdl.json").write_text(json.dumps(
            {"v": 1, "size": SIZE, "sha256": "f" * 64, "chunk": 50000, "done": [0, 1, 2, 3]}))
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))  # stale zeros must not leak in
        self.assert_downloaded()

    def test_corrupt_or_hostile_manifests_are_ignored_safely(self):
        digest = hashlib.sha256(PAYLOAD).hexdigest()
        bad = ["not json", "[]", "null", '{"v":1}', json.dumps({"v": 1, "size": SIZE, "sha256": digest, "chunk": 0, "done": [0]}),
               json.dumps({"v": 1, "size": SIZE, "sha256": digest, "chunk": -5, "done": []}),
               json.dumps({"v": 1, "size": SIZE, "sha256": digest, "chunk": 1, "done": [0]}),  # would mean 200000 chunks
               json.dumps({"v": 1, "size": SIZE, "sha256": digest, "chunk": SIZE * 10, "done": [0]}),
               json.dumps({"v": 1, "size": SIZE, "sha256": digest, "chunk": "50000", "done": [0]}),
               json.dumps({"v": 1, "size": SIZE, "sha256": digest, "chunk": 50000, "done": [0, 1, 2, 3, "x", -1, 99, 10 ** 30]})]
        for text in bad:
            import shutil
            shutil.rmtree(self.home, ignore_errors=True)
            app.close_clients()
            self.serve()
            self.dl.mkdir(parents=True)
            (self.dl / "sample.bin.pdl").write_bytes(b"\xAA" * SIZE)  # stale bytes that a trusting resume would keep
            (self.dl / "sample.bin.pdl.json").write_text(text)
            ok = app.download(ONION_B, "sample.bin", parallel=4)
            if not ok:
                # A manifest that is well-formed but lies ("all chunks done" over stale bytes) cannot be
                # recognised until the final checksum. It must then fail closed and clean up, so that
                # the very next attempt starts fresh and succeeds.
                self.assert_not_published()
                self.assertEqual(self.leftovers(), [], text)
                ok = app.download(ONION_B, "sample.bin", parallel=4)
            self.assertTrue(ok, text)
            self.assert_downloaded()

    def test_valid_manifest_with_wrong_data_file_size_is_ignored(self):
        self.serve()
        self.dl.mkdir(parents=True)
        (self.dl / "sample.bin.pdl").write_bytes(b"short")
        (self.dl / "sample.bin.pdl.json").write_text(json.dumps(
            {"v": 1, "size": SIZE, "sha256": hashlib.sha256(PAYLOAD).hexdigest(), "chunk": 50000, "done": [0, 1, 2, 3]}))
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assert_downloaded()

    def test_changed_file_on_peer_discards_old_progress(self):
        calls = [0]

        def b(p, h, rng, n):
            calls[0] += 1
            if calls[0] > 2:
                return RetryAndResume.cut(p, h, rng, n)
            ScriptedPeer.honest(p, h, rng, n)
        self.serve(behavior=b)
        self.assertFalse(app.download(ONION_B, "sample.bin", parallel=4))
        self.assertTrue((self.dl / "sample.bin.pdl.json").exists())
        new_payload = make_payload(SIZE, seed=123)
        app.close_clients()
        self.serve(payload=new_payload)  # the peer now shares different content under the same name
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assert_downloaded(new_payload)


class ReplCommand(ParBase):
    def run_repl(self, lines):
        import contextlib
        import io
        buf = io.StringIO()
        with patch("builtins.input", side_effect=list(lines) + ["quit"]), contextlib.redirect_stdout(buf):
            app.repl()
        return buf.getvalue()

    def test_parallel_command_sets_and_validates(self):
        self.addCleanup(setattr, app, "PARALLEL", app.PARALLEL)
        out = self.run_repl(["parallel", "parallel 3", "parallel 9", "parallel 0", "parallel x", "parallel"])
        self.assertIn("parallel = 1", out)
        self.assertIn("parallel = 3  (experimental", out)
        self.assertEqual(out.count("choose 1 to 8"), 2)
        self.assertEqual(out.count("error:"), 3)
        self.assertEqual(app.PARALLEL, 3)

    def test_get_uses_the_configured_parallelism(self):
        self.addCleanup(setattr, app, "PARALLEL", app.PARALLEL)
        seen = []
        with patch.object(app, "download", lambda peer, name, parallel=1: seen.append(parallel)):
            self.run_repl([f"get {ONION_B} sample.bin", "parallel 4", f"get {ONION_B} sample.bin"])
        self.assertEqual(seen, [1, 4])

    def test_downloaded_file_permissions_match_single_stream(self):
        self.serve()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=1))
        single = (self.dl / "sample.bin").stat().st_mode & 0o777
        (self.dl / "sample.bin").unlink()
        app.close_clients()
        self.assertTrue(app.download(ONION_B, "sample.bin", parallel=4))
        self.assertEqual((self.dl / "sample.bin").stat().st_mode & 0o777, single)


class FailClosedWhileParallel(ParBase):
    def test_dead_proxy_fails_without_direct_connection(self):
        dead = free_port()
        attempts = []
        real = socket.socket.connect

        def spy(sock, addr, *a, **k):
            attempts.append(addr)
            return real(sock, addr, *a, **k)

        with patch.object(app, "SOCKS_PORT", dead), patch.object(socket.socket, "connect", spy):
            with self.assertRaises(Exception):
                app.download(ONION_B, "sample.bin", parallel=4)
        self.assertEqual(set(attempts), {("127.0.0.1", dead)})
        self.assertEqual(self.rogue.connections, 0)

    def test_proxy_lost_mid_download_never_falls_back_to_direct(self):
        direct = Listener()
        self.addCleanup(direct.close)
        dead = free_port()
        attempts = []
        real = socket.socket.connect
        n = [0]

        def b(p, h, rng, k):
            n[0] += 1
            if n[0] == 2:  # Tor "dies": every new session now points at a dead proxy
                app.SOCKS_PORT = dead
                app.close_clients()
            ScriptedPeer.honest(p, h, rng, k)

        peer = self.serve(behavior=b)
        good_port = app.SOCKS_PORT

        def spy(sock, addr, *a, **k):
            attempts.append(addr)
            return real(sock, addr, *a, **k)

        try:
            with patch.object(socket.socket, "connect", spy):
                self.assertFalse(app.download(ONION_B, "sample.bin", parallel=4))
        finally:
            app.SOCKS_PORT = good_port
        self.assert_not_published()
        # Every connection the process opened is either to a SOCKS port or the fake proxy's own relay
        # to the test peer, and the relay count equals the CONNECTs the proxy actually received.
        to_peer = [a for a in attempts if a[1] == peer.port]
        others = [a for a in attempts if a[1] != peer.port]
        self.assertTrue(all(a[1] in (good_port, dead) for a in others), others)
        self.assertEqual(len(to_peer), len(peer.socks.connects), "a connection reached the peer without going through SOCKS")
        self.assertIn(dead, [a[1] for a in others], "the dead proxy was never tried")
        self.assertEqual(self.rogue.connections, 0)
        self.assertEqual(direct.connections, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
