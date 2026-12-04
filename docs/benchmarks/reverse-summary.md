# Reverse direction, 5 MiB five-path comparison (Mac serves, Pi downloads, 2026-12-04 AEDT)

Raw report: `reverse-20261204T062638Z.json`, with the harness snapshot (`large_bench.py` sha `4da7179b…`) and the base harness it
imports (`fair_bench.py` sha `e638b8ef…`) beside it. Pre-check (1 MiB, one setup, initial attempts only, not pooled):
`reverse-20261204T061820Z-precheck.json`. Tables come from `../large_report.py`. Run: 17:26–18:36 Sydney. Model: claude-opus-5.5 per
the Kiro session context; no fallback observed.
**This is the Mac→Pi direction. It is reported separately from the Pi→Mac runs (`fair-summary.md` at 5 MiB, `large-summary.md` at
50 MiB) and is not pooled with them.**

## Conditions
| | Mac (sender) | Pi 5 (recipient) |
|---|---|---|
| Network | Wi-Fi | Ethernet, same home gateway |
| Tor | 0.4.9.17 Homebrew (TorShare's Tor and OnionShare's own Tor) | 0.4.9.17 built from the official tarball in a test directory |
| TorShare | `bcbf6c78…` on both | same |
| Servers | TorShare (open share); `onionshare-cli` 2.7.3 `--public --no-autostop-sharing` | – |
| Downloaders | – | TorShare `download()` 1 and 4 workers; OnionShare 2.7.3's unmodified `DownloadThread.run()`, headless (Python 3.13.5, PySide6 6.12.1); onionRush 1.2.0 built on the Pi from the same commit (`5ea0b49`) and `Cargo.lock` with rustc 1.100.1 in a test directory (binary sha `26585f8d…`), `-n 4 --sha256` |

As in the other runs, **public mode with auto-stop disabled is not OnionShare's default protected setup.** The Pi's onionRush is a
different binary from the Mac's (same source), so onionRush results in this direction are not a same-binary comparison with Pi→Mac.

## Design
Same method as `large-summary.md`: 6 fresh setups, one initial attempt and two warm rounds per path per setup (90 attempts, 450 MiB if
all completed), serial downloads, independent re-hashing, phases from what actually happened, waiting for background requests before
each trial. First contacts were balanced exactly (seed 20261206): each TorShare-server path went first on its service in 2 setups, each
OnionShare-server path in 3. Initial and warm orders were randomised and recorded. A light verification block passed (exposure probes
all 404, fail-closed proxy check passed, TorShare client against OnionShare: HTTP 404).

## Coverage and failures
**90 of 90 attempts ran; 87 completed with matching checksums; 3 failed; 435 MiB delivered.** No Tor start-up or publication failures
(the Mac's Tor for setup 2's server took 97.8 s to bootstrap; set-up time, not part of any download). No harness retries.
- **TorShare 4 workers, setup 6, first attempt on the fresh service (159.2 s, `ConnectTimeout`).** The `/list` request got no answer
  for 60 s; the HTTP library's one automatic retry opened a new connection, which got no SOCKS reply from Tor within 60 s.
- **TorShare 1 worker, setup 6, next attempt (604.8 s, interrupted).** The file list arrived after 31.5 s; the file stream then
  delivered 112 KB in 445 s and stopped. After TorShare's 120 s read timeout the download ended with "interrupted; run the same command to
  resume". It ran on an existing circuit (none was built for it). TorShare does not resume automatically or switch to a new circuit.
- **onionRush on the TorShare server, setup 5, first use (119.8 s).** Tor answered onionRush's first connection with SOCKS error 6
  ("TTL expired") after 119.8 s and onionRush exited with an error.
In both setups every other attempt succeeded, in 10.5–35.0 s. The next TorShare attempts in setup 6 took 16.3 s (1 worker) and
16.1 s (4 workers), on newly built circuits (1 of 1 and 3 of 4 new).

## Results (seconds)
| Downloader → server | Warm n | Warm median | Mean | Range | Failures (all 18 attempts) | MiB/s at median |
|---|---|---|---|---|---|---|
| TorShare 1 worker → TorShare | 11 | 17.2 | 19.7 | 14.7–35.0 | 1 | 0.29 |
| TorShare 4 workers → TorShare | 11 | 10.8 | 11.4 | 7.7–17.1 | 1 | 0.46 |
| onionRush 4 chunks → TorShare | 11 | 22.5 | 27.8 | 18.9–74.0 | 1 | 0.22 |
| OnionShare downloader → OnionShare | 12 | 19.7 | 18.3 | 10.2–23.1 | 0 | 0.25 |
| onionRush 4 chunks → OnionShare | 12 | 20.3 | 29.6 | 15.4–134.4 | 0 | 0.25 |

Every attempt, by setup:
| Path | Phase | s1 | s2 | s3 | s4 | s5 | s6 |
|---|---|---|---|---|---|---|---|
| TorShare 1w | first attempt / first use | 25.5 | 17.5 | 37.5 | 24.1 | 21.9 | **FAIL 604.8** (after the failed 4w contact) |
| | warm (or retry after own failure) | 15.0, 17.2 | 18.9, 21.7 | 16.2, 16.5 | 21.2, 25.2 | 35.0, 14.7 | 16.3 (retry), 15.3 |
| TorShare 4w | first attempt / first use | 17.4 | 24.5 | 27.7 | 14.0 | 15.6 | **FAIL 159.2** |
| | warm (or retry) | 7.7, 8.3 | 14.8, 13.0 | 12.0, 10.8 | 9.4, 10.5 | 10.8, 10.5 | 16.1 (retry), 17.1 |
| onionRush → TorShare | first attempt / first use | 24.4 | 66.0 | **135.3** | **141.4** | **FAIL 119.8** | 16.7 (after failed contact) |
| | warm (or retry) | 22.5, 19.0 | 21.5, 26.3 | 74.0, 30.5 | 23.5, 19.6 | 18.6 (retry), 19.0 | 31.4, 18.9 |
| OnionShare | first attempt / first use | 22.8 | 20.6 | 22.1 | 32.3 | 24.4 | 21.1 |
| | warm | 21.8, 19.9 | 10.2, 10.3 | 19.0, 19.7 | 19.8, 23.1 | 19.5, 20.7 | 19.7, 16.0 |
| onionRush → OnionShare | first attempt / first use | 20.5 | 20.0 | 23.1 | 21.9 | 23.2 | 17.8 |
| | warm | 22.7, 20.4 | 19.0, 20.6 | 17.4, 21.7 | **134.4**, 19.0 | 20.3, 15.4 | 25.1, 19.8 |

Paired warm comparisons (same setup and round; rounds after a failure are labelled "retry" and left out):
| Comparison | Pairs | Ratio of pooled medians | Median of paired ratios | Rounds first faster / slower | Setups first faster | Per-setup median ratio |
|---|---|---|---|---|---|---|
| A: TorShare 4w / TorShare 1w | 11 | 0.63 | 0.60 | 10 / 1 | 5 of 6 | 0.50, 0.69, 0.70, 0.43, 0.51, 1.12 |
| A: onionRush / TorShare 1w | 10 | 1.31 | 1.23 | 1 / 9 | 1 of 6 | 1.30, 1.18, 3.21, 0.94, 1.29, 1.24 |
| A: onionRush / TorShare 4w | 10 | 2.09 | 2.15 | 0 / 10 | 0 of 6 | 2.61, 1.73, 4.50, 2.19, 1.80, 1.11 |
| B: onionRush / OnionShare | 12 | 1.03 | 1.07 | 3 / 9 | 1 of 6 | 1.03, 1.93, 1.01, 3.80, 0.89, 1.25 |
| C (cross-server): TorShare 1w / OnionShare | 11 | 0.87 | 0.96 | 6 / 5 | 3 of 6 | 0.77, 1.98, 0.85, 1.08, 1.25, 0.96 |
| C (cross-server): TorShare 4w / OnionShare | 11 | 0.55 | 0.55 | 8 / 3 | 4 of 6 | 0.38, 1.36, 0.59, 0.46, 0.53, 1.07 |
| C (cross-server): TorShare 4w / onionRush→OnionShare | 11 | 0.53 | 0.55 | 11 / 0 | 6 of 6 | 0.37, 0.71, 0.59, 0.31, 0.61, 0.87 |

Where the time went (warm medians): first payload byte at 2.7 s (TorShare 1w and 4w), 2.0 s (OnionShare) and 9.2–9.4 s (onionRush,
which builds five new circuits per download); payload span 14.8 s (1w), 7.6 s (4w), 11.4 s (onionRush→TS), 17.4 s (OnionShare),
10.6 s (onionRush→OS). All warm TorShare and OnionShare downloads reused their circuits.

## Background requests
- Main run: after 1 of 90 downloads something was still active. The failed 4-worker attempt in setup 6 left one connection waiting for
  Tor's SOCKS reply; it ended 3.5 s later and the harness waited for it. No trial was flagged as possibly overlapping. One warm 4-worker
  download made a takeover (a chunk with no response for 10.1 s moved to another worker); nothing was left waiting when it finished.
- Pre-check (1 MiB): one 4-worker download finished while the request it had taken over (no SOCKS reply after 28.9 s) was still
  waiting. That worker thread ended 28 s after the download returned, when its 60 s connect timeout expired, and the relay connection
  ended 55 s after the return, when Tor finally answered. The harness waited the 55 s before the next trial. Such a request uses a Tor
  stream and circuit-building work but carries no payload; it cannot write to the file.

## Answers (this direction, this run)
- **A, same TorShare service.** 4 workers beat TorShare's single stream in 10 of 11 rounds and 5 of 6 setups (pooled ratio 0.63).
  onionRush was slower than both: than the single stream in 9 of 10 rounds and than 4 workers in all 10.
- **B, same OnionShare service.** onionRush with 4 chunks was slower than OnionShare's own downloader in 9 of 12 rounds and 5 of 6
  setups (pooled ratio 1.03), with one 134 s download.
- **C, cross-server (not a downloader comparison).** TorShare's single stream against OnionShare's downloader was inconclusive (6 of 11
  rounds, 3 of 6 setups, pooled ratio 0.87). TorShare 4 workers finished first in 8 of 11 rounds against OnionShare and 11 of 11 against
  onionRush on the OnionShare server.
- **Reliability.** TorShare had 2 failed attempts of 36, its first two in setup 6 on that setup's fresh service (one got the file
  list and then stalled on the file). onionRush had 1 of 36, OnionShare 0 of 18.

## Limits
One home network, one evening, 6 setups, 5 MiB. The server here is on Wi-Fi and the client on Ethernet, the reverse of the other runs;
direction effects cannot be separated from network-type effects. Warm rounds within a setup share circuits. No statistical
significance is claimed.
