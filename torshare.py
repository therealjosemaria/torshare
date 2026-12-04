#!/usr/bin/env python3
"""torshare: a small peer-to-peer file-sharing app that runs over Tor onion services.

Each peer runs a tiny HTTP server, exposed only as a Tor onion service, and reaches
other peers only through Tor. Peers are identified by their .onion address. Discovery
works by adding one known peer and then asking peers for the peers they know.
Anyone who has your address can list and download your shared files.
Share only files you own or have the right to share.
"""
import argparse
import collections
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import shutil
import socket
import stat
import sys
import threading
import time
from urllib.parse import quote, unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from stem.control import Controller
from stem.process import launch_tor_with_config
from urllib3.exceptions import DecodeError, ProtocolError, ReadTimeoutError
from urllib3.util.retry import Retry

HOME = Path(os.environ.get("TORSHARE_HOME", Path.home() / ".torshare"))
SOCKS_PORT = 9250
CONTROL_PORT = 9251
ONION_RE = re.compile(r"^[a-z2-7]{56}\.onion$")
CHUNK = 64 * 1024

state = {"share": None, "me": None, "peers": set(), "hashes": {}}
lock = threading.Lock()
RACY_NS = 2_000_000_000  # see list_shared: do not cache hashes of recently modified files


# ---------- shared files ----------
def safe_name(name: str) -> bool:
    """A servable name is a single, non-hidden path component."""
    return (
        bool(name)
        and name not in (".", "..")
        and not name.startswith(".")
        and "/" not in name
        and "\\" not in name
        and "\0" not in name
    )


def open_shared(name: str):
    """Open a regular file directly inside the share, or return None.

    O_NOFOLLOW refuses a symlink as the final component, and the checks run on
    the opened descriptor (fstat), so a file swapped for a symlink or a
    non-regular file between listing and opening cannot be served.
    O_NONBLOCK stops a swapped-in FIFO from hanging the open.
    """
    if not safe_name(name):
        return None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(os.path.join(state["share"], name), flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            return None
    except OSError:
        os.close(fd)
        return None
    return fd, st


def sha256_fd(fd: int, st) -> str:
    h = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    remaining = st.st_size
    while remaining > 0:
        chunk = os.read(fd, min(CHUNK, remaining))
        if not chunk:
            break
        h.update(chunk)
        remaining -= len(chunk)
    return h.hexdigest()


def sha256_file(path: Path) -> str:
    """Hash a file straight from disk.

    Deliberately uncached. This is the integrity gate for downloads, and a cache keyed by
    (path, mtime, size) can return a stale hash when a same-size file is rewritten within one
    timestamp tick, which is common on filesystems with coarse timestamps (ext4 on Linux,
    FAT, HFS+). The cached listing hashes on the server side use sha256_fd below instead.
    """
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def list_shared():
    out = []
    with os.scandir(state["share"]) as it:
        names = sorted(e.name for e in it)
    for name in names:
        opened = open_shared(name)  # skips symlinks, directories, hidden names
        if opened is None:
            continue
        fd, st = opened
        try:
            key = (name, st.st_ino, st.st_mtime_ns, st.st_size)
            with lock:
                digest = state["hashes"].get(key)
            if digest is None:
                digest = sha256_fd(fd, st)
                # Remember the hash only for files last modified more than RACY_NS ago. A file changed
                # within the filesystem's timestamp granularity keeps the same (ino, mtime, size) key,
                # so caching it could advertise a stale hash after a same-size rewrite. A modification
                # time in the future is never trusted either.
                if time.time_ns() - st.st_mtime_ns > RACY_NS:
                    with lock:
                        state["hashes"][key] = digest
            out.append({"name": name, "size": st.st_size, "sha256": digest})
        finally:
            os.close(fd)
    return out


# ---------- byte ranges ----------
class RangeError(ValueError):
    """The Range header cannot be served; answered with 416 and `bytes */size`."""


_RANGE_HEADER = re.compile(r"\s*([^=\s]+)\s*=(.*)", re.S)
_RANGE_SPEC = re.compile(r"(\d{1,18})?-(\d{1,18})?")  # 18 digits: far beyond any file, still bounded


def parse_range(header, size):
    """Interpret a Range header for a representation of `size` bytes.

    Returns None when the header is absent or names a unit other than `bytes`
    (RFC 9110: such a header is ignored and the full file is sent), or an
    inclusive (first, last) pair to send as 206.

    Raises RangeError (-> 416) for everything else, so a client that asked for
    a bounded chunk can never be handed a different or overlapping span:
      * malformed syntax, e.g. "bytes=", "bytes=-", "bytes=a-b", "bytes=5-2"
      * more than one range ("bytes=0-1,5-6"): multipart/byteranges is not supported
      * unsatisfiable: first byte >= size, "-0", or any range on an empty file
    A last byte past the end is clamped to size-1; a suffix longer than the
    file yields the whole file.
    """
    if header is None:
        return None
    m = _RANGE_HEADER.fullmatch(header)
    if not m:
        raise RangeError("malformed Range")
    if m.group(1).lower() != "bytes":
        return None
    spec = m.group(2).strip()
    if "," in spec:
        raise RangeError("multiple ranges are not supported")
    m = _RANGE_SPEC.fullmatch(spec)
    if not m or (m.group(1) is None and m.group(2) is None):
        raise RangeError("malformed byte range")
    first, last = m.groups()
    if first is None:  # suffix: the final N bytes
        n = int(last)
        if n == 0 or size == 0:
            raise RangeError("unsatisfiable suffix")
        return max(0, size - n), size - 1
    start = int(first)
    end = size - 1 if last is None else int(last)
    if last is not None and end < start:
        raise RangeError("last byte before first byte")
    if start >= size:
        raise RangeError("range starts past end of file")
    return start, min(end, size - 1)


_ETAG_KEY = os.urandom(16)  # per process: the tag is opaque and reveals no inode or timestamp


def etag_for(st) -> str:
    ident = f"{st.st_dev}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}".encode()
    return '"' + hmac.new(_ETAG_KEY, ident, hashlib.sha256).hexdigest()[:32] + '"'


# ---------- server ----------
class Handler(BaseHTTPRequestHandler):
    # HTTP/1.1 persistent connections. Every response below carries an exact
    # Content-Length, so the client can tell where each body ends. An idle
    # connection is dropped after `timeout` seconds so threads are not held.
    protocol_version = "HTTP/1.1"
    timeout = 120
    disable_nagle_algorithm = True  # header and body are separate small writes

    def log_message(self, *a):  # no logging: avoid recording peer activity
        pass

    def handle(self):
        # A peer resetting or abandoning a kept-alive connection is routine.
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def _json(self, obj, code=200, headers=()):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":  # HEAD gets the same headers, never a body
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        # We never read request bodies. If one is announced, answer and close,
        # otherwise its bytes would be parsed as the next request.
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0").strip() not in ("", "0"):
            self.close_connection = True
        if self.path == "/list":
            return self._json(list_shared())
        if self.path == "/peers":
            with lock:
                return self._json(sorted(state["peers"] | {state["me"]}))
        if self.path.startswith("/file/"):
            return self._file(unquote(self.path[6:]))
        self._json({"error": "not found"}, 404)

    def _file(self, name):
        opened = open_shared(name)
        if opened is None:
            return self._json({"error": "not found"}, 404)
        fd, st = opened
        try:
            size = st.st_size
            ranges = self.headers.get_all("Range") or []
            try:
                if len(ranges) > 1:
                    raise RangeError("repeated Range header")
                span = parse_range(ranges[0] if ranges else None, size)
            except RangeError:
                return self._json({"error": "bad range"}, 416, [("Content-Range", f"bytes */{size}")])
            first, last = span if span else (0, size - 1)
            length = last - first + 1 if size else 0
            self.send_response(206 if span else 200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", etag_for(st))
            if span:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                os.lseek(fd, first, os.SEEK_SET)
                remaining = length  # never send more than Content-Length
                while remaining > 0:
                    chunk = os.read(fd, min(CHUNK, remaining))
                    if not chunk:  # file shrank while serving
                        self.close_connection = True
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
        finally:
            os.close(fd)


# ---------- tor ----------
def start_tor():
    if not shutil.which("tor"):
        hint = "brew install tor" if sys.platform == "darwin" else "sudo apt install tor (Debian, Ubuntu, Raspberry Pi OS)"
        raise SystemExit(f"tor not found on PATH. Install it ({hint}).")
    data = HOME / "tor-data"
    data.mkdir(parents=True, exist_ok=True)
    print("Starting Tor (may take a minute)...")
    proc = launch_tor_with_config(
        config={
            "SocksPort": f"{SOCKS_PORT} {SOCKS_FLAGS}",
            "ControlPort": str(CONTROL_PORT),
            "DataDirectory": str(data),
            "CookieAuthentication": "1",
        },
        take_ownership=True,
        init_msg_handler=lambda l: print("  " + l) if "Bootstrapped" in l else None,
    )
    ctl = Controller.from_port(port=CONTROL_PORT)
    ctl.authenticate()
    return proc, ctl


def publish(ctl, local_port):
    keyfile = HOME / "onion.key"
    if keyfile.exists():
        ktype, kcontent = keyfile.read_text().split(":", 1)
    else:
        ktype, kcontent = "NEW", "ED25519-V3"
    print("Publishing onion service...")
    svc = ctl.create_ephemeral_hidden_service(
        {80: local_port}, key_type=ktype, key_content=kcontent, await_publication=True
    )
    if svc.private_key:
        keyfile.write_text(f"{svc.private_key_type}:{svc.private_key}")
        os.chmod(keyfile, stat.S_IRUSR | stat.S_IWUSR)
    return svc.service_id + ".onion"


# ---------- client ----------
SOCKS_FLAGS = "IsolateSOCKSAuth"  # Tor: streams with different SOCKS credentials use different circuits
MAX_PARALLEL = 8
MAX_CLIENTS = 16
ISOLATION_NONCE = secrets.token_hex(8)  # per process: parallel workers get stable, unlinkable-to-other-runs credentials
_clients = collections.OrderedDict()  # (onion, socks_port, isolation) -> Session, least recently used first
_clients_lock = threading.Lock()


def _proxy_url(isolation=None):
    """socks5h URL for the local Tor. A worker slot adds SOCKS credentials, which Tor
    treats as a separate isolation group (IsolateSOCKSAuth), i.e. its own circuits.
    The credentials are labels for Tor, not secrets, and never leave the machine."""
    auth = f"torshare-{ISOLATION_NONCE}-{isolation}:x@" if isolation is not None else ""
    return f"socks5h://{auth}127.0.0.1:{SOCKS_PORT}"


def session(isolation=None):
    s = requests.Session()
    s.trust_env = False  # ignore HTTP(S)_PROXY, ALL_PROXY, NO_PROXY, .netrc, CA env vars
    s.headers["Accept-Encoding"] = "identity"  # never let a transfer be re-encoded: lengths must match bytes
    # One retry for idempotent GETs on a stale kept-alive connection. Never
    # for connect errors, so a dead Tor proxy fails at once. The retry uses
    # the same proxy; there is no direct path.
    retry = Retry(total=1, connect=0, read=1, status=0, other=0, redirect=0,
                  allowed_methods=frozenset({"GET"}), raise_on_status=False)
    adapter = HTTPAdapter(max_retries=retry, pool_connections=1, pool_maxsize=MAX_PARALLEL)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    s.proxies = {k: _proxy_url(isolation) for k in ("http", "https")}
    return s


def _client(onion, isolation=None):
    """One persistent session per peer (and per Tor SOCKS port).

    A peer's connections and cookies are never shared with another peer. The
    cache is bounded; the least recently used session is closed first.
    """
    key = (onion, SOCKS_PORT, isolation)
    evicted = []
    with _clients_lock:
        s = _clients.get(key)
        if s is None:
            s = _clients[key] = session(isolation)
        _clients.move_to_end(key)
        while len(_clients) > MAX_CLIENTS:
            evicted.append(_clients.popitem(last=False)[1])
    for old in evicted:
        old.close()
    return s


def close_clients():
    with _clients_lock:
        old = list(_clients.values())
        _clients.clear()
    for s in old:
        s.close()


def get(onion, path, isolation=None, **kw):
    """GET http://<onion><path> through the Tor SOCKS proxy only.

    Fails closed: if the proxy is unreachable the request raises; it never
    falls back to a direct connection. Only v3 onion hosts are accepted and
    redirects are not followed, so a peer cannot steer us to another host.
    Requests to one peer reuse one persistent connection. With stream=True the
    caller must read the body to the end or close the response.
    """
    if not isinstance(onion, str) or not ONION_RE.match(onion):
        raise ValueError("invalid v3 onion address")
    if not path.startswith("/"):
        raise ValueError("path must start with /")
    if isolation is not None and not (type(isolation) is int and 0 <= isolation < MAX_PARALLEL):
        raise ValueError("invalid isolation slot")
    kw.pop("proxies", None)
    kw.pop("allow_redirects", None)
    return _client(onion, isolation).get(
        f"http://{onion}{path}",
        timeout=kw.pop("timeout", 60),
        allow_redirects=False,
        **kw,
    )


def save_peers():
    (HOME / "peers.json").write_text(json.dumps(sorted(state["peers"])))


def add_peer(onion):
    onion = onion.strip().lower()
    if not ONION_RE.match(onion):
        print("invalid v3 onion address")
        return False
    if onion != state["me"]:
        with lock:
            state["peers"].add(onion)
        save_peers()
    return True


def discover():
    """Ask every known peer for its peers (one hop of gossip)."""
    found = 0
    for peer in list(state["peers"]):
        try:
            for p in get(peer, "/peers", timeout=45).json():
                if ONION_RE.match(p) and p != state["me"] and p not in state["peers"]:
                    with lock:
                        state["peers"].add(p)
                    found += 1
        except Exception as e:
            print(f"  {peer[:12]}...: unreachable ({type(e).__name__})")
    save_peers()
    print(f"discovered {found} new peer(s); {len(state['peers'])} known")


def search(term):
    term = term.lower()
    for peer in sorted(state["peers"]):
        try:
            for f in get(peer, "/list").json():
                if term in f["name"].lower():
                    print(f"  {peer}  {f['name']}  ({f['size']} bytes)  {f['sha256'][:12]}")
        except Exception as e:
            print(f"  {peer[:12]}...: unreachable ({type(e).__name__})")


META_TIMEOUT = 60  # seconds for one file-list request (unchanged default)
META_ATTEMPTS = 2  # at most one retry of the file list, and only after a transient Tor/SOCKS failure
META_RETRY_WINDOW = 90.0  # no new attempt starts later than this after the first one began
META_RETRY_DELAY = 2.0
LAST_META_STATS = {}  # facts about the most recent file-list lookup, for tests and diagnostics


def _local_proxy_unreachable(exc):
    """The local Tor SOCKS port itself is down or refused us: no retry can help, and there is no other route."""
    if isinstance(exc, requests.exceptions.ProxyError):
        return True
    text = str(exc).lower()
    if "error connecting to socks" in text or ("127.0.0.1" in text and "refused" in text):
        return True
    # urllib3 reports an OS error while reaching the proxy as "[Errno N] ..."; Tor's own SOCKS replies read
    # "0x01: General SOCKS server failure", "0x06: TTL expired" and so on.
    return re.search(r"\[errno \d+\] connection refused", text) is not None


def _transient_tor_error(exc):
    """True only for network failures on the way through Tor that a new attempt may not meet again: Tor's SOCKS
    reply reporting a circuit, introduction or rendezvous failure, a connect or read timeout, or a connection that
    broke mid-answer. False when the local Tor proxy is unreachable, and for every answer the peer actually gave
    (an HTTP status, unreadable JSON, invalid metadata), which are never retried."""
    if _local_proxy_unreachable(exc):
        return False
    if isinstance(exc, (requests.exceptions.JSONDecodeError, requests.exceptions.InvalidJSONError)):
        return False
    return isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout,
                            requests.exceptions.ChunkedEncodingError))


def fetch_meta(peer, name):
    """Look up `name` in the peer's /list and validate what the peer claims.

    A transient Tor/SOCKS failure gets at most one more attempt (META_ATTEMPTS), started only within
    META_RETRY_WINDOW of the first. Same proxy, same identity, no direct path. Anything the peer answered is final."""
    t0 = time.monotonic()
    LAST_META_STATS.clear()
    LAST_META_STATS.update(attempts=0, retried_after=[])
    while True:
        LAST_META_STATS["attempts"] += 1
        try:
            with get(peer, "/list", timeout=META_TIMEOUT) as r:
                if r.status_code != 200:
                    print(f"error: HTTP {r.status_code}")
                    return None
                listing = r.json()
            break
        except requests.RequestException as e:
            if (not _transient_tor_error(e) or LAST_META_STATS["attempts"] >= META_ATTEMPTS
                    or time.monotonic() - t0 >= META_RETRY_WINDOW):
                raise
            LAST_META_STATS["retried_after"].append(type(e).__name__)
            print(f"  could not get the file list over Tor ({type(e).__name__}); trying once more")
            time.sleep(META_RETRY_DELAY)
    for f in listing if isinstance(listing, list) else []:
        if isinstance(f, dict) and f.get("name") == name:
            size, digest = f.get("size"), f.get("sha256")
            if (isinstance(size, int) and not isinstance(size, bool) and size >= 0
                    and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)):
                return {"name": name, "size": size, "sha256": digest}
            print("peer sent invalid metadata for this file")
            return None
    print("file not found on peer")
    return None


def _download_sequential(peer, name, meta, dest, part):
    """One stream. Resumes from an existing .part; the final checksum covers the whole file."""
    size = meta["size"]
    have = part.stat().st_size if part.exists() else 0
    if have > size:  # not a prefix of this file
        part.unlink()
        have = 0
    if have < size:
        # Ask for exactly the bytes still missing.
        headers = {"Range": f"bytes={have}-{size - 1}"} if have else {}
        with get(peer, "/file/" + quote(name, safe=""), headers=headers, stream=True, timeout=120) as r:
            if r.status_code == 200:
                have = 0  # server ignored the range: restart
                expected = size
            elif r.status_code == 206:
                if r.headers.get("Content-Range") != f"bytes {have}-{size - 1}/{size}":
                    print("error: peer answered with an unexpected byte range")
                    return False
                expected = size - have
            else:
                print(f"error: HTTP {r.status_code}")
                return False
            if r.headers.get("Content-Length") != str(expected):
                print("error: peer answered with an unexpected length (file changed?)")
                return False
            got = 0
            try:
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_content(CHUNK):
                        got += len(chunk)
                        if got > expected:
                            print("\nerror: peer sent more bytes than announced")
                            return False
                        f.write(chunk)
                        print(f"\r  {have + got}/{size} bytes ({100 * (have + got) // max(size, 1)}%)", end="", flush=True)
            except requests.RequestException as e:
                print(f"\ninterrupted ({type(e).__name__}); run the same command to resume")
                return False
            if got != expected:
                print("\ninterrupted (short body); run the same command to resume")
                return False
        print()
    elif not part.exists():
        part.write_bytes(b"")  # empty file: nothing to transfer
    return _finish(part, dest, meta)


def _finish(part, dest, meta, cleanup=()):
    """Verify the assembled file and only then publish it under its final name."""
    ok = sha256_file(part) == meta["sha256"]
    if ok:
        part.replace(dest)
    else:
        part.unlink()
    for path in cleanup:
        path.unlink(missing_ok=True)
    print(f"saved {dest} (sha256 verified)" if ok else "hash mismatch: download discarded")
    return ok


# ---------- experimental parallel download ----------
MIN_CHUNK = 128 * 1024
MAX_CHUNK = 4 * 1024 * 1024
MAX_CHUNKS = 4096  # also bounds the manifest size
CHUNK_RETRIES = 3
PARALLEL = 1  # default for the REPL `get`; set by --parallel or the `parallel` command
STREAMS_PER_CIRCUIT = 1  # experimental: workers that share one SOCKS identity (and so one Tor circuit group)


class _Inconsistent(Exception):
    """The peer's answer contradicts what was asked or announced. Not retried."""


class _ShortBody(Exception):
    """The body ended before the announced length. Retried."""


class _Aborted(Exception):
    pass


def plan_chunk_size(size, workers):
    chunk = min(MAX_CHUNK, max(MIN_CHUNK, -(-size // workers)))
    return max(chunk, -(-size // MAX_CHUNKS))


def chunk_ranges(size, chunk):
    """Non-overlapping inclusive byte ranges that tile [0, size) exactly."""
    return [(i * chunk, min(size, (i + 1) * chunk) - 1) for i in range(-(-size // chunk))]


def _load_manifest(man, data, meta):
    """Return (completed chunk indexes, chunk size) from a manifest that matches this file, else (set(), None)."""
    size = meta["size"]
    try:
        m = json.loads(man.read_text())
        chunk = m["chunk"]
        if not (m.get("v") == 1 and m.get("size") == size and m.get("sha256") == meta["sha256"]
                and type(chunk) is int and -(-size // MAX_CHUNKS) <= chunk <= size
                and data.stat().st_size == size):
            return set(), None
        n = -(-size // chunk)
        return {i for i in m.get("done", []) if type(i) is int and 0 <= i < n}, chunk
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set(), None


def _save_manifest(man, meta, chunk, done):
    tmp = man.with_name(man.name + ".tmp")
    tmp.write_text(json.dumps({"v": 1, "size": meta["size"], "sha256": meta["sha256"],
                               "chunk": chunk, "done": sorted(done)}))
    os.replace(tmp, man)


def _pwrite_all(fd, data, pos):
    view = memoryview(data)
    while view:
        n = os.pwrite(fd, view, pos)
        view, pos = view[n:], pos + n


CONNECT_TIMEOUT = 60  # seconds Tor may take to connect one request (unchanged default for every worker)
READ_TIMEOUT = 120
TAKEOVER_MIN = 10.0  # an idle worker may take over a chunk whose request got no response for this long,
TAKEOVER_FACTOR = 3.0  # or this many times the slowest response seen in the same download, whichever is longer
TAKEOVERS_PER_CHUNK = 2
STALL_MIN = 20.0  # an idle worker may take over a chunk whose body started and then received no bytes for this long,
STALL_FACTOR = 4.0  # or this many times the longest gap between bytes that then kept coming in this download
MAX_LIVE_WORKERS = 2 * MAX_PARALLEL  # cap on worker threads alive at once, including earlier downloads' leftovers
HEALTH_COOLDOWN = 60.0  # a worker identity that got no response is paused for this long for that peer, doubling
HEALTH_COOLDOWN_MAX = 600.0
HEALTH_MAX_ENTRIES = 256
_health = collections.OrderedDict()  # (peer, socks port, isolation nonce, slot) -> {"fails": n, "until": t}
_health_lock = threading.Lock()
LAST_PARALLEL_STATS = {}  # facts about the most recent parallel download, for tests and diagnostics
_leftover_threads = []  # worker threads of earlier downloads still waiting on the network when their download ended
_leftover_lock = threading.Lock()


class _Superseded(Exception):
    """Another worker took over this chunk while this request was still waiting for a response."""


def _health_key(peer, slot):
    return (peer, SOCKS_PORT, ISOLATION_NONCE, slot)


def _note_unresponsive(peer, slot):
    """Pause a worker identity for this peer and proxy. Bounded: older entries are dropped first."""
    with _health_lock:
        key = _health_key(peer, slot)
        entry = _health.pop(key, {"fails": 0, "until": 0.0})
        entry["fails"] += 1
        entry["until"] = time.monotonic() + min(HEALTH_COOLDOWN_MAX, HEALTH_COOLDOWN * 2 ** (entry["fails"] - 1))
        _health[key] = entry
        while len(_health) > HEALTH_MAX_ENTRIES:
            _health.popitem(last=False)


def _note_responsive(peer, slot):
    with _health_lock:
        _health.pop(_health_key(peer, slot), None)


def reset_worker_health():
    with _health_lock:
        _health.clear()


def _paused(peer, slot, now):
    with _health_lock:
        entry = _health.get(_health_key(peer, slot))
        return entry is not None and entry["until"] > now


def leftover_workers():
    """Worker threads from earlier downloads that are still alive (waiting for Tor to answer or give up)."""
    with _leftover_lock:
        _leftover_threads[:] = [t for t in _leftover_threads if t.is_alive()]
        return len(_leftover_threads)


def choose_slots(peer, count):
    """Worker identities for a download. Slot 0 (the default identity, which just served the file list) always
    takes part. Other slots that recently got no response from this peer through this proxy are skipped while
    paused and tried again once the pause ends. A different identity usually makes Tor use a different circuit,
    but that is not guaranteed; the pause is driven by observed outcomes only."""
    now = time.monotonic()
    chosen = [0]
    for slot in range(1, MAX_PARALLEL):
        if len(chosen) >= count:
            break
        if not _paused(peer, slot, now):
            chosen.append(slot)
    return chosen


def _response_socket(r):
    """The socket under a streamed response, so a stalled request can be cancelled from another thread.
    Relies on urllib3/http.client internals; returns None if they differ, and the request then simply ends on
    its own read timeout (bounded, and it can never write)."""
    for find in (lambda: r.raw._fp.fp.raw._sock, lambda: r.raw.connection.sock):
        try:
            sock = find()
        except Exception:
            continue
        if isinstance(sock, socket.socket):
            return sock
    return None


def _cancel_socket(sock):
    """Wake a thread blocked reading this socket: shutdown makes its read return at once. Only ever called for a
    request that has already lost ownership of its chunk."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _body_pieces(r):
    """The response body in pieces as they arrive. read1 returns as soon as any bytes are available, so progress is
    visible below the 64 KiB piece size (iter_content waits for a full piece, which hides a slow trickle and the
    last bytes before a stall). Exceptions are mapped as requests' iter_content maps them."""
    read1 = getattr(r.raw, "read1", None)
    if read1 is None:  # urllib3 older than 2.2: whole pieces only
        yield from r.iter_content(CHUNK)
        return
    while True:
        try:
            data = read1(CHUNK, decode_content=False)  # Content-Encoding is checked to be identity first
        except ProtocolError as e:
            raise requests.exceptions.ChunkedEncodingError(e)
        except DecodeError as e:
            raise requests.exceptions.ContentDecodingError(e)
        except ReadTimeoutError as e:
            raise requests.exceptions.ConnectionError(e)
        if not data:
            return
        yield data


def _fetch_chunk(peer, name, size, first, last, fd, isolation, abort, etag_box, lock, owns):
    """Fetch bytes first..last into the file at their own offsets. Every response is validated.

    `owns(...)` is checked, with `lock` held, when the response arrives and before every write: if another worker has
    taken this chunk over (or the download has finished), nothing is written and _Superseded is raised. It is also
    told about every piece that arrives (progress) and how to cancel this request."""
    want = last - first + 1
    with get(peer, "/file/" + quote(name, safe=""), isolation=isolation,
             headers={"Range": f"bytes={first}-{last}"}, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)) as r:
        sock = _response_socket(r)
        with lock:
            if not owns(started=True, cancel=(lambda: _cancel_socket(sock)) if sock is not None else None):
                raise _Superseded()
        if r.status_code != 206:
            raise _Inconsistent(f"expected HTTP 206 for a range request, got {r.status_code} "
                                "(peer may not support byte ranges; use parallel 1)")
        if r.headers.get("Content-Range") != f"bytes {first}-{last}/{size}":
            raise _Inconsistent("peer answered with a different byte range or file size than requested")
        if r.headers.get("Content-Length") != str(want):
            raise _Inconsistent("peer answered with an unexpected length")
        if r.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise _Inconsistent("peer re-encoded the data")
        tag = r.headers.get("ETag")
        if tag is not None:
            with lock:
                if etag_box[0] is None:
                    etag_box[0] = tag
                elif etag_box[0] != tag:
                    raise _Inconsistent("file changed on the peer during download")
        pos = first
        for data in _body_pieces(r):
            if abort.is_set():
                raise _Aborted()
            if pos + len(data) > last + 1:
                raise _Inconsistent("peer sent more bytes than announced")
            with lock:
                if not owns(nbytes=len(data)):
                    raise _Superseded()
                _pwrite_all(fd, data, pos)
            pos += len(data)
        if pos != last + 1:
            raise _ShortBody()


def _download_parallel(peer, name, meta, dest, workers, data, man):
    """Fetch non-overlapping byte ranges on up to `workers` Tor circuits, then verify and publish.

    Bounded work: at most `workers` worker threads, each request streamed in pieces of at most 64 KiB straight to
    its own offset (memory is workers x 64 KiB), at most MAX_CHUNKS chunks. Completed chunks are recorded in a
    manifest so an interrupted run resumes without refetching them.

    Recovery from an unresponsive worker:
      * A chunk that fails transiently is handed back for a worker on another identity (at most CHUNK_RETRIES
        attempts per chunk); a worker whose requests fail twice in a row stops taking work while another is active.
      * A worker with nothing left to do takes over a chunk whose request
          - has had no response for max(TAKEOVER_MIN, TAKEOVER_FACTOR x slowest response so far): it refetches
            the whole chunk; the original request is not cancelled (it may be slow but valid), it loses ownership;
          - started its body and then received no bytes for max(STALL_MIN, STALL_FACTOR x longest gap between
            bytes that then kept coming): it fetches only the bytes not yet written, and the stalled request's
            socket is shut down so its thread and Tor stream end at once. A slow stream that keeps delivering
            bytes is never taken over.
        At most TAKEOVERS_PER_CHUNK per chunk. Ownership changes under the lock; a request that lost ownership can
        never write again, and nothing can write after the file is closed.
      * The download finishes as soon as every chunk is written. Requests still waiting for Tor's answer are left
        to end on their own connect timeout; they are counted (leftover_workers) and later downloads use fewer
        workers so that at most MAX_LIVE_WORKERS worker threads are alive at once.
      * Identities that got no response or stalled are paused for this peer and proxy (see choose_slots).
    CHUNK_RETRIES + workers - 1 failures in a row with no success anywhere end the download. Per-chunk hashes do not
    exist, so integrity rests on the final SHA-256: any wrong byte anywhere discards the whole file.
    """
    size = meta["size"]
    done, chunk = _load_manifest(man, data, meta)
    if chunk is None:
        chunk = plan_chunk_size(size, workers)
    ranges = chunk_ranges(size, chunk)
    pending = [i for i in range(len(ranges)) if i not in done]
    workers = max(1, min(workers, len(pending)))
    earlier = leftover_workers()
    room = max(1, MAX_LIVE_WORKERS - earlier)
    limited = workers > room
    if limited:
        workers = room
        print(f"  {earlier} requests from earlier downloads are still waiting for Tor; using {workers} worker(s)")
    per_circuit = max(1, min(int(STREAMS_PER_CIRCUIT), MAX_PARALLEL))
    groups = choose_slots(peer, -(-workers // per_circuit))
    paused = -(-workers // per_circuit) - len(groups)
    if paused:
        workers = min(workers, len(groups) * per_circuit)
        print(f"  using {len(groups)} circuit identities: {paused} recently got no response from this peer "
              "and are paused; they will be tried again later")
    stats = {"workers": workers, "identities": list(groups), "paused_identities_skipped": paused, "takeovers": [],
             "superseded": 0, "completed_by": {}, "stragglers_at_finish": 0, "earlier_leftovers": earlier,
             "workers_limited_by_leftovers": limited, "stall_takeovers": 0, "cancelled": 0, "discarded_bytes": 0}
    LAST_PARALLEL_STATS.clear()
    LAST_PARALLEL_STATS.update(stats)
    stats = LAST_PARALLEL_STATS
    fd = os.open(data, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o666)  # umask applies, like open()
    lock = threading.Lock()
    closed = [False]
    inflight = {}  # chunk index -> the request that currently owns it
    try:
        if not done:  # fresh start: drop stale bytes, reserve the length (sparse)
            os.ftruncate(fd, 0)
            os.ftruncate(fd, size)
        _save_manifest(man, meta, chunk, done)
        todo = queue.Queue()
        for i in pending:
            todo.put(i)
        abort, etag_box, failures = threading.Event(), [None], []
        received = [sum(ranges[i][1] - ranges[i][0] + 1 for i in done)]
        attempts = {}  # chunk index -> failed attempts so far; at most CHUNK_RETRIES per chunk in total
        takeovers = {}  # chunk index -> times taken over
        stalled_tokens = set()  # requests that lost their chunk because their body stalled
        slowest = [0.0]  # slowest time to a response among requests in this download
        longest_gap = [0.0]  # longest wait between body pieces that was followed by more bytes
        remaining = [len(pending)]
        active = [workers]
        streak_limit = CHUNK_RETRIES + workers - 1
        global_streak = [0]

        def claim(i, isolation, now, start=None):
            token = object()
            start = ranges[i][0] if start is None else start
            inflight[i] = {"token": token, "slot": isolation, "since": now, "started": False, "last": now,
                           "pos": start, "cancel": None}
            return token, start

        def owner_check(i, token, t0):
            def owns(started=False, nbytes=0, cancel=None):  # called with lock held
                st = inflight.get(i)
                if closed[0] or st is None or st["token"] is not token:
                    stats["discarded_bytes"] += nbytes
                    return False
                now = time.monotonic()
                if started and not st["started"]:
                    st["started"] = True
                    st["last"] = now
                    st["cancel"] = cancel
                    slowest[0] = max(slowest[0], now - t0)
                if nbytes:
                    longest_gap[0] = max(longest_gap[0], now - st["last"])
                    st["last"] = now
                    st["pos"] += nbytes
                return True
            return owns

        def next_chunk(isolation):
            """A queued chunk, or a chunk stuck on another worker; (None, ...) if neither."""
            try:
                i = todo.get(timeout=0.2)
            except queue.Empty:
                i = None
            now = time.monotonic()
            with lock:
                if i is not None:
                    token, start = claim(i, isolation, now)
                    return i, token, start, None, None
                limit = max(TAKEOVER_MIN, TAKEOVER_FACTOR * slowest[0])
                stall_limit = max(STALL_MIN, STALL_FACTOR * longest_gap[0])
                for j, st in list(inflight.items()):
                    if st["slot"] == isolation or takeovers.get(j, 0) >= TAKEOVERS_PER_CHUNK:
                        continue
                    if not st["started"] and now - st["since"] >= limit:
                        reason, start, waited = "no response", None, now - st["since"]
                    elif st["started"] and now - st["last"] >= stall_limit:
                        reason, start, waited = "stalled", st["pos"], now - st["last"]
                        stalled_tokens.add(st["token"])
                        stats["stall_takeovers"] += 1
                    else:
                        continue
                    takeovers[j] = takeovers.get(j, 0) + 1
                    token, start = claim(j, isolation, now, start)
                    stats["takeovers"].append({"chunk": j, "from_slot": st["slot"] or 0, "to_slot": isolation or 0,
                                               "after_s": round(waited, 2), "reason": reason,
                                               "resume_offset": start - ranges[j][0]})
                    return j, token, start, st["slot"] or 0, st["cancel"] if reason == "stalled" else None
            return None, None, None, None, None

        def run(isolation):
            slot = isolation or 0
            streak = 0  # consecutive transient failures on this worker's identity
            while not abort.is_set():
                with lock:
                    if remaining[0] == 0 or closed[0]:
                        return
                i, token, start, taken_from, cancel = next_chunk(isolation)
                if i is None:
                    continue
                if taken_from is not None:
                    _note_unresponsive(peer, taken_from)  # provisional; cleared if its request answers later
                if cancel is not None:
                    cancel()  # the stalled request lost its chunk: end it now instead of after READ_TIMEOUT
                    with lock:
                        stats["cancelled"] += 1
                first, last = ranges[i]
                t0 = time.monotonic()
                try:
                    _fetch_chunk(peer, name, size, start, last, fd, isolation, abort, etag_box, lock, owner_check(i, token, t0))
                except _Superseded:
                    with lock:
                        stats["superseded"] += 1
                        stalled = token in stalled_tokens
                    if not stalled:
                        _note_responsive(peer, slot)  # it did answer, only too late: slow but valid
                    continue
                except (requests.RequestException, _ShortBody) as exc:
                    with lock:
                        owner = inflight.get(i, {}).get("token") is token
                        no_answer = not owner or not inflight.get(i, {}).get("started", True)
                        if owner:
                            del inflight[i]
                            attempts[i] = attempts.get(i, 0) + 1
                            global_streak[0] += 1
                            exhausted = attempts[i] >= CHUNK_RETRIES or global_streak[0] >= streak_limit
                            if exhausted:
                                failures.append(exc)
                        else:
                            exhausted = False  # someone else owns the chunk now; this failure costs it nothing
                        streak += 1
                        retire = not exhausted and (streak >= 2 or not owner) and active[0] > 1
                        if retire:
                            active[0] -= 1
                    if no_answer and isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
                        _note_unresponsive(peer, slot)
                    if exhausted:
                        abort.set()
                        return
                    if owner:
                        todo.put(i)  # whole chunk again: bytes this request wrote are simply overwritten
                    if retire:
                        return
                    if abort.wait(min(0.5 * streak, 2)):
                        return
                    continue
                except BaseException as exc:  # inconsistent answers, Ctrl-C: stop every worker
                    with lock:
                        failures.append(exc)
                    abort.set()
                    return
                streak = 0
                _note_responsive(peer, slot)
                with lock:
                    if closed[0] or inflight.get(i, {}).get("token") is not token:
                        continue
                    del inflight[i]
                    global_streak[0] = 0
                    done.add(i)
                    stats["completed_by"][i] = slot
                    remaining[0] -= 1
                    received[0] += last - first + 1
                    _save_manifest(man, meta, chunk, done)
                    print(f"\r  {received[0]}/{size} bytes ({100 * received[0] // max(size, 1)}%)", end="", flush=True)

        isolations = [None if groups[k // per_circuit] == 0 else groups[k // per_circuit] for k in range(workers)]
        threads = [threading.Thread(target=run, args=(iso,), name=f"torshare-dl-{k}", daemon=True)
                   for k, iso in enumerate(isolations)]
        for t in threads:
            t.start()
        try:
            while True:
                with lock:
                    finished = remaining[0] == 0
                if finished or abort.is_set() or not any(t.is_alive() for t in threads):
                    break
                threads[0].join(0.05)
        except BaseException:  # Ctrl-C: stop workers, keep the manifest for resume
            abort.set()
            for t in threads:
                t.join(1)
            raise
        end = time.monotonic() + 0.5  # workers not waiting on the network exit within a poll interval: 0.5 s in total
        for t in threads:
            t.join(max(0.0, end - time.monotonic()))
        alive = [t for t in threads if t.is_alive()]
        stats["stragglers_at_finish"] = len(alive)
        with _leftover_lock:
            _leftover_threads.extend(alive)
    finally:
        with lock:
            closed[0] = True  # a request still waiting can never write after this point
            cancels = [st["cancel"] for st in inflight.values() if st.get("cancel")]
        for c in cancels:  # interrupted or failed download: end requests that are mid-body now
            c()
        os.close(fd)
    print()
    real = [f for f in failures if not isinstance(f, _Aborted)]
    if real:
        exc = real[0]
        if isinstance(exc, _Inconsistent):
            data.unlink(missing_ok=True)
            man.unlink(missing_ok=True)
            print(f"error: {exc}; partial data discarded")
            return False
        if isinstance(exc, (requests.RequestException, _ShortBody)):
            print(f"interrupted ({type(exc).__name__}); {len(done)}/{len(ranges)} chunks kept, run the same command to resume")
            return False
        raise exc
    if len(done) != len(ranges):
        print("interrupted; run the same command to resume")
        return False
    return _finish(data, dest, meta, cleanup=(man,))


def download(peer, name, parallel=1):
    """Download `name` from `peer`. parallel=1 is the standard single stream (default)."""
    if type(parallel) is not int or not 1 <= parallel <= MAX_PARALLEL:
        print(f"parallel must be a whole number from 1 to {MAX_PARALLEL}")
        return False
    if not safe_name(name):
        print("refusing unsafe file name")
        return False
    LAST_PARALLEL_STATS.clear()  # never report an earlier download's figures for this one
    dest_dir = HOME / "downloads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    meta = fetch_meta(peer, name)
    if not meta:
        return False
    dest = dest_dir / Path(name).name  # strip any path components from remote name
    part = dest.with_name(dest.name + ".part")
    data = dest.with_name(dest.name + ".pdl")
    man = dest.with_name(dest.name + ".pdl.json")
    # An existing single-stream .part is always continued single-stream. A chunk manifest is
    # continued in chunk mode even with parallel=1. Files under two chunks gain nothing from splitting.
    chunked = meta["size"] >= 2 * MIN_CHUNK and not part.exists() and (parallel > 1 or man.exists())
    if chunked:
        ok = _download_parallel(peer, name, meta, dest, parallel, data, man)
        stale = (part,)
    else:
        ok = _download_sequential(peer, name, meta, dest, part)
        stale = (data, man)
    if ok:
        for path in stale:
            path.unlink(missing_ok=True)
    return ok


def explain(e):
    """A short, actionable message for an error shown at the prompt (no tracebacks, no internal URLs)."""
    if isinstance(e, requests.exceptions.Timeout):
        return ("could not reach that peer over Tor (timed out). It may be offline, or it may have just started: "
                "a new address can take a minute to become reachable. Try again.")
    if isinstance(e, requests.exceptions.ProxyError) or (
            isinstance(e, requests.exceptions.ConnectionError) and "127.0.0.1" in str(e) and "refused" in str(e).lower()):
        return "could not use the local Tor connection. Is TorShare's Tor still running? Restart TorShare if this persists."
    if isinstance(e, requests.exceptions.ConnectionError):
        return "the connection to that peer failed over Tor. The peer may be offline or busy. Try again."
    if isinstance(e, ValueError) and "onion" in str(e):
        return "invalid v3 onion address (56 letters and digits, ending in .onion)"
    if isinstance(e, (json.JSONDecodeError, requests.exceptions.JSONDecodeError)):
        return "that peer sent a response TorShare could not read. Is it a TorShare peer?"
    return f"{type(e).__name__}: {str(e)[:200]}"


HELP = """commands:
  whoami               show your onion address
  add <onion>          add a peer
  peers                list known peers
  discover             ask known peers for their peers
  search <term>        search filenames on all peers
  ls <onion>           list a peer's files
  get <onion> <file>   download (resumes if interrupted)
  parallel [n]         show or set parallel circuits for get (1-8, default 1; experimental)
  quit"""


def repl():
    global PARALLEL
    print(HELP)
    while True:
        try:
            parts = input("torshare> ").strip().split(maxsplit=2)
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not parts:
            continue
        cmd, args = parts[0], parts[1:]
        try:
            if cmd in ("quit", "exit"):
                return
            elif cmd == "whoami":
                print(state["me"])
            elif cmd == "add" and args:
                add_peer(args[0]) and print("added")
            elif cmd == "peers":
                print("\n".join(sorted(state["peers"])) or "(none)")
            elif cmd == "discover":
                discover()
            elif cmd == "search" and args:
                search(" ".join(args))
            elif cmd == "ls" and args:
                for f in get(args[0], "/list").json():
                    print(f"  {f['name']}  ({f['size']} bytes)")
            elif cmd == "get" and len(args) == 2:
                download(args[0], args[1], parallel=PARALLEL)
            elif cmd == "parallel":
                if args:
                    n = int(args[0])
                    if not 1 <= n <= MAX_PARALLEL:
                        raise ValueError(f"choose 1 to {MAX_PARALLEL}")
                    PARALLEL = n
                print(f"parallel = {PARALLEL}" + ("  (experimental: extra Tor circuits to the same peer)" if PARALLEL > 1 else ""))
            else:
                print(HELP)
        except Exception as e:
            print(f"error: {explain(e)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--share", default=str(HOME / "shared"), help="folder to share")
    ap.add_argument("--port", type=int, default=8765, help="local server port (127.0.0.1 only)")
    ap.add_argument("--parallel", type=int, default=1, choices=range(1, MAX_PARALLEL + 1), metavar=f"1-{MAX_PARALLEL}",
                    help="experimental: circuits used per download (default 1 = standard single stream)")
    a = ap.parse_args()

    global SOCKS_PORT, CONTROL_PORT, PARALLEL
    PARALLEL = a.parallel
    SOCKS_PORT, CONTROL_PORT = a.port + 1, a.port + 2  # tor ports follow --port
    HOME.mkdir(parents=True, exist_ok=True)
    state["share"] = Path(a.share).expanduser().resolve()
    state["share"].mkdir(parents=True, exist_ok=True)
    pf = HOME / "peers.json"
    if pf.exists():
        state["peers"] = set(json.loads(pf.read_text()))

    # Bind the local port before starting Tor, so a port conflict is reported at once and nothing is left running.
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        raise SystemExit(f"cannot use local port {a.port} ({e.strerror}). Is another TorShare already running? "
                         f"Pick a different one with --port (Tor also uses the next two ports).")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc = ctl = None
    try:
        proc, ctl = start_tor()
        state["me"] = publish(ctl, a.port)
        print(f"\nSharing {state['share']}\nYour address: {state['me']}\n")
        repl()
    finally:
        close_clients()
        server.shutdown()
        server.server_close()
        if ctl is not None:
            ctl.close()
        if proc is not None:
            proc.terminate()


if __name__ == "__main__":
    main()
