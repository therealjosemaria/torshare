"""Hash integrity on coarse-timestamp filesystems.

Found on a Raspberry Pi (ext4): a same-size file rewritten within one timestamp tick kept the same
(path, mtime, size) key, so a cached hash was returned for different content. These tests force the
colliding timestamps with os.utime, so they fail on any filesystem if the cache is reintroduced.
"""
import hashlib
import os
import time
import unittest
from unittest.mock import patch

from test_security_regressions import Base, app


class ClientVerificationIsNeverCached(Base):
    def test_same_size_same_mtime_rewrite_gets_a_fresh_hash(self):
        f = self.root / "x.pdl"
        good, stale = b"G" * 4096, b"\xaa" * 4096
        f.write_bytes(good)
        st = f.stat()
        self.assertEqual(app.sha256_file(f), hashlib.sha256(good).hexdigest())
        f.write_bytes(stale)
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))  # identical timestamp, identical size
        self.assertEqual(f.stat().st_size, st.st_size)
        self.assertEqual(app.sha256_file(f), hashlib.sha256(stale).hexdigest())

    def test_repeated_calls_always_read_the_file(self):
        f = self.root / "y.part"
        f.write_bytes(b"1" * 100)
        opened = []
        real_open = open

        def spy(path, *a, **k):
            if str(path) == str(f):
                opened.append(1)
            return real_open(path, *a, **k)

        with patch("builtins.open", spy):
            app.sha256_file(f)
            app.sha256_file(f)
        self.assertEqual(len(opened), 2)

    def test_stale_bytes_are_not_published_as_verified(self):
        """End to end: a leftover same-size, same-mtime file must fail the checksum, not be accepted."""
        meta = {"sha256": hashlib.sha256(b"G" * 4096).hexdigest()}
        part, dest = self.root / "sample.bin.pdl", self.root / "sample.bin"
        part.write_bytes(b"G" * 4096)
        st = part.stat()
        self.assertTrue(app._finish(part, dest, meta))  # genuine file: accepted
        part.write_bytes(b"\xaa" * 4096)
        os.utime(part, ns=(st.st_atime_ns, st.st_mtime_ns))
        dest.unlink()
        self.assertFalse(app._finish(part, dest, meta))  # same size and mtime, wrong bytes: rejected
        self.assertFalse(dest.exists())
        self.assertFalse(part.exists())


class ServerListingCacheIsNotRacy(Base):
    def setUp(self):
        super().setUp()
        self.f = self.share / "r.bin"

    def listed(self):
        return {e["name"]: e["sha256"] for e in app.list_shared()}["r.bin"]

    def test_recently_modified_file_is_never_served_a_stale_hash(self):
        self.f.write_bytes(b"A" * 1000)
        st = self.f.stat()
        h1 = self.listed()
        self.f.write_bytes(b"B" * 1000)
        os.utime(self.f, ns=(st.st_atime_ns, st.st_mtime_ns))  # same inode, size and mtime
        self.assertEqual(self.listed(), hashlib.sha256(b"B" * 1000).hexdigest())
        self.assertNotEqual(self.listed(), h1)

    def test_settled_file_is_cached(self):
        self.f.write_bytes(b"A" * 1000)
        old = time.time_ns() - 60_000_000_000
        os.utime(self.f, ns=(old, old))
        calls = []
        real = app.sha256_fd
        with patch.object(app, "sha256_fd", lambda fd, st: (calls.append(1) if st.st_size == 1000 else None, real(fd, st))[1]):
            self.listed()
            self.listed()
        self.assertEqual(len(calls), 1, "a file unchanged for a minute should be hashed once")

    def test_recent_file_is_rehashed_each_time(self):
        self.f.write_bytes(b"A" * 1000)
        calls = []
        real = app.sha256_fd
        with patch.object(app, "sha256_fd", lambda fd, st: (calls.append(1) if st.st_size == 1000 else None, real(fd, st))[1]):
            self.listed()
            self.listed()
        self.assertEqual(len(calls), 2)

    def test_future_modification_time_is_not_trusted(self):
        self.f.write_bytes(b"A" * 1000)
        future = time.time_ns() + 3600_000_000_000
        os.utime(self.f, ns=(future, future))
        calls = []
        real = app.sha256_fd
        with patch.object(app, "sha256_fd", lambda fd, st: (calls.append(1) if st.st_size == 1000 else None, real(fd, st))[1]):
            self.listed()
            self.listed()
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
