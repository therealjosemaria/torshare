"""Parallel downloads route around one failing Tor circuit, and stay bounded when the peer is down.

Found on real Tor (Mac -> Pi walkthrough, and once in the earlier one-machine benchmark): one worker's circuit
kept timing out, the chunk was retried on that same circuit three times, and the whole download stopped with
"3/4 chunks kept" although three other circuits were working. A broken circuit is simulated by a fake SOCKS
proxy that refuses CONNECTs for one SOCKS identity (TorShare gives each worker its own identity).
"""
import contextlib
import io
import json
import threading
import time
from unittest.mock import patch

from peerfix import ScriptedPeer
from test_parallel_download import PAYLOAD, SIZE, ParBase
from test_security_regressions import ONION_B, app


def identity(slot):
    """The SOCKS username TorShare uses for a worker slot (slot 0 uses no credentials)."""
    return None if slot == 0 else f"torshare-{app.ISOLATION_NONCE}-{slot}"


class Failover(ParBase):
    def download(self, workers):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = app.download(ONION_B, "sample.bin", parallel=workers)
        return ok, buf.getvalue()

    def test_one_broken_circuit_does_not_fail_the_download(self):
        for broken in (1, 2, 3):
            self.setUp_clean()
            peer = self.serve()
            peer.socks.refuse = {identity(broken)}
            ok, out = self.download(4)
            self.assertTrue(ok, f"slot {broken}: {out[-200:]}")
            self.assert_downloaded()
            served = {u for _, u in peer.socks.connects if u not in peer.socks.refuse}
            self.assertNotIn(identity(broken), served)

    def test_broken_default_circuit_is_routed_around(self):
        peer = self.serve()
        peer.close_after_list = True  # worker 0 must open a new connection on the default circuit
        peer.socks.allow_first = 1  # ... and only the /list connection gets through on it
        peer.socks.refuse = {None}
        ok, out = self.download(4)
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()

    def test_two_workers_one_broken_still_completes(self):
        peer = self.serve()
        peer.socks.refuse = {identity(1)}
        ok, out = self.download(2)
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()

    def test_chunks_from_the_broken_circuit_are_fetched_by_others(self):
        peer = self.serve()
        peer.socks.refuse = {identity(2)}
        ok, _ = self.download(4)
        self.assertTrue(ok)
        got = sorted(self.ranges_requested(peer))  # only successful CONNECTs reach the peer
        self.assertEqual(got[0][0], 0)
        self.assertEqual(got[-1][1], SIZE - 1)
        for (a1, b1), (a2, b2) in zip(got, got[1:]):
            self.assertEqual(a2, b1 + 1, "every chunk delivered exactly once, no gap or overlap")

    def test_dead_peer_gives_up_quickly_with_a_bounded_number_of_attempts(self):
        peer = self.serve()
        peer.close_after_list = True
        peer.socks.allow_first = 1  # the listing works, then every circuit fails (Tor or the peer went away)
        peer.socks.refuse = {None} | {identity(s) for s in range(1, 8)}
        t0 = time.monotonic()
        ok, out = self.download(4)
        elapsed = time.monotonic() - t0
        self.assertFalse(ok)
        self.assertIn("run the same command to resume", out)
        attempts = len(peer.socks.connects) - 1  # minus the /list connection
        limit = app.CHUNK_RETRIES + 4 - 1
        self.assertLessEqual(attempts, limit + 4, f"{attempts} attempts; at most the streak limit plus one in flight per worker")
        self.assertLess(elapsed, 15)
        self.assert_not_published()

    def test_dead_peer_bound_does_not_grow_with_the_number_of_chunks(self):
        counts = {}
        for max_chunk in (40_000, 8192):  # 5 chunks vs 25 chunks
            self.setUp_clean()
            peer = self.serve(behavior=lambda p, h, rng, n: __import__("test_parallel_download").RetryAndResume.cut(p, h, rng, n))
            with patch.object(app, "MAX_CHUNK", max_chunk), patch.object(app, "MIN_CHUNK", min(8192, max_chunk)):
                ok, _ = self.download(4)
            self.assertFalse(ok)
            counts[max_chunk] = len(peer.file_requests())
        self.assertLessEqual(max(counts.values()), app.CHUNK_RETRIES + 4 - 1 + 4, counts)

    def test_single_stream_retry_budget_is_unchanged(self):
        peer = self.serve(behavior=lambda p, h, rng, n: __import__("test_parallel_download").RetryAndResume.cut(p, h, rng, n))
        ok, _ = self.download(2)
        self.assertFalse(ok)
        self.assertLessEqual(len(peer.file_requests()), app.CHUNK_RETRIES + 2 - 1 + 2)

    def test_progress_is_kept_and_resume_finishes_after_failover_gives_up(self):
        from test_parallel_download import RetryAndResume
        served, lock = [0], threading.Lock()

        def behavior(p, h, rng, n):  # two chunks are delivered, then the peer stops sending data
            with lock:
                served[0] += 1
                good = served[0] <= 2
            if good:
                return ScriptedPeer.honest(p, h, rng, n)
            return RetryAndResume.cut(p, h, rng, n)

        peer = self.serve(behavior=behavior)
        with patch.object(app, "MAX_CHUNK", 40_000):
            ok, out = self.download(4)
        self.assertFalse(ok)
        self.assertIn("chunks kept", out)
        man = json.loads((self.dl / "sample.bin.pdl.json").read_text())
        self.assertEqual(len(man["done"]), 2)
        peer.behavior = ScriptedPeer.honest
        before = len(peer.file_requests())
        with patch.object(app, "MAX_CHUNK", 40_000):
            ok, _ = self.download(4)
        self.assertTrue(ok)
        total = len(app.chunk_ranges(SIZE, man["chunk"]))
        self.assertEqual(len(peer.file_requests()) - before, total - 2, "resume fetched only the missing chunks")
        self.assert_downloaded()

    def test_workers_are_gone_afterwards_even_after_failover(self):
        peer = self.serve()
        peer.socks.refuse = {identity(1), identity(3)}
        ok, _ = self.download(4)
        self.assertTrue(ok)
        deadline = time.time() + 3
        while [t for t in threading.enumerate() if t.name.startswith("torshare-dl-")] and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse([t for t in threading.enumerate() if t.name.startswith("torshare-dl-")])

    def setUp_clean(self):
        import shutil
        shutil.rmtree(self.home, ignore_errors=True)
        app.close_clients()


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=2)
