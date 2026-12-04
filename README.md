# TorShare

> **Live demo:** https://torshare-kiroween.vercel.app (a TorShare peer on a Raspberry Pi serving synthetic files, reachable over Tor; steps and checksums in [`docs/JUDGE_WALKTHROUGH.md`](docs/JUDGE_WALKTHROUGH.md#live-demo-peer)).
>
> **Judges:** a 10-minute walkthrough with synthetic files is in [`docs/JUDGE_WALKTHROUGH.md`](docs/JUDGE_WALKTHROUGH.md). Benchmarks and their limits: [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md). How Kiro was used: [`docs/KIRO_USAGE.md`](docs/KIRO_USAGE.md). License: [MIT](LICENSE). Third-party software: [`THIRD_PARTY.md`](THIRD_PARTY.md).

A small peer-to-peer file-sharing app that runs entirely over Tor onion services. Each person runs one
TorShare peer from a terminal. You add a peer's address, ask your peers for the peers they know, search
file names across every peer you know, and download with SHA-256 verification and resume.

There is no central TorShare server, account or sign-up. Each peer is reachable only as a Tor onion service and
reaches other peers only through Tor.

**Share only files that you own or have permission to share.**

## Read this first: who can see what
- **Anyone who has your onion address can list your shared files (names, sizes and SHA-256 hashes),
  download them, and see the addresses of the peers you know.** TorShare has no password and no Tor client
  authorisation yet. (OnionShare, by comparison, protects shares with Tor client authorisation by default.)
- Your address is **persistent**: it is stored in `TORSHARE_HOME/onion.key` and stays the same across
  restarts, so anyone you gave it to can recognise your peer later. Delete that file to get a new address.
- `discover` tells every peer you ask which peers you know, and they can tell others.
- The experimental parallel mode asks Tor for several circuits to the same peer at once. That peer can see the
  extra connections, and they add load to the Tor network.
- TorShare sends its traffic only through Tor and is reachable only as an onion service. Tor is designed to keep
  peers' network addresses from each other, but TorShare has not been independently audited, and a peer still
  learns your onion address, your file list and the timing of your requests. No claim of anonymity is made.

## What works today
Verified on macOS 26 (Apple silicon) and on a Raspberry Pi 5 with Debian 13 / Raspberry Pi OS, with real Tor
(0.4.9.15 and 0.4.9.17) between the two devices:
- Start your own Tor, publish your shared folder as a v3 onion service, and print your address.
- `add`, `peers`, `discover` (one hop: ask the peers you know for the peers they know), `search`, `ls`, `get`.
- `get` checks the file against the SHA-256 the peer lists, saves it only if it matches, and resumes an
  interrupted download from where it stopped, also after both peers restart.
- `parallel 4` (**experimental**, default 1) asks for four Tor circuit identities and fetches the file in
  ranges over them. Not all four always connect: a range whose request gets no answer is taken over by
  another worker, and an identity that did not answer is paused for that peer and tried again later. Its
  reliability over many networks has not been demonstrated.
- Only regular, non-hidden files directly inside your shared folder are served. Symbolic links, sub-folders,
  hidden files and `..` paths are refused. Client traffic only goes through Tor; if Tor is down, downloads
  fail instead of connecting directly, and proxy environment variables are ignored.

## Install
You need Python 3.10 or newer and Tor. The pinned dependencies require Python 3.10+; the project was tested
with Python 3.12 on macOS and 3.13 on Raspberry Pi OS. Check the version with `python3 --version`. If that
command selects an older Python, install a compatible version and use its executable (for example,
`python3.12 -m venv .venv`) in the environment-creation step below.

macOS:
```
brew install tor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
Raspberry Pi OS / Debian / Ubuntu:
```
sudo apt install tor python3-venv
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
TorShare starts its own private Tor process; you do not need to configure or run the system Tor service.

## Run
```
.venv/bin/python torshare.py --share ~/TorShareFiles
```
The first start can take a minute or more while Tor connects and your address is published. TorShare then
prints `Your address: <56 characters>.onion` and a `torshare>` prompt. Give that address only to people you
want to share with.

Options: `--share FOLDER` (default `~/.torshare/shared`), `--port N` (local port, default 8765; Tor uses the
next two ports too), `--parallel N` (1–8, default 1, experimental). Data lives in `TORSHARE_HOME`
(default `~/.torshare`): your key, known peers and `downloads/`.

To try two peers on one computer with synthetic files, follow `docs/JUDGE_WALKTHROUGH.md` (or run `./peer.sh a` and `./peer.sh b`).

## A first session
```
torshare> add <your friend's address>.onion
added
torshare> discover
discovered 1 new peer(s); 2 known
torshare> search report
  <peer>.onion  field-report.bin  (3145728 bytes)  423aa7589355
torshare> get <peer>.onion field-report.bin
saved ~/.torshare/downloads/field-report.bin (sha256 verified)
```
A newly started peer can take a minute to become reachable. If a command says it timed out, wait a moment
and run it again. An interrupted `get` resumes when you run the same command again.

| Command | What it does |
|---|---|
| `whoami` | show your address |
| `add <onion>` | remember a peer |
| `peers` | list the peers you know |
| `discover` | ask your peers for the peers they know |
| `search <text>` | search file names on every peer you know |
| `ls <onion>` | list one peer's files |
| `get <onion> <file>` | download into `downloads/`, verified, resumable |
| `parallel [n]` | show or set circuits per download (1–8, default 1; experimental) |
| `quit` | stop TorShare and its Tor |

## Performance (preliminary, one home network)
Synthetic files, real Tor, a Raspberry Pi 5 and a Mac on one home network; details and every failed attempt are in
`docs/BENCHMARKS.md`. No general speed claim is made.

The charts show **successful warm-download medians**, not a speed guarantee. Each bar names both the downloader
and the server; `n` counts successful warm samples, while the failure count covers all initial and warm attempts.
Rounds within a setup share network conditions. In each setup the three paths to the TorShare server shared one TorShare
service and the two paths to the OnionShare server shared one OnionShare service; the tools used different circuits, and the
OnionShare tests used public mode with automatic stopping disabled. The measured paths also differ in checksum and startup
costs. Labels such as `1392add8…` are SHA-256 prefixes of `torshare.py`, not git commits.

![50 MiB from Pi to Mac: five warm-download medians, with sample and failure counts](docs/charts/final-50-mib.svg)

The reverse-direction chart uses an **earlier TorShare version** and 5 MiB files. It is a separate experiment,
not a before-and-after measurement of the current code.

![5 MiB from Mac to Pi: five warm-download medians on the earlier version, with sample and failure counts](docs/charts/reverse-5-mib.svg)

**50 MiB, Pi sending, Mac downloading, current code** (`torshare.py` SHA-256 `1392add8…`, run `final-large-20261204T110628Z`, 3 fresh setups,
4–6 warm downloads per path, 40 of 45 attempts completed):
- Warm medians: TorShare 4 workers 64.0 s, TorShare 1 worker 171.8 s, OnionShare 2.7.3's own downloader on a public share
  113.3 s, onionRush with 4 chunks 77.1 s (OnionShare server) and 139.3 s (TorShare server).
- TorShare's default single stream was the slowest path: slower than OnionShare's downloader in 3 of 3 paired rounds and than
  onionRush on the same TorShare service in 4 of 4. TorShare's 4 workers beat its single stream in 4 of 4 rounds and onionRush
  on the same service in 4 of 4.
- Failures: TorShare 1 worker 1 of 9 (the stream broke after 44 of 52 MB), TorShare 4 workers 1 of 9 (no Tor connection for
  the file list, twice), onionRush → TorShare 1 of 9, OnionShare's downloader 2 of 9, onionRush → OnionShare 0 of 9.
- The new recovery for stalled transfers was not triggered in this run, so it is covered by tests only.

**50 MiB, Pi sending, Mac downloading, earlier code** (`torshare.py` SHA-256 `bcbf6c78…`, run `large-20261204T045649Z`, 3 fresh setups,
5–6 warm downloads per path):
- TorShare 4 workers: median 62.4 s; one worker: 105.3 s (4 workers faster in all 5 paired rounds).
- OnionShare 2.7.3's own downloader on a public share: 87.2 s. TorShare's default single stream was slower than it in 4 of 6 rounds.
- onionRush with 4 chunks: 59.7 s on the OnionShare server and 88.3 s on the TorShare server. It beat TorShare's single stream in
  4 of 6 rounds and lost to TorShare's 4 workers in 4 of 5.
- The run's only failed attempt was TorShare with 4 workers (1 of its 9 attempts: Tor could not connect the file-list request);
  TorShare's single stream completed all 9.

**5 MiB, Mac sending, Pi downloading** (earlier code `bcbf6c78…`, run `reverse-20261204T062638Z`, 6 fresh setups): TorShare 4 workers 10.8 s, one worker
17.2 s, OnionShare 19.7 s, onionRush 22.5 s (TorShare server) and 20.3 s (OnionShare server). Single stream vs OnionShare:
inconclusive (6 of 11 rounds). TorShare failed 2 of 36 attempts, onionRush 1 of 36, OnionShare 0 of 18.

**5 MiB, Pi sending, Mac downloading** (earlier code `bcbf6c78…`, run `fair-20261204T014350Z`, 6 fresh setups, 12 warm downloads per path):
- TorShare's 4-worker mode had a median of 14.0 s against 17.7 s for one worker, faster in 10 of 12 paired
  rounds and in all 6 setups.
- TorShare's default single stream (17.7 s) against OnionShare 2.7.3's own download code on a public share (16.7 s):
  inconclusive in this small run. TorShare was faster in 5 of 12 paired rounds and 3 of 6 setups.
- TorShare's 4-worker mode finished before OnionShare's downloader in 8 of 12 rounds, but they use different
  servers and circuits, and the OnionShare share was public, not OnionShare's default protected share.
Earlier runs, with older code and other conditions, are listed with their own results in `docs/BENCHMARKS.md`.
The OnionShare share in every comparison was public with auto-stop disabled, which is not OnionShare's default protected setup.

## Tests
```
.venv/bin/python -m unittest discover -s tests
```
195 tests, using local fake Tor proxies and synthetic files; they pass on macOS and on the Raspberry Pi.
They check behaviour, not anonymity.

## Limitations
- No access control: see "who can see what" above.
- The experimental parallel mode is not the default and its reliability is not yet demonstrated beyond these tests.
- Terminal only. No graphical interface, no QR codes, no notifications.
- One hop of discovery; no automatic re-discovery, no peer reputation, no protection against a peer lying about
  its file list (other than the hash check on the file you actually download).
- Files must sit directly in the shared folder (no sub-folders).
- Not tested on Windows.
- Known reliability limits (from the code, tests and benchmark runs):
  - The default single stream does not switch circuits when its circuit is slow. In the 50 MiB runs single-stream downloads
    took up to 380 s, and one broke after 537 s; running the same `get` again resumes.
  - A failing file-list lookup gets one retry, started only within 90 s of the first attempt. Each attempt can wait about a
    minute to connect and again to read, so a lookup can take several minutes before it fails.
  - Parallel mode limits worker threads, including requests left over from earlier downloads, to 16, but always starts at
    least one worker, so 17 are possible in rare cases.
