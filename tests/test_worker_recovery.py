"""Recovery from workers whose connection gets no response (experimental parallel mode).

Reproduces, deterministically, what the 2026-12-03 real-Tor benchmark showed (rush-20261203T151549Z.json, block 2): two
of four worker identities never received a SOCKS reply, every 4-worker download then waited for the 60 s connect
timeout, and the same delay recurred on every later download. The fake SOCKS proxy here holds those identities'
CONNECTs open with no reply ("silent"), refuses others, or answers late ("slow but valid"). Timeouts are scaled down so
the tests run quickly; the product defaults are checked separately.
"""
import contextlib
import io
import os
import threading
import time
from unittest.mock import patch

from peerfix import ScriptedPeer
from test_parallel_download import PAYLOAD, SIZE, ParBase
from test_security_regressions import ONION_B, ONION_C, app

CONNECT = 2.0  # scaled-down connect timeout for these tests


def identity(slot):
    return None if slot == 0 else f"torshare-{app.ISOLATION_NONCE}-{slot}"


def dl_threads():
    return [t for t in threading.enumerate() if t.name.startswith("torshare-dl-")]


class RecoveryBase(ParBase):
    def setUp(self):
        super().setUp()
        for p in (patch.object(app, "CONNECT_TIMEOUT", CONNECT), patch.object(app, "TAKEOVER_MIN", 0.3),
                  patch.object(app, "HEALTH_COOLDOWN", 60.0)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.wait_for_stragglers)

    def wait_for_stragglers(self, limit=CONNECT + 3):
        end = time.monotonic() + limit
        while dl_threads() and time.monotonic() < end:
            time.sleep(0.05)
        return dl_threads()

    def download(self, workers=4, peer=ONION_B):
        buf = io.StringIO()
        t0 = time.monotonic()
        with contextlib.redirect_stdout(buf):
            ok = app.download(peer, "sample.bin", parallel=workers)
        return ok, time.monotonic() - t0, buf.getvalue(), dict(app.LAST_PARALLEL_STATS)

    def fresh(self):
        import shutil
        shutil.rmtree(self.home, ignore_errors=True)
        app.close_clients()

    def users_since(self, socks, start):
        return [u for _, u in socks.connects[start:]]


class SilentWorkers(RecoveryBase):
    def test_two_silent_workers_over_consecutive_downloads(self):
        peer = self.serve()
        peer.socks.silent = {identity(2), identity(3)}
        # 1st download: the stuck chunks are taken over instead of waiting for the connect timeout
        ok, took, out, st = self.download()
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()
        self.assertLess(took, CONNECT, "the download waited for the unresponsive workers' timeout")
        self.assertGreaterEqual(len(st["takeovers"]), 2)
        self.assertEqual({t["from_slot"] for t in st["takeovers"]}, {2, 3})
        # 2nd and 3rd downloads in the same session: the paused identities are not used again
        for _ in range(2):
            self.fresh()
            mark = len(peer.socks.connects)
            ok, took, out, st = self.download()
            self.assertTrue(ok, out[-200:])
            self.assert_downloaded()
            self.assertLess(took, CONNECT)
            self.assertNotIn(2, st["identities"])
            self.assertNotIn(3, st["identities"])
            self.assertEqual(len(st["identities"]), 4, "spare identities keep four workers")
            self.assertEqual(st["takeovers"], [])
            used = self.users_since(peer.socks, mark)
            self.assertNotIn(identity(2), used)
            self.assertNotIn(identity(3), used)
            self.assertNotIn("paused", out, "spares replaced the paused identities, so the worker count is unchanged")
        self.assertEqual(self.wait_for_stragglers(), [], "requests still waiting must end on their own timeout")

    def test_recovery_after_the_fault_clears(self):
        peer = self.serve()
        peer.socks.silent = {identity(2), identity(3)}
        with patch.object(app, "HEALTH_COOLDOWN", 0.5):
            ok, *_ = self.download()
            self.assertTrue(ok)
            self.wait_for_stragglers()
            peer.socks.silent = set()  # the fault clears
            time.sleep(2.2)  # longer than the doubled pause (two failures: 0.5 s x 2)
            self.fresh()
            mark = len(peer.socks.connects)
            ok, took, out, st = self.download()
        self.assertTrue(ok)
        self.assert_downloaded()
        self.assertEqual(st["identities"], [0, 1, 2, 3], "paused identities are tried again after the pause")
        self.assertEqual(st["takeovers"], [])
        self.assertIn(identity(2), self.users_since(peer.socks, mark))
        self.assertFalse(app._paused(ONION_B, 2, time.monotonic()), "a success clears the pause")

    def test_all_workers_unavailable_fails_in_bounded_time(self):
        peer = self.serve()
        peer.close_after_list = True  # the listing works, then every new connection gets no reply
        peer.socks.allow_first = 1
        peer.socks.silent = {identity(s) for s in range(0, app.MAX_PARALLEL)}
        ok, took, out, st = self.download()
        self.assertFalse(ok)
        self.assertIn("run the same command to resume", out)
        self.assertLess(took, CONNECT * (app.CHUNK_RETRIES + 1) + 2, "bounded by the retry budget, not by the chunk count")
        self.assert_not_published()
        self.assertEqual(self.wait_for_stragglers(), [])
        attempts = len(peer.socks.connects) - 1
        self.assertLessEqual(attempts, app.CHUNK_RETRIES + 4 - 1 + 4 + app.TAKEOVERS_PER_CHUNK * 4)

    def test_multiple_simultaneous_faults(self):
        peer = self.serve()
        peer.socks.silent = {identity(1)}
        peer.socks.refuse = {identity(2)}
        peer.socks.delay = {identity(3): 0.8}
        ok, took, out, st = self.download()
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()
        self.assertLess(took, CONNECT)
        self.assertTrue(app._paused(ONION_B, 1, time.monotonic()))
        self.assertTrue(app._paused(ONION_B, 2, time.monotonic()))
        self.assertFalse(app._paused(ONION_B, 3, time.monotonic()), "a slow identity that answered is not paused")


class SlowButValid(RecoveryBase):
    def test_slow_connection_that_eventually_succeeds_is_not_cut_short(self):
        peer = self.serve()
        peer.socks.delay = {identity(1): 1.2}
        with patch.object(app, "TAKEOVER_MIN", 30.0):  # nobody takes over: the slow request must simply finish
            ok, took, out, st = self.download(workers=2)
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()
        self.assertEqual(st["takeovers"], [])
        self.assertIn(1, set(st["completed_by"].values()), "the slow identity delivered data")
        self.assertFalse(app._paused(ONION_B, 1, time.monotonic()))

    def test_slow_request_taken_over_is_not_written_and_identity_stays_usable(self):
        peer = self.serve()
        peer.socks.delay = {identity(2): 1.0}
        ok, took, out, st = self.download()
        self.assertTrue(ok)
        self.assert_downloaded()
        self.assertGreaterEqual(len(st["takeovers"]), 1)
        time.sleep(1.5)  # let the slow request answer and find it no longer owns its chunk
        self.assertGreaterEqual(app.LAST_PARALLEL_STATS["superseded"], 1)
        self.assertFalse(app._paused(ONION_B, 2, time.monotonic()), "it answered, so it is slow, not unresponsive")

    def test_unpatched_defaults(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("ts_defaults", app.__file__)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual((m.CONNECT_TIMEOUT, m.READ_TIMEOUT, m.PARALLEL), (60, 120, 1))
        self.assertGreaterEqual(m.TAKEOVER_MIN, 10)


class Reassignment(RecoveryBase):
    def test_chunks_are_written_exactly_once_without_overlap(self):
        peer = self.serve()
        peer.socks.silent = {identity(2)}
        peer.socks.delay = {identity(3): 0.6}
        writes, lock = [], threading.Lock()
        real = app._pwrite_all

        def spy(fd, data, pos):
            with lock:
                writes.append((pos, pos + len(data)))
            return real(fd, data, pos)

        with patch.object(app, "_pwrite_all", spy):
            ok, *_ = self.download()
            self.assertTrue(ok)
            time.sleep(1.0)  # the slow request answers after its chunk was taken over: it must not write
            self.wait_for_stragglers()
        self.assert_downloaded()
        writes.sort()
        self.assertEqual(writes[0][0], 0)
        self.assertEqual(writes[-1][1], SIZE)
        for (a1, b1), (a2, b2) in zip(writes, writes[1:]):
            self.assertEqual(a2, b1, "gap or overlapping write")
        st = app.LAST_PARALLEL_STATS
        self.assertEqual(sorted(st["completed_by"]), list(range(len(app.chunk_ranges(SIZE, app.plan_chunk_size(SIZE, 4))))))

    def test_takeovers_per_chunk_are_bounded(self):
        peer = self.serve()
        peer.socks.silent = {identity(s) for s in range(1, app.MAX_PARALLEL)}  # only the default identity works
        ok, took, out, st = self.download()
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()
        per = {}
        for t in st["takeovers"]:
            per[t["chunk"]] = per.get(t["chunk"], 0) + 1
        self.assertTrue(all(n <= app.TAKEOVERS_PER_CHUNK for n in per.values()), per)

    def test_resume_after_partial_failure_with_silent_workers(self):
        from test_parallel_download import RetryAndResume
        served, lock = [0], threading.Lock()

        def behavior(p, h, rng, n):
            with lock:
                served[0] += 1
                good = served[0] <= 3
            return ScriptedPeer.honest(p, h, rng, n) if good else RetryAndResume.cut(p, h, rng, n)

        peer = self.serve(behavior=behavior)
        peer.socks.silent = {identity(3)}
        ok, *_ = self.download()
        self.assertFalse(ok)
        self.assert_not_published()
        peer.behavior = ScriptedPeer.honest
        ok, took, out, st = self.download()
        self.assertTrue(ok, out[-200:])
        self.assert_downloaded()


class Isolation(RecoveryBase):
    def test_health_is_separate_per_peer(self):
        peer = self.serve()
        peer.socks.silent = {identity(2), identity(3)}
        ok, *_ = self.download(peer=ONION_B)
        self.assertTrue(ok)
        self.assertEqual(app.choose_slots(ONION_B, 4), [0, 1, 4, 5])
        self.assertEqual(app.choose_slots(ONION_C, 4), [0, 1, 2, 3], "another peer is not affected")

    def test_health_is_separate_per_proxy(self):
        app._note_unresponsive(ONION_B, 2)
        self.assertEqual(app.choose_slots(ONION_B, 4), [0, 1, 3, 4])
        with patch.object(app, "SOCKS_PORT", app.SOCKS_PORT + 1):
            self.assertEqual(app.choose_slots(ONION_B, 4), [0, 1, 2, 3], "a different Tor proxy is not affected")

    def test_health_state_and_pauses_are_bounded(self):
        for i in range(app.HEALTH_MAX_ENTRIES * 3):
            app._note_unresponsive(f"{i:056d}"[:56] + ".onion", 1 + i % 7)
        self.assertLessEqual(len(app._health), app.HEALTH_MAX_ENTRIES)
        for _ in range(30):
            app._note_unresponsive(ONION_B, 2)
        until = app._health[app._health_key(ONION_B, 2)]["until"]
        self.assertLessEqual(until - time.monotonic(), app.HEALTH_COOLDOWN_MAX + 0.1)

    def test_when_every_spare_is_paused_fewer_workers_are_used_and_the_default_always_takes_part(self):
        peer = self.serve()  # sets the proxy port; health is kept per proxy, so record pauses after this
        for slot in range(1, app.MAX_PARALLEL):
            app._note_unresponsive(ONION_B, slot)
        self.assertEqual(app.choose_slots(ONION_B, 4), [0])
        ok, took, out, st = self.download()
        self.assertTrue(ok)
        self.assert_downloaded()
        self.assertEqual(st["identities"], [0])
        self.assertIn("paused", out, "the user is told when fewer circuits are used")
        self.assertEqual(peer.socks.users().count(None), len(peer.socks.users()))

    def test_single_worker_default_never_uses_worker_health(self):
        self.assertEqual(app.PARALLEL, 1)
        peer = self.serve()
        for slot in range(0, app.MAX_PARALLEL):
            app._note_unresponsive(ONION_B, slot)
        ok, took, out, st = self.download(workers=1)
        self.assertTrue(ok)
        self.assert_downloaded()
        self.assertNotIn("paused", out)

    def test_routing_still_fails_closed_with_paused_identities(self):
        from test_security_regressions import Listener, free_port
        import socket as s
        dead = free_port()
        attempts, real = [], s.socket.connect

        def spy(sock, addr, *a, **k):
            attempts.append(addr)
            return real(sock, addr, *a, **k)

        with patch.object(app, "SOCKS_PORT", dead), patch.object(s.socket, "connect", spy):
            app._note_unresponsive(ONION_B, 1)  # health recorded for this (dead) proxy
            with self.assertRaises(Exception):
                app.download(ONION_B, "sample.bin", parallel=4)
        self.assertEqual(set(attempts), {("127.0.0.1", dead)})
        self.assertEqual(self.rogue.connections, 0)


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=2)
