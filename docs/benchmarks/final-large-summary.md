# Final 50 MiB five-path comparison after the stall and file-list fixes (Pi serves, Mac downloads, 4–5 Dec 2026 AEDT)

Raw report: `final-large-20261204T110628Z.json`, with snapshots of the harness (`.harness.py` = `final_bench.py`, sha `3c87562b…`)
and the modules it imports unchanged (`.large_bench.py` `4da7179b…`, `.fair_bench.py` `e638b8ef…`). Tables were computed from the
raw samples by `../final_report.py` (which uses `../large_report.py`). Run: 22:06–00:07 Sydney, after a 1 MiB smoke run on one
machine (21:58–22:06, `final-large-20261204T105812Z-smoke.json`, not pooled). Model: claude-opus-5.5 per the Kiro session
context; no fallback observed.
**TorShare `1392add8…` (this pass). Not pooled with the earlier 50 MiB run (`large-summary.md`, TorShare `bcbf6c78…`) or with any
5 MiB run.**

## Conditions
Same as `large-summary.md`: Pi 5 on Ethernet serving, Mac on Wi-Fi downloading, one home gateway, Tor 0.4.9.17 in every process
(checked), TorShare on both nodes `1392add8…`, `onionshare-cli` 2.7.3, OnionShare 2.7.3's unmodified `DownloadThread.run()` run
headless (not the GUI), onionRush 1.2.0 (commit `5ea0b49`, binary `db2b8e10…`) with `-n 4 --sha256`.
**The OnionShare share was public with auto-stop disabled (`--public --no-autostop-sharing`). That is not OnionShare's default
protected setup**, which needs a client key and stops after the first download.
Timing boundaries differ by tool: TorShare's time includes its `/list` lookup, SHA-256 check and rename; OnionShare's downloader
has no checksum, and its Python start-up (about 0.5 s) is excluded; onionRush's time is the whole process including its HEAD
probe and SHA-256 check. The harness re-hashed every saved file itself.
The TorShare/onionRush comparison is on the same TorShare service, but not on the same circuits: onionRush built 5–9 new circuits
per download. In warm downloads TorShare's single stream reused its circuit in 4 of 5, and its 4 workers reused all four circuits
in 2 of 5 (the other 3 built 3 or 4 new ones).

**Retention:** The test-only retention layer recorded 547 intercepted removal operations on the two devices; according to
the run report, their contents were kept in retention stores and none was refused. Original directory entries could be moved
or unlinked as part of that process, so retention does not mean the original paths were left untouched. The harness no
longer removes download folders: all 45 are kept. Some Pi `/tmp` retention was volatile across reboot.

## Design
3 fresh setups (new Tor state and onion keys on both devices, a new OnionShare process with its own Tor), one TorShare and one
OnionShare service per setup, one initial attempt and two warm rounds per path: **45 attempts planned, 45 run.** First contact,
planned in advance (seed 20261208): on the TorShare service TorShare 4 workers went first in setup 1, TorShare 1 worker in setup 2
and onionRush in setup 3; on the OnionShare service onionRush in setup 1 and OnionShare's downloader in setups 2 and 3 (two paths in
three setups cannot be split evenly). Initial and warm orders were random and are recorded. Downloads ran one at a time; before
each, the harness waited until nothing from the previous download was active (limit 240 s; waits not counted in any time).
Verification block first: exposure probes all 404, fail-closed proxy check passed, TorShare client on OnionShare gets HTTP 404.

## Coverage and failures
**40 of 45 completed, all 40 checksums matched (2,000 MiB delivered); 5 failed. No Tor start-up or publication failures; no
harness retries.** Every failure is kept:
| Attempt | Path | Time | What happened |
|---|---|---|---|
| s1 initial (first contact) | TorShare 4 workers | 122.0 s | `/list` got no SOCKS reply from Tor in 60 s; the new single retry got none in 60 s either |
| s1 warm round 1 | OnionShare downloader | 114.2 s | the response stopped after 22.9 MiB; OnionShare's 30 s read timeout ended the download |
| s1 warm round 2 | OnionShare downloader | 30.0 s | no SOCKS reply within its 30 s connect timeout |
| s2 initial | onionRush → TorShare | 120.1 s | Tor answered its connection with SOCKS error 6 ("TTL expired") after 120 s |
| s3 initial | TorShare 1 worker | 537.3 s | 44.4 of 52.4 MB arrived over 532 s, then the connection broke; TorShare reported "interrupted; run the same command to resume" |
Each path's next attempt in the same setup succeeded, except OnionShare in setup 1, where both warm rounds failed. By path: TorShare 1 worker 1 of 9, TorShare 4 workers 1 of 9, onionRush →
TorShare 1 of 9, OnionShare's downloader 2 of 9, onionRush → OnionShare 0 of 9.

## Results (seconds)
| Downloader → server | Warm n | Warm median | Mean | Range | Failures (all 9 attempts) | MiB/s at median |
|---|---|---|---|---|---|---|
| TorShare 1 worker → TorShare | 5 | 171.8 | 177.1 | 149.2–219.7 | 1 | 0.29 |
| TorShare 4 workers → TorShare | 5 | 64.0 | 69.8 | 45.5–98.5 | 1 | 0.78 |
| onionRush 4 chunks → TorShare | 5 | 139.3 | 140.8 | 100.6–196.1 | 1 | 0.36 |
| OnionShare downloader → OnionShare | 4 | 113.3 | 114.4 | 102.1–129.0 | 2 | 0.44 |
| onionRush 4 chunks → OnionShare | 6 | 77.1 | 108.8 | 49.9–212.9 | 0 | 0.65 |
"Warm" includes only downloads after the same path had already succeeded in that setup; a success right after a path's own
failure is listed separately below.

Every attempt, by setup:
| Path | Phase | s1 | s2 | s3 |
|---|---|---|---|---|
| TorShare 1w | first attempt / first use | 329.4 | 333.5 | **FAIL 537.3** |
| | warm (or retry after own failure) | 171.8, 149.2 | 191.7, 219.7 | 89.7 (retry), 153.0 |
| TorShare 4w | first attempt / first use | **FAIL 122.0** | 61.7 | 60.0 |
| | warm (or retry) | 46.0 (retry), 64.0 | 82.3, 98.5 | 45.5, 58.5 |
| onionRush → TorShare | first attempt / first use | 52.1 (after the failed contact) | **FAIL 120.1** | 264.4 |
| | warm (or retry) | 164.3, 139.3 | 77.4 (retry), 103.7 | 196.1, 100.6 |
| OnionShare | first attempt / first use | 134.7 | 104.1 | 554.4 |
| | warm | **FAIL 114.2**, **FAIL 30.0** | 102.1, 129.0 | 109.2, 117.5 |
| onionRush → OnionShare | first attempt / first use | 115.7 | 43.9 | 230.8 |
| | warm | 50.7, 55.1 | 49.9, 99.2 | 212.9, 185.0 |

Paired warm comparisons (same setup and round; failures and retries leave fewer pairs):
| Comparison | Pairs | Ratio of pooled medians | Median of paired ratios | Rounds first faster / slower | Setups first faster |
|---|---|---|---|---|---|
| A: TorShare 4w / TorShare 1w | 4 | 0.37 | 0.43 | 4 / 0 | 3 of 3 |
| A: onionRush / TorShare 1w | 4 | 0.81 | 0.80 | 4 / 0 | 3 of 3 |
| A: onionRush / TorShare 4w | 4 | 2.18 | 1.95 | 0 / 4 | 0 of 3 |
| B: onionRush / OnionShare | 4 | 0.68 | 1.17 | 2 / 2 | 1 of 2 |
| C (cross-server): TorShare 1w / OnionShare | 3 | 1.52 | 1.70 | 0 / 3 | 0 of 2 |
| C (cross-server): TorShare 4w / OnionShare | 4 | 0.56 | 0.63 | 4 / 0 | 2 of 2 |
| C (cross-server): TorShare 4w / onionRush→OnionShare | 5 | 0.83 | 0.99 | 3 / 2 | 1 of 3 |

Where the time went (warm medians): the first payload byte arrived at 3.4–3.7 s for TorShare and OnionShare and at 8.9–9.5 s for
onionRush; the payload span was 167 s (TorShare 1w), 61 s (4w), 94 s (onionRush→TS), 110 s (OnionShare), 68 s (onionRush→OS).
TorShare's single stream ran at 0.29 MiB/s at its median: the slowest warm median overall, and the slowest path in setups 1
and 2 (in setup 3 onionRush → OnionShare was slower). The slowest single streams
in this run were TorShare's 537 s failure (0.08 MiB/s), OnionShare's first attempt in s3 (554 s, 0.09 MiB/s) and TorShare's
first downloads in s1 and s2 (329–334 s).

## What the fixes did over real Tor
- **Stall recovery: not exercised.** None of the 8 TorShare 4-worker transfers had a request that stalled after its body began,
  so there were no stall takeovers, cancellations, superseded requests or leftovers (all 0). The fix is covered by the
  deterministic tests only; this run neither confirms nor refutes its benefit on Tor.
- **File-list retry: used once, did not help.** In the s1 failure both attempts got no SOCKS reply, so the retry made that failed
  attempt 62 s longer (122 s instead of about 60 s). It rescued nothing in this run. 17 other TorShare lookups needed one attempt.
- **Background requests:** after 2 of 45 downloads (the TorShare 4-worker failure and the OnionShare 30 s failure) one relay
  connection was still waiting for Tor's SOCKS reply; the harness waited 59.4 s and 89.3 s for Tor to answer before the next
  trial. No TorShare worker thread was ever left running. No trial was flagged as overlapping.
- **Duplicate traffic:** bytes through the client relay per completed download were 1.0000–1.0001 × the file size for every path.

## Compared with the earlier 50 MiB run (`large-summary.md`, TorShare `bcbf6c78…`, same design, 1 failure in 45)
The network was slower in this run for every single-stream path: TorShare 1 worker 171.8 s against 105.3 s, OnionShare's
downloader 113.3 s against 87.2 s, onionRush → TorShare 139.3 s against 88.3 s. TorShare 4 workers was similar (64.0 s against
62.4 s), and so was onionRush → OnionShare (77.1 s against 59.7 s). Five attempts failed (one each for TorShare 1w, TorShare 4w
and onionRush → TorShare, two for OnionShare) against one. On the TorShare service the comparisons pointed the same way as before: TorShare
4w ahead of TorShare 1w and of onionRush, onionRush ahead of TorShare 1w. On the OnionShare service onionRush against OnionShare's
downloader stayed mixed. These are different evenings, so the differences are not attributed to the code change.

## Resources (warm medians per download)
Pi: TorShare's and OnionShare's server processes used 0.2–0.4 s of CPU and Tor 4.0–4.5 s per 50 MiB. Mac: Tor 5.3–6.4 s; the
downloading processes 3.1–4.3 s. No path was CPU-bound.

## Not run
The 5 MiB Mac → Pi comparison was not run: the smoke run and this run used the two-hour real-Tor budget (21:58–00:07). The earlier
reverse run (`reverse-summary.md`, TorShare `bcbf6c78…`, 6 setups) remains the only reverse-direction data.

## Limits
One home network, one evening, one direction, 3 setups, 4–6 warm samples per path and 3–5 pairs per comparison. Warm rounds within
a setup share circuits. No statistical significance is claimed and no general ranking follows. More circuits mean more Tor
network load and more visible activity at the serving peer.
