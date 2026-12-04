# Five-path comparison with boundary-accurate timing (Pi serves, Mac downloads, 2026-12-04 AEDT)

Raw report: `fair-20261204T014350Z.json` (harness snapshot beside it). Harness: `../fair_bench.py` with `../timing_relay.py`
(validated by `../test_timing_relay.py`) and `../os_client_helper2.py`. No onion addresses, keys or relay identities are recorded.
Model: claude-opus-5.5 per the Kiro session context; no fallback observed.
**All runs here use TorShare `bcbf6c78…`, which contains the worker-recovery fix.** Earlier runs (`rush-…`, `focused-…`) used
`bde02cd9…` (before the fix); results from the two are not pooled.

## Conditions
| | Pi 5 (sender) | Mac (recipient) |
|---|---|---|
| Network | Ethernet | Wi-Fi, same home gateway |
| Tor (every process, verified) | 0.4.9.17 built from the official tarball in a test directory | 0.4.9.17 Homebrew |
| Servers | TorShare (open share, no access control); `onionshare-cli` 2.7.3 `--public --no-autostop-sharing` (no client authorisation) | – |
| Downloaders | – | TorShare `download()` 1 and 4 workers; OnionShare 2.7.3's unmodified desktop `DownloadThread.run()`, headless (not the GUI); onionRush 1.2.0 real binary (commit `5ea0b49`), `-n 4 --sha256` |

Why the OnionShare settings: TorShare has no client authorisation, so a public share gives equal access conditions; and OnionShare's
default auto-stop ends the share after the first completed download, which makes repeated downloads impossible and made an onionRush
download fail locally (`compat-local-20261203T145546Z.json`). **This is not OnionShare's default protected setup**, which keeps the share
unreachable without a key.

Design: 6 freshly created setups (new Tor state and onion keys on both devices, new OnionShare process and Tor). Within a setup one
TorShare service serves three paths and one OnionShare service serves two. First contacts were balanced in advance (each TorShare-server
path first twice, each OnionShare-server path three times); initial order and warm orders were randomised and recorded (seed 20261207).
5 initial attempts and 2 warm rounds per setup: **90 attempts, 450 MiB of payload; 0 failed downloads, 90 of 90 checksums correct.**
One setup attempt failed and was retried (setup 2: the Mac's Tor did not bootstrap within 180 s). Client and server guards differed in all 6.

## Timing boundaries (see `TIMING` in the harness)
- **Total:** TorShare = `download()` call to return (file-list lookup, transfer, SHA-256 against the listed hash, rename). OnionShare =
  `DownloadThread.run()` start to end (no checksum; helper start-up of 0.49 s median excluded and recorded separately). onionRush = process
  start to exit (HEAD probe, ranged chunks, per-chunk hashing, `--sha256` check). The harness re-hashed every saved file independently.
- **Metadata:** TorShare `GET /list`; onionRush `HEAD`; OnionShare has none.
- **First payload byte:** the first file-body byte after the response headers, found by parsing HTTP (chunked framing removed).
- **Circuits:** from Tor control events on the Mac's Tor: circuits that carried the download's streams, and whether they were built during
  that download. Not observable: why a SOCKS request waited (descriptor, introduction, rendezvous or scheduling).

## Results
| Question | Downloader → server | Circuits per warm download | Warm n | Warm median | Mean | Range | Fails |
|---|---|---|---|---|---|---|---|
| A | TorShare 1 worker → TorShare | 1 reused | 12 | 17.7 | 20.3 | 15.0–39.3 | 0 |
| A | TorShare 4 workers → TorShare | 4 reused (11 of 12; one built 3 new) | 12 | 14.0 | 14.5 | 9.4–19.9 | 0 |
| A | onionRush 4 chunks → TorShare | 5 new every time | 12 | 19.8 | 37.2 | 16.5–134.5 | 0 |
| B | OnionShare downloader → OnionShare | 1 reused | 12 | 16.7 | 22.8 | 13.5–52.2 | 0 |
| B | onionRush 4 chunks → OnionShare | 5 new every time | 12 | 27.0 | 47.7 | 17.5–118.4 | 0 |

Warm samples by setup (two each, execution order):
| Path | s1 | s2 | s3 | s4 | s5 | s6 |
|---|---|---|---|---|---|---|
| TorShare 1w | 16.0, 15.6 | 20.5, 22.4 | 18.6, 15.0 | 16.9, 19.4 | 28.0, 39.3 | 15.3, 16.3 |
| TorShare 4w | 10.2, 9.4 | 18.9, 12.3 | 13.7, 17.6 | 9.4, 19.9 | 17.4, 19.0 | 14.3, 11.9 |
| onionRush → TorShare | 16.9, 16.8 | 20.0, 19.7 | **115.4**, 22.4 | 18.6, 21.6 | 19.2, 24.4 | **134.5**, 16.5 |
| OnionShare | 15.9, 16.8 | 17.5, 16.7 | 13.5, 14.5 | 16.4, 16.4 | **52.2, 49.5** | 19.5, 24.4 |
| onionRush → OnionShare | 20.7, **118.4** | 17.5, 24.9 | **116.9**, 19.8 | **60.0, 87.1** | 38.2, 19.5 | 29.1, 20.8 |

Initial attempts (exploratory; 2–3 per path): first attempt on a fresh service: TorShare 1w 26.3, 34.5; 4w 38.3, 24.4; onionRush→TorShare
20.8, 40.4; OnionShare 22.2, 18.7, 32.4; onionRush→OnionShare 21.9, 120.2, 29.2. First use after another path's successful contact:
TorShare 1w 19.0, 15.7, 17.9, 16.6; 4w 14.7, 23.6, 23.3, 27.8; onionRush→TorShare 29.2, 18.4, 23.9, 21.0; OnionShare 17.8, 14.1, 50.3;
onionRush→OnionShare 23.4, 20.6, 18.8.

Paired warm comparisons (12 pairs = 2 rounds × 6 setups):
| Comparison | Ratio of pooled medians | Median of paired ratios | Rounds first faster / slower | Setups first faster | Per-setup median ratio |
|---|---|---|---|---|---|
| A: TorShare 4w / TorShare 1w | 0.79 | 0.68 | 10 / 2 | 6 of 6 | 0.62, 0.74, 0.96, 0.79, 0.55, 0.83 |
| A: onionRush / TorShare 1w | 1.12 | 1.07 | 4 / 8 | 2 of 6 | 1.07, 0.93, 3.86, 1.11, 0.65, 4.91 |
| A: onionRush / TorShare 4w | 1.41 | 1.50 | 0 / 12 | 0 of 6 | 1.72, 1.33, 4.84, 1.53, 1.19, 5.40 |
| B: onionRush / OnionShare | 1.61 | 1.43 | 3 / 9 | 1 of 6 | 4.18, 1.25, 5.00, 4.48, 0.56, 1.17 |
| C (cross-server): TorShare 4w / onionRush→OnionShare | 0.52 | 0.49 | 11 / 1 | 6 of 6 | 0.29, 0.79, 0.50, 0.19, 0.71, 0.53 |
| C (cross-server): TorShare 4w / OnionShare | 0.84 | 0.69 | 8 / 4 | 5 of 6 | 0.60, 0.91, 1.11, 0.89, 0.36, 0.61 |
| C (cross-server): TorShare 1w / OnionShare | 1.06 | 1.01 | 5 / 7 | 3 of 6 | 0.97, 1.26, 1.20, 1.10, 0.67, 0.73 |

## Where the time went (warm medians, seconds from the user-visible start)
| Phase | TorShare 1w | TorShare 4w | onionRush→TS | OnionShare | onionRush→OS |
|---|---|---|---|---|---|
| First SOCKS reply (first connection) | 0.84 | 0.84 | 3.13 | 0.93 | 3.19 |
| Slowest SOCKS reply in the download | 0.84 | 1.48 | 7.30 | 0.93 | 8.99 |
| Metadata done (`/list` or `HEAD`) | 2.04 | 1.99 | 4.25 | – | 4.36 |
| First payload request sent | 2.04 | 2.00 | 8.05 | 0.94 | 7.71 |
| First payload byte | 2.97 | 2.89 | 9.11 | 1.87 | 8.74 |
| Last payload byte | 17.69 | 13.82 | 19.77 | 16.73 | 26.93 |
| Payload span (first to last payload byte) | 14.58 | 11.03 | 10.09 | 14.93 | 14.53 |
| After last byte (verify, save, exit) | 0.02 | 0.20 | 0.06 | 0.01 | 0.07 |
| Circuits carrying data / newly built | 1 / 0 | 4 / 0 | 5 / 5 | 1 / 0 | 5 / 5 |

Observations: TorShare reaches the first payload byte about 1 s later than OnionShare because of its `/list` round trip; onionRush
reaches it about 6–7 s later, after building new circuits for a HEAD probe and four chunks on every download. Once payload flowed,
onionRush's four streams on the TorShare server had the shortest payload span (10.1 s) — the parallel transfer itself was not slow.
All 7 downloads that took over 60 s were onionRush downloads. In each, one to three of its connections waited 44–120 s for Tor's SOCKS
reply (the HEAD probe in one case, chunk connections in the others) while the rest got replies within 3–8 s; onionRush then waits for its
slowest chunk. TorShare's warm downloads reused their circuits in 23 of 24 cases (one 4-worker download built 3 new circuits), and one
4-worker download had a connection that never answered. The new takeover logic acted three times in the timed setups (a chunk was taken
over after 10–24 s with no response).
Hypothesis, not tested: building fresh rendezvous circuits per request exposes onionRush to occasional very slow circuit setups that
circuit reuse avoids.

## Answers
- **A (same TorShare service):** TorShare with 4 workers was faster than its single stream in 10 of 12 rounds and in all 6 setups (pooled
  ratio 0.79). onionRush was slower than TorShare 4 workers in all 12 rounds, and not faster than TorShare 1 worker (4 of 12). They did not
  use the same circuits: TorShare reused warm circuits, onionRush built five new ones every time.
- **B (same OnionShare service):** onionRush with 4 chunks did not improve on OnionShare's own single-stream downloader: slower in 9 of 12
  rounds and 5 of 6 setups (pooled ratio 1.61), with four downloads of 60–118 s.
- **C (cross-server):** TorShare 4 workers finished before OnionShare's downloader in 8 of 12 rounds (5 of 6 setups; pooled ratio 0.84).
  Servers, services, circuits and checksum handling all differ, so this is not a downloader comparison. The comparison of TorShare's
  single stream with OnionShare was inconclusive: TorShare was faster in 5 of 12 rounds and 3 of 6 setups (pooled ratio 1.06).

## Previous repeated-delay fault over real Tor
Not reproduced as a 60 s stall in this run: the slowest warm TorShare 4-worker download was 19.9 s. Over real Tor the recovery path was
exercised 4 times (once in the verification smoke test, three times in timed setups): a worker's connection got no response for
10–24 s, another worker took its chunk, and the download continued. Whether any of those connections would have answered later was
not observed. The original "two silent workers for every download" fault was reproduced only in the deterministic tests.

## Exploratory follow-up: 50 MiB (`fair-20261204T025417Z.json`, one setup)
Superseded by the 3-setup, five-path 50 MiB run in `large-summary.md`; kept as recorded.
TorShare 4 workers 47.3 and 46.1 s; TorShare 1 worker 106.5 and 104.1 s; OnionShare's downloader failed its first attempt (no SOCKS
reply within its 30 s connect timeout) and then took 50.1 s. All completed files matched. One setup and one sample per path: no conclusion
beyond "setup overhead matters less and the single-stream rate varied by service". Details in `profile-summary.md`.

## Limits
One home network, one evening, one direction for the main run, 6 setups. Warm rounds within a setup share circuits. No statistical
significance is claimed. More circuits mean more Tor network load and more visible activity at the serving peer.
