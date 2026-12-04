"""Mid-body stalls in parallel downloads (found over real Tor: a 50 MiB download, Pi -> Mac, 4 workers).

One worker's 4 MiB chunk delivered about 61 KB after valid headers and then nothing; the request held its chunk
until the 120 s read timeout, because takeover only covered requests with no response at all. These tests use a
scripted peer that sends valid headers and part of a body, then stops. Clocks are scaled: the stall threshold is
0.4 s here (20 s by default) and the read timeout 6 s (120 s), so every expected outcome is far from both.
Synthetic data only; the fake SOCKS proxy stands in for Tor (routing, not anonymity, is what is checked).
"""
import contextlib
import io
import os
import threading
import time
import unittest
from unittest.mock import patch

from peerfix import ScriptedPeer, make_payload
from test_parallel_download import PAYLOAD, SIZE, ParBase
from test_security_regressions import ONION_B, app

STALL = 0.4
READ = 6.0
CONNECT = 2.0
CHUNK_AT = 40_000  # third 20 kB chunk of the 200 kB test file


def identity(slot):
    return None if slot == 0 else f"torshare-{app.ISOLATION_NONCE}-{slot}"


def dl_threads():
    return [t for t in threading.enumerate() if t.name.startswith("torshare-dl-") and t.is_alive()]


def wait_until(cond, limit):
    end = time.monotonic() + limit
    while not cond() and time.monotonic() < end:
        time.sleep(0.02)
    return cond()


def client_sockets_to(port):
    """TorShare's own open TCP sockets to the fake Tor SOCKS port (the test's server-side sockets are not counted)."""
    import socket
    n = 0
    d = "/proc/self/fd" if os.path.isdir("/proc/self/fd") else "/dev/fd"
    for name in os.listdir(d):
        try:
            dup = socket.fromfd(int(name), socket.AF_INET, socket.SOCK_STREAM)
        except (ValueError, OSError):
            continue
        try:
            n += dup.getpeername()[1] == port
        except OSError:
            pass
        finally:
            dup.close()  # closes the duplicate descriptor only
    return n


class StallPeer:
    """Behaviour: the first request for the chunk starting at `start` gets valid headers and `partial` body bytes,
    then nothing until `release` is set; then `after` = 'close' (end the connection), 'garbage' (wrong bytes for
    the rest) or 'correct' (the right rest). Requests for the rest of that chunk (takeovers) are counted, can
    release the stalled one ('release_on_takeover'), and can be altered ('takeover_answer'). Everything else is
    answered honestly. `trickle` = (piece size, gap s) sends the stalled chunk slowly instead of stalling."""

    def __init__(self, start=CHUNK_AT, partial=7000, after="close", trickle=None, release_on_takeover=False,
                 takeover_answer=None, size=SIZE, chunk=20_000):
        self.start, self.partial, self.after, self.trickle, self.chunk = start, partial, after, trickle, chunk
        self.release_on_takeover, self.takeover_answer, self.size = release_on_takeover, takeover_answer, size
        self.release, self.takeover = threading.Event(), threading.Event()
        self.stalled, self.takeover_ranges, self.stale_write_error = 0, [], None
        self.lock = threading.Lock()

    def reset(self):
        with self.lock:
            self.stalled, self.takeover_ranges = 0, []
        self.release.clear()
        self.takeover.clear()

    def headers(self, h, a, e, etag='"v1"', content_range=None):
        h.send_response(206)
        h.send_header("Content-Length", str(e - a + 1))
        h.send_header("Content-Range", content_range or f"bytes {a}-{e}/{self.size}")
        h.send_header("ETag", etag)
        h.end_headers()

    def __call__(self, p, h, rng, n):
        a, e = p.parse(rng, len(p.payload))
        with self.lock:
            first = a == self.start and not self.stalled
            if first:
                self.stalled += 1
            takeover = not first and self.start <= a < self.start + self.chunk  # any later request for this chunk
        if first:
            body = p.payload[a:e + 1]
            self.headers(h, a, e)
            if self.trickle:
                size, gap = self.trickle
                for k in range(0, len(body), size):
                    h.wfile.write(body[k:k + size])
                    h.wfile.flush()
                    time.sleep(gap)
                return
            h.wfile.write(body[:self.partial])
            h.wfile.flush()
            self.release.wait(10)
            try:
                if self.after == "garbage":
                    h.wfile.write(bytes(len(body) - self.partial))
                elif self.after == "correct":
                    h.wfile.write(body[self.partial:])
                h.wfile.flush()
            except OSError as exc:  # the client shut its end down (cancelled): expected
                self.stale_write_error = type(exc).__name__
            h.close_connection = True
            return
        if takeover:
            with self.lock:
                self.takeover_ranges.append((a, e))
            self.takeover.set()
            if self.release_on_takeover:
                self.release.set()
            if self.takeover_answer:
                return self.takeover_answer(self, p, h, a, e)
        ScriptedPeer.honest(p, h, rng, n)


class StallBase(ParBase):
    def setUp(self):
        super().setUp()
        for p in (patch.object(app, "STALL_MIN", STALL), patch.object(app, "READ_TIMEOUT", READ),
                  patch.object(app, "CONNECT_TIMEOUT", CONNECT), patch.object(app, "TAKEOVER_MIN", 0.3)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: wait_until(lambda: not dl_threads(), READ + 2))

    def stall_peer(self, payload=PAYLOAD, **kw):
        sp = StallPeer(size=len(payload), **kw)
        self.addCleanup(sp.release.set)  # never leave a scripted server thread waiting
        peer = self.serve(payload=payload, behavior=sp)
        return sp, peer

    def download(self, workers=4):
        buf = io.StringIO()
        t0 = time.monotonic()
        with contextlib.redirect_stdout(buf):
            ok = app.download(ONION_B, "sample.bin", parallel=workers)
        return ok, time.monotonic() - t0, buf.getvalue(), dict(app.LAST_PARALLEL_STATS)

    def fresh(self):
        import shutil  # under the test-only retention shim this keeps the folder (see run_tests_isolated.sh)
        shutil.rmtree(self.home, ignore_errors=True)
        app.close_clients()


class MidBodyStall(StallBase):
    def test_headers_then_partial_data_then_stall_is_taken_over_from_the_written_position(self):
        sp, peer = self.stall_peer()
        ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assert_downloaded()
        self.assertLess(elapsed, 3.0, "must not wait for the read timeout")
        stalls = [t for t in st["takeovers"] if t["reason"] == "stalled"]
        self.assertEqual(len(stalls), 1, st["takeovers"])
        self.assertEqual(stalls[0]["resume_offset"], 7000, "bytes already written must not be fetched again")
        self.assertEqual(sp.takeover_ranges, [(CHUNK_AT + 7000, CHUNK_AT + 19_999)])
        self.assertEqual(st["cancelled"], 1)
        self.assertTrue(wait_until(lambda: not dl_threads(), 1.5), "the cancelled request's thread must end at once")
        self.assertEqual(app.leftover_workers(), 0)
        self.assertEqual(self.rogue.connections, 0, "no direct or env-proxy connection")
        self.assertEqual({h for h, _ in peer.socks.connects}, {ONION_B})

    def test_the_real_case_61254_bytes_of_a_larger_chunk(self):
        big = make_payload(400_000, seed=21)
        with patch.object(app, "MAX_CHUNK", 100_000):
            sp, peer = self.stall_peer(payload=big, start=100_000, partial=61_254, chunk=100_000)
            ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assert_downloaded(big)
        self.assertLess(elapsed, 3.0)
        self.assertEqual([t["resume_offset"] for t in st["takeovers"] if t["reason"] == "stalled"], [61_254])
        self.assertEqual(sp.takeover_ranges, [(161_254, 199_999)])

    def test_stale_worker_resuming_late_cannot_write_or_complete(self):
        # cancellation unavailable (e.g. other urllib3 internals): the stalled request lives on and later sends
        # wrong bytes after ownership moved; none may reach the file
        with patch.object(app, "_response_socket", lambda r: None):
            sp, peer = self.stall_peer(after="garbage", release_on_takeover=True)
            ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assert_downloaded()  # the garbage would break the final SHA-256 if any of it were written
        self.assertEqual(st["cancelled"], 0)
        self.assertTrue(wait_until(lambda: app.LAST_PARALLEL_STATS.get("superseded", 0) >= 1, 3))
        self.assertGreater(app.LAST_PARALLEL_STATS["discarded_bytes"], 0, "late bytes are read and dropped")

    def test_without_cancellation_the_stalled_request_is_a_bounded_leftover(self):
        with patch.object(app, "_response_socket", lambda r: None):
            sp, peer = self.stall_peer(after="close")
            ok, elapsed, out, st = self.download()
            self.assertTrue(ok, out)
            self.assertLess(elapsed, 3.0)
            self.assertEqual(st["stragglers_at_finish"], 1)
            self.assertEqual(app.leftover_workers(), 1)
            sp.release.set()  # the peer finally ends the stalled response: the thread exits, nothing is written
            self.assertTrue(wait_until(lambda: not dl_threads(), 3))
        self.assertEqual(app.leftover_workers(), 0)
        self.assert_downloaded()

    def test_stalled_takeover_with_changed_etag_is_refused(self):
        def changed(sp, p, h, a, e):
            sp.headers(h, a, e, etag='"v2"')
            h.wfile.write(p.payload[a:e + 1])
        sp, peer = self.stall_peer(takeover_answer=changed)
        ok, _, out, st = self.download()
        self.assertFalse(ok)
        self.assertIn("file changed on the peer", out)
        self.assert_not_published()
        self.assertFalse((self.dl / "sample.bin.pdl").exists(), "inconsistent partial data is discarded")

    def test_stalled_takeover_answered_with_the_wrong_range_is_refused(self):
        def wrong(sp, p, h, a, e):
            sp.headers(h, a, e, content_range=f"bytes {CHUNK_AT}-{e}/{SIZE}")
            h.wfile.write(p.payload[a:e + 1])
        sp, peer = self.stall_peer(takeover_answer=wrong)
        ok, _, out, st = self.download()
        self.assertFalse(ok)
        self.assertIn("different byte range", out)
        self.assert_not_published()

    def test_corrupt_bytes_after_a_takeover_fail_the_final_checksum(self):
        def corrupt(sp, p, h, a, e):
            sp.headers(h, a, e)
            h.wfile.write(bytes(e - a + 1))
        sp, peer = self.stall_peer(takeover_answer=corrupt)
        ok, _, out, st = self.download()
        self.assertFalse(ok)
        self.assertIn("hash mismatch", out)
        self.assert_not_published()

    def test_interrupted_after_a_stall_then_resume_fetches_the_whole_unfinished_chunk(self):
        def cut(sp, p, h, a, e):
            sp.headers(h, a, e)
            h.wfile.write(p.payload[a:a + 100])
            h.wfile.flush()
            h.close_connection = True
        with patch.object(app, "CHUNK_RETRIES", 2):
            sp, peer = self.stall_peer(takeover_answer=cut)
            ok, _, out, st = self.download()
        self.assertFalse(ok)
        self.assertIn("run the same command to resume", out)
        self.assert_not_published()
        sp.takeover_answer, sp.start = None, -1  # healthy peer now
        before = len(peer.file_requests())
        ok, _, out, st = self.download()
        self.assertTrue(ok, out)
        new = self.ranges_requested(peer)[before:]
        self.assertIn((CHUNK_AT, CHUNK_AT + 19_999), new, "the unfinished chunk is refetched from its start")
        self.assertEqual(len(new), 1, f"completed chunks must not be fetched again: {new}")
        self.assert_downloaded()

    def test_takeovers_per_chunk_stay_bounded_when_every_replacement_stalls_too(self):
        def stall_again(sp, p, h, a, e):
            sp.headers(h, a, e)
            h.wfile.write(p.payload[a:a + 50])
            h.wfile.flush()
            sp.release.wait(3)
            h.close_connection = True
        with patch.object(app, "CHUNK_RETRIES", 2), patch.object(app, "READ_TIMEOUT", 2.0):
            sp, peer = self.stall_peer(takeover_answer=stall_again)
            ok, elapsed, out, st = self.download()
        sp.release.set()
        stalls = [t for t in st["takeovers"] if t["reason"] == "stalled"]
        self.assertLessEqual(len(stalls), app.TAKEOVERS_PER_CHUNK)
        self.assertLessEqual(len(sp.takeover_ranges), app.TAKEOVERS_PER_CHUNK + app.CHUNK_RETRIES)
        self.assertLess(elapsed, 2.0 * (app.CHUNK_RETRIES + 2), "bounded even when every attempt stalls")


class SlowButProgressing(StallBase):
    def test_trickle_of_small_pieces_is_not_a_stall(self):
        # 500-byte pieces every 50 ms: a 20 kB chunk takes 2 s, five times the stall threshold, but bytes keep coming
        sp, peer = self.stall_peer(trickle=(500, 0.05))
        ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assert_downloaded()
        self.assertEqual(st["stall_takeovers"], 0, st["takeovers"])
        self.assertEqual(sp.takeover_ranges, [])
        self.assertGreaterEqual(elapsed, 1.9)

    def test_long_but_valid_gaps_raise_the_threshold(self):
        # 2 kB every 0.25 s: each gap is below 0.4 s, and the threshold grows to 4 x 0.25 s
        sp, peer = self.stall_peer(trickle=(2000, 0.25))
        ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assertEqual(st["stall_takeovers"], 0, st["takeovers"])
        self.assert_downloaded()

    def test_reading_in_whole_64k_pieces_would_misjudge_the_same_trickle(self):
        # Why read1 is used: with iter_content(64 KiB) nothing is seen until the whole 20 kB chunk has arrived,
        # so the same valid trickle looks like a stall. This documents the hazard; the default does not have it.
        with patch.object(app, "_body_pieces", lambda r: r.iter_content(app.CHUNK)):
            sp, peer = self.stall_peer(trickle=(500, 0.05))
            ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assertGreaterEqual(st["stall_takeovers"], 1)

    def test_no_response_takeover_still_refetches_the_whole_chunk(self):
        peer = self.serve()
        peer.socks.silent = {identity(2)}
        ok, elapsed, out, st = self.download()
        self.assertTrue(ok, out)
        self.assert_downloaded()
        quiet = [t for t in st["takeovers"] if t["reason"] == "no response"]
        self.assertTrue(quiet)
        self.assertTrue(all(t["resume_offset"] == 0 for t in quiet))


class Leftovers(StallBase):
    def test_repeated_downloads_leave_no_threads_sockets_or_files_behind(self):
        sp, peer = self.stall_peer()
        peer.socks.silent = {identity(3)}  # one identity never gets a SOCKS reply (Tor stuck building a circuit)
        app.close_clients()
        seen = []
        for k in range(4):
            self.fresh()
            sp.reset()
            ok, elapsed, out, st = self.download()
            self.assertTrue(ok, out)
            self.assert_downloaded()
            seen.append((st["stragglers_at_finish"], st["earlier_leftovers"], st["cancelled"], len(dl_threads()),
                         client_sockets_to(peer.socks.port)))
            self.assertLessEqual(seen[-1][4], app.MAX_LIVE_WORKERS + app.MAX_PARALLEL, seen)
            self.assertLessEqual(len(dl_threads()), app.MAX_LIVE_WORKERS)
            self.assertEqual(st["cancelled"], 1, "each download cancels its own stalled request")
        self.assertTrue(wait_until(lambda: not dl_threads(), CONNECT + 2), seen)
        self.assertEqual(app.leftover_workers(), 0)
        sp.release.set()  # let the scripted peer end the stalled responses it is still holding (server side)
        app.close_clients()
        self.assertTrue(wait_until(lambda: client_sockets_to(peer.socks.port) == 0, 2), client_sockets_to(peer.socks.port))
        self.assertEqual(self.rogue.connections, 0)

    def test_leftovers_from_earlier_downloads_limit_new_workers(self):
        peer = self.serve()
        peer.socks.silent = {identity(s) for s in range(1, 8)}  # only the default identity ever answers
        with patch.object(app, "MAX_LIVE_WORKERS", 5), patch.object(app, "CONNECT_TIMEOUT", 4.0):
            ok, _, out, st1 = self.download()
            self.assertTrue(ok, out)
            self.assertEqual(st1["stragglers_at_finish"], 3)
            self.fresh()
            ok, _, out, st2 = self.download()
            self.assertTrue(ok, out)
        self.assertEqual(st2["earlier_leftovers"], 3)
        self.assertTrue(st2["workers_limited_by_leftovers"])
        self.assertLessEqual(st2["workers"], 2)
        self.assertIn("still waiting for Tor", out)
        self.assertTrue(wait_until(lambda: not dl_threads(), 4.0 + 2))


class Defaults(unittest.TestCase):
    def test_real_defaults(self):
        self.assertEqual((app.STALL_MIN, app.STALL_FACTOR, app.TAKEOVERS_PER_CHUNK, app.MAX_LIVE_WORKERS),
                         (20.0, 4.0, 2, 2 * app.MAX_PARALLEL))
        self.assertEqual((app.CONNECT_TIMEOUT, app.READ_TIMEOUT, app.PARALLEL), (60, 120, 1))


if __name__ == "__main__":
    unittest.main()
