# 50 MiB five-path comparison (Pi serves, Mac downloads, 2026-12-04 AEDT)

Raw report: `large-20261204T045649Z.json`. Harness snapshot beside it (`.harness.py`, `large_bench.py` sha `4da7179b…`) and the base
harness it imports unchanged (`.fair_bench.py`, sha `e638b8ef…`). Tables are computed from the raw samples by `../large_report.py`.
Run: 15:56–17:15 Sydney. Model: claude-opus-5.5 per the Kiro session context; no fallback observed.
**These are 50 MiB results. They are kept separate from the 5 MiB runs (`fair-summary.md`), and the two are never pooled.**

## Conditions
| | Pi 5 (sender) | Mac (recipient) |
|---|---|---|
| Network | Ethernet | Wi-Fi, same home gateway |
| Tor (every process, checked through Tor's control port or `--version`) | 0.4.9.17 built from the official tarball in a test directory | 0.4.9.17 Homebrew |
| TorShare | `bcbf6c78…` (contains the worker-recovery fix), checked on both nodes in every setup | same |
| Servers | TorShare (open share, no access control); `onionshare-cli` 2.7.3 `--public --no-autostop-sharing` | – |
| Downloaders | – | TorShare `download()`, 1 and 4 workers; OnionShare 2.7.3's unmodified desktop `DownloadThread.run()`, headless (not the GUI); onionRush 1.2.0 real binary (commit `5ea0b49`, sha `db2b8e10…`), `-n 4 --sha256` |

**The OnionShare share was public, with automatic stopping disabled. That is not OnionShare's default protected setup**, which requires
a client key and stops sharing after the first download. Public mode gives the same access conditions as TorShare (which has no client
authorisation), and repeated downloads are impossible with auto-stop on.

## Design
- 3 freshly created setups: new Tor state and onion keys on both devices, and a new OnionShare process with its own new Tor. Within a
  setup, one TorShare service serves three paths and one OnionShare service serves two.
- One initial attempt and two warm rounds per path per setup: **45 attempts, 2,250 MiB of payload if all completed.**
- First contact, planned in advance (seed 20261205): on the TorShare service onionRush went first in setup 1, TorShare 4 workers in
  setup 2 and TorShare 1 worker in setup 3. On the OnionShare service onionRush went first in setup 1 and OnionShare's downloader in
  setups 2 and 3 (two paths in three setups cannot be split evenly). Initial and warm orders were randomised and recorded in the report.
- Downloads ran one at a time. Before each trial the harness waited until no TorShare worker thread and no connection to the service
  was still active (limit 240 s); that wait is recorded separately and is not part of any download time.
- Every completed file was re-hashed by the harness, independently of each tool's own check.
- Phases come from what actually happened: first attempt on a fresh service, first use after another path's successful contact, warm
  (this path already succeeded in this setup). Warm rounds within one setup share circuits and are not independent setups.
- A light verification block ran first with the same code: exposure probes (symlink, hidden file, traversal: all 404), fail-closed proxy
  check (passed: no direct connection), 1- and 4-worker downloads of a 1 MiB file, resume, and the TorShare client against OnionShare
  (HTTP 404, as before: the protocols differ).
- Timing boundaries are the same as in `fair-summary.md` (TorShare: `download()` call to return, including the `/list` lookup, transfer,
  SHA-256 and rename; OnionShare: `run()` start to end, no checksum, helper start-up excluded; onionRush: process start to exit, including
  HEAD probe, chunks and its SHA-256 check).

## Coverage and failures
- **45 of 45 planned attempts ran; 44 completed and all 44 checksums matched; 1 failed. 2,200 MiB of payload was delivered.**
- The failure: TorShare 4 workers, setup 1, warm round 1. Tor answered the file-list connection with a SOCKS general failure after
  29.0 s (one stream failure on the client's Tor). TorShare does not retry the `/list` lookup, so the download ended with
  `ConnectionError` before any payload moved. It is kept in the data and excluded from warm statistics. The same path succeeded in the
  next round.
- No timeouts were reported as such, there were no Tor start-up or publication failures (every node and every OnionShare server started
  on the first attempt), and no retries were made by the harness. Tool-internal retries are listed under "Long downloads".
- One TorShare service took 98.7 s to publish (setup 3; 7.2–7.3 s in the others). This is set-up time, not part of any download.

## Results (seconds)
| Downloader → server | Warm n | Warm median | Mean | Range | Failures (all 9 attempts) | MiB/s at median |
|---|---|---|---|---|---|---|
| TorShare 1 worker → TorShare | 6 | 105.3 | 145.1 | 64.4–379.8 | 0 | 0.47 |
| TorShare 4 workers → TorShare | 5 | 62.4 | 83.7 | 35.6–194.0 | 1 | 0.80 |
| onionRush 4 chunks → TorShare | 6 | 88.3 | 79.6 | 42.1–108.6 | 0 | 0.57 |
| OnionShare downloader → OnionShare | 6 | 87.2 | 89.6 | 76.8–110.3 | 0 | 0.57 |
| onionRush 4 chunks → OnionShare | 6 | 59.7 | 80.4 | 37.4–148.6 | 0 | 0.84 |

Every attempt, by setup (execution order within each phase):
| Path | Phase | s1 | s2 | s3 |
|---|---|---|---|---|
| TorShare 1w | first attempt on service | – | – | 71.0 |
| | first use after a successful contact | 188.6 | 64.3 | – |
| | warm | 116.7, 64.4 | 74.6, **379.8** | 93.9, 141.2 |
| TorShare 4w | first attempt on service | – | 40.9 | – |
| | first use after a successful contact | 42.1 | – | 50.1 |
| | warm | **FAIL** (29.0, `ConnectionError`), 35.6 | 46.9, **194.0** | 62.4, 79.8 |
| onionRush → TorShare | first attempt on service | 87.7 | – | – |
| | first use after a successful contact | – | **149.6** | 90.3 |
| | warm | 42.1, 104.8 | 89.5, 45.7 | 87.0, 108.6 |
| OnionShare | first attempt on service | – | 66.0 | 70.1 |
| | first use after a successful contact | 154.1 | – | – |
| | warm | 95.7, 89.3 | 80.2, 110.3 | 85.1, 76.8 |
| onionRush → OnionShare | first attempt on service | 40.4 | – | – |
| | first use after a successful contact | – | 50.5 | 43.5 |
| | warm | 66.8, 37.4 | **138.6**, 52.6 | 38.7, **148.6** |

Paired warm comparisons (same setup and round; TorShare 4 workers has 5 pairs because of the failure):
| Comparison | Pairs | Ratio of pooled medians | Median of paired ratios | Rounds first faster / slower | Setups first faster | Per-setup median ratio |
|---|---|---|---|---|---|---|
| A: TorShare 4w / TorShare 1w | 5 | 0.59 | 0.57 | 5 / 0 | 3 of 3 | 0.55, 0.57, 0.61 |
| A: onionRush / TorShare 1w | 6 | 0.84 | 0.85 | 4 / 2 | 3 of 3 | 0.99, 0.66, 0.85 |
| A: onionRush / TorShare 4w | 5 | 1.42 | 1.39 | 1 / 4 | 0 of 3 | 2.95, 1.07, 1.38 |
| B: onionRush / OnionShare | 6 | 0.68 | 0.59 | 4 / 2 | 1 of 3 | 0.56, 1.10, 1.19 |
| C (cross-server): TorShare 1w / OnionShare | 6 | 1.21 | 1.16 | 2 / 4 | 1 of 3 | 0.97, 2.19, 1.47 |
| C (cross-server): TorShare 4w / OnionShare | 5 | 0.72 | 0.73 | 3 / 2 | 2 of 3 | 0.40, 1.17, 0.89 |
| C (cross-server): TorShare 4w / onionRush→OnionShare | 5 | 1.05 | 0.95 | 3 / 2 | 1 of 3 | 0.95, 2.01, 1.07 |

The ratio of pooled medians divides the medians of all warm samples; the median of paired ratios is the middle value of the
per-round ratios within a setup. They answer different questions and are both shown.

## Where the time went (warm medians, seconds from the user-visible start)
| Measure | TorShare 1w | TorShare 4w | onionRush→TS | OnionShare | onionRush→OS |
|---|---|---|---|---|---|
| First SOCKS reply | 2.07 | 0.80 | 2.91 | 1.77 | 3.09 |
| Slowest SOCKS reply in the download | 2.07 | 4.68 | 10.85 | 1.77 | 8.37 |
| Metadata done (`/list` or `HEAD`) | 3.46 | 1.95 | 3.75 | – | 4.03 |
| First payload byte | 4.46 | 2.79 | 8.50 | 2.77 | 8.14 |
| Payload span (first to last payload byte) | 102.1 | 59.3 | 79.0 | 84.6 | 49.5 |
| After last byte (verify, save, exit) | 0.06 | 0.24 | 0.23 | 0.01 | 0.23 |
| Circuits carrying data / newly built | 1 / 0 | 4 / 3 | 5 / 5 | 1 / 0 | 5 / 5 |

At 50 MiB the time to the first payload byte (3–9 s) is small next to the transfer (50–100 s). What separates the paths is how fast
the payload moved, and how often one stream stalled.

Circuits: TorShare's single stream and OnionShare's downloader reused their circuit in 3 of 6 warm downloads each and got a new one
in the other 3. TorShare's 4-worker downloads reused all four circuits once and built three new ones in the other four. onionRush built 5–6 new circuits for every download, as at 5 MiB. Hypothesis, not tested: with 50 MiB
downloads several minutes apart, circuits exceeded Tor's 10-minute limit for new streams more often than in the 5 MiB run.

## Long downloads
The longest downloads have two causes, and both appear in more than one tool:
- **A stream that stops mid-transfer.** TorShare 4w, s2 r2 (194.0 s): one worker's 4 MiB chunk stopped after 61 KB. TorShare's
  takeover only covers requests that never got a response, so the chunk was re-requested when the 120 s read timeout expired
  (exactly 120.0 s after its last byte); the other chunks had finished by 134.5 s. onionRush had the same pattern in its three
  longest downloads (149.6, 138.6, 148.6 s): one chunk stopped part-way, onionRush retried it (2 retry messages each) and the
  download waited for that chunk.
- **A slow single stream.** TorShare 1w, s2 r2 (379.8 s, on a circuit built for that download) and its first-use download in s1
  (188.6 s, on a reused circuit) were each one uninterrupted HTTP response averaging 0.13 and 0.27 MiB/s; the relay does not record
  whether data paused inside a response. OnionShare's slowest download, its first use in s1 (154.1 s, new circuit), averaged 0.33 MiB/s.

## Background requests
No download left anything active: in all 45 attempts there were no TorShare worker threads and no open connections to the service when
the download returned, so the harness never had to wait (0 s in total) and **no trial was flagged as possibly overlapping a previous
one**. TorShare's 4-worker downloads made no takeovers, had no superseded requests and skipped no paused identities. (In the separate
1 MiB reverse pre-check, one 4-worker download did leave one request waiting; the harness waited 55 s for it to end. See
`reverse-summary.md`.)

## Resources (warm medians per 50 MiB download)
- Pi (server): system CPU averaged about 2% (peak 32–42%), Tor used about 4 s of CPU, and TorShare's and OnionShare's server processes
  used 0.2–0.3 s each. Peak temperature was 54 °C with no throttling. At least 5.6 GB of memory was available.
- Mac (client): Tor used 4.3–5.4 s of CPU. The harness process (timing relay, plus TorShare's client for TorShare paths) used 1.1–2.2 s.
  The onionRush and OnionShare client processes used 2.4–3.2 s (OnionShare's figure includes Python and Qt start-up).
- Network: the Mac's interface received 55–56 MiB and the Pi's sent about 54 MiB per download, for all paths. The counters cover the
  whole device, so they include Tor overhead and unrelated traffic.
- No path was CPU-bound, so the speed differences come from the Tor paths, not from local processing.

## Answers (this run only)
- **A, same TorShare service.** TorShare's 4 workers beat its single stream in all 5 paired rounds and all 3 setups (pooled ratio
  0.59). onionRush with 4 chunks beat TorShare's single stream in 4 of 6 rounds (pooled ratio 0.84) but lost to TorShare's 4 workers in
  4 of 5 rounds and in every setup (pooled ratio 1.42). The tools did not use the same circuits: onionRush built new ones every time.
- **B, same OnionShare service.** onionRush with 4 chunks beat OnionShare's own single-stream downloader in 4 of 6 rounds (pooled
  ratio 0.68), but only 1 of 3 setups by setup median because of two 139–149 s downloads with a stalled chunk. At 5 MiB onionRush had
  been slower here (3 of 12 rounds), so the larger file changed the picture.
- **C, cross-server (different servers, services and circuits: not a downloader comparison).** TorShare's default single stream was
  slower than OnionShare's downloader in 4 of 6 rounds (pooled ratio 1.21). TorShare 4 workers beat OnionShare in 3 of 5 rounds (pooled
  0.72), and against onionRush on the OnionShare server the result was inconclusive (3 of 5 rounds, pooled 1.05). The two fastest
  warm medians were onionRush→OnionShare (59.7 s) and TorShare 4 workers (62.4 s).
- TorShare with 4 workers had the only failed attempt in this run (1 of its 9; TorShare 1 worker 0 of 9; 0 of 27 for the other tools' attempts).

## Limits
One home network, one afternoon, one direction, 3 setups and 5–6 warm samples per path. Warm rounds within a setup share circuits. The
first-contact split for the two OnionShare-server paths is 2:1. No statistical significance is claimed, and no general ranking follows
from this run. More circuits mean more Tor network load and more visible activity at the serving peer.
