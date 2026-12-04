# Same-server comparison: TorShare, OnionShare 2.7.3 and onionRush 1.2.0 (Pi serves, Mac downloads, 2026-12-04 AEDT)

Raw report: `rush-20261203T151549Z.json` (harness snapshot beside it). Harness: `../rush_bench.py` (imports `focused_bench.py`,
`compare_bench.py`, `twodevice_bench.py`, `os_client_helper.py` unchanged). Local compatibility checks: `compat-local-20261203T145546Z.json`
(`../compat_local.py`). Smoke run: `rush-20261203T145720Z-smoke.json`. No onion addresses or keys are in any report or log.
Model: claude-opus-5.5 per the Kiro session context (the "Max" tier is not visible from inside the session); no fallback observed.
One evening, one home network, 3 freshly created setups, 3 warm rounds each: **descriptive, mixed results.**

## Setup
| | Pi (sender, Ethernet) | Mac (recipient, Wi-Fi) |
|---|---|---|
| Tor processes | server node Tor (TorShare service) and OnionShare's own Tor, both the locally built 0.4.9.17 | client Tor, Homebrew 0.4.9.17 (used by every downloader) |
| Servers | TorShare `bde02cd9…` (open share); `onionshare-cli` 2.7.3 `--public --no-autostop-sharing` (no client authorisation) | – |
| Downloaders | – | TorShare `download()` (1 or 4 workers); OnionShare 2.7.3 `DownloadThread.run()` unmodified, headless, **not the GUI**; onionRush 1.2.0 real binary, commit `5ea0b49`, SHA-256 `db2b8e10…` (the build reviewed earlier), `-n 4 --sha256 <hash>` |

Every block: new Tor DataDirectories on both devices, new onion keys, a new OnionShare process whose own Tor started from new state; client and server-node
guards differed in all 3 blocks. **One TorShare service** was used by TorShare 1w, TorShare 4w and onionRush; **one OnionShare service** by OnionShare's
downloader and onionRush. The first downloader to touch each service (random order) made the first contact; the others' first downloads were "first-use".
Then 3 warm rounds in random order. 3 s pauses; 60 timed downloads; about 300 MiB.

Chunking matched: TorShare 4 workers and onionRush `-n 4` both split the 5 MiB file into four 1.25 MiB ranges.

What each total includes:
| Tool | Total measured | Checksum | Start-up |
|---|---|---|---|
| TorShare | `download()`: `/list`, transfer, SHA-256 against the listing, atomic save | yes, against the sharer's listed hash | none (runs in an existing process) |
| OnionShare | `DownloadThread.run()`: GET, save | none (it has nothing to compare against) | helper start (Python + Qt import) about 0.5 s, excluded and recorded separately |
| onionRush | the whole process: start, HEAD probe, 4 ranged chunks, per-chunk hashing, `--sha256` whole-file check | yes, against the hash given on the command line (it reported the check in 24 of 24 runs) | native binary, under 0.05 s before its first connection |
The harness re-hashed every saved file independently.

## Compatibility (checked before timing)
- **OnionShare's default auto-stop must be off.** Locally (`--local-only`, real OnionShare and real downloaders, fake SOCKS): with OnionShare's default
  auto-stop the server stopped after the first completed download ("Stopped because transfer is complete"), so a second download failed; and an onionRush
  4-circuit download **failed** ("1 completed, 3 failed"), because the server stopped after the first ranged response. With `--no-autostop-sharing`
  two onionRush and two OnionShare downloads all succeeded. All timed runs therefore used `--no-autostop-sharing`.
- **onionRush works with both servers** (HEAD + byte ranges): over real Tor on the disposable services, its files matched the known SHA-256 for both.
- **TorShare's client cannot download from an OnionShare server** (`error: HTTP 404`): TorShare asks for `/list` and `/file/<name>`, OnionShare serves `/download`.
  No protocol was changed to make them match. So "TorShare against the OnionShare server" was not measured.

## Verification on disposable services (before timing; all passed)
TorShare 1/4-worker downloads with matching checksums and 4 distinct circuits (Tor control events); bounded, suffix, 416 and multi-range behaviour; resume;
symlink, hidden-file and traversal probes all 404; **fail-closed with a dead proxy**. TorShare suite 153/153 on the Mac and on the Pi (21/21 security tests).

## Results (seconds)
| Question | Downloader | Server | Circuits per download | Access | Phase | n | Failed | Median | Range | Checksum OK |
|---|---|---|---|---|---|---|---|---|---|---|
| A | TorShare, 1 worker | TorShare | 1, reused | open | warm | 9 | 0 | 19.5 | 16.4–24.4 | 9/9 |
| A | TorShare, 4 workers | TorShare | 4, reused | open | warm | 9 | 0 | 15.1 | 10.6–69.7 | 9/9 |
| A | onionRush `-n 4` | TorShare | 5 (HEAD + 4), all new every time | open | warm | 9 | 0 | 21.9 | 17.6–25.3 | 9/9 |
| B | OnionShare downloader | OnionShare | 1, reused | public | warm | 9 | 0 | 15.8 | 13.6–40.7 | 9/9 |
| B | onionRush `-n 4` | OnionShare | 5, all new every time | public | warm | 9 | 0 | 22.7 | 17.6–115.1 | 9/9 |
| – | TorShare, 1 worker | TorShare | – | – | first contact / first use | 2 / 1 | 0 / **1** | 25.5 (23.6, 27.5) | – | 2/2 |
| – | TorShare, 4 workers | TorShare | – | – | first contact / first use | 1 / 2 | **1** / 0 | 23.0 (18.4, 27.6) | – | 2/2 |
| – | onionRush → TorShare | TorShare | – | – | first use | 3 | 0 | 50.9 | 34.8–134.0 | 3/3 |
| – | OnionShare downloader | OnionShare | – | – | first use | 3 | 0 | 21.5 | 18.7–29.6 | 3/3 |
| – | onionRush → OnionShare | OnionShare | – | – | first contact | 3 | 0 | 28.2 | 21.3–119.8 | 3/3 |

Warm samples in execution order (blocks 1, 2, 3, three each):
TorShare 1w 20.4, 23.9, 23.0 | 24.4, 19.1, 19.5 | 17.7, 16.4, 17.1 — TorShare 4w 12.4, 10.6, 11.3 | **69.7, 69.4, 69.7** | 15.1, 12.5, 15.5 —
onionRush→TorShare 17.6, 17.6, 25.3 | 19.5, 23.2, 21.9 | 22.9, 23.1, 18.4 — OnionShare 14.6, 17.7, 15.8 | 15.7, 15.6, 22.6 | 26.9, 40.7, 15.6 (order differs per block; see JSON) —
onionRush→OnionShare 115.1, 24.4, 21.0 | 17.9, 17.6, 22.7 | 62.4, 25.2, 22.2.

Failures (both kept): in block 2 the TorShare service did not answer its first two requests (two 60 s connection timeouts, one by each TorShare variant),
then worked. OnionShare's service in the same block did not have this problem. 0 failures for OnionShare and onionRush.

Paired warm ratios (same block and round; below 1 = first faster):
| Comparison | Kind | Median | First faster in | Per block |
|---|---|---|---|---|
| TorShare 4w / TorShare 1w | A, same service | 0.85 | 6/9 | 0.49, **3.57**, 0.85 |
| onionRush / TorShare 1w | A, same service | 1.10 | 3/9 | 0.86, 1.12, 1.29 |
| onionRush / TorShare 4w | A, same service | 1.42 | 3/9 | 1.66, 0.32, 1.52 |
| onionRush / OnionShare downloader | B, same service | 1.33 | 2/9 | 1.38, 1.31, 0.94 |
| TorShare 4w / onionRush→OnionShare | C, cross-server | 0.54 | 6/9 | 0.44, 3.89, 0.50 |
| TorShare 4w / OnionShare downloader | C, cross-server | 0.71 | 6/9 | – |
| TorShare 1w / OnionShare downloader | C, cross-server | 1.26 | 3/9 | 1.40, 1.26, 0.61 |

## Circuits and where the time went (warm medians)
| Downloader | New circuits for the service per download | First file byte after start | Spread of stream starts | Per-stream transfer |
|---|---|---|---|---|
| TorShare 1w | 0 (2 of 9 built new ones) | 1.7 | – | 17.6 |
| TorShare 4w | 0 (1 of 9 built one) | 1.8 | 2.7 | 5.5 |
| onionRush → TorShare | **5 in 9 of 9** | 9.2 | 4.0 | 5.7 |
| OnionShare downloader | 0 | 2.1 | – | 14.2 |
| onionRush → OnionShare | **5 in 9 of 9** | 8.5 | 5.6 | 6.0 |

**TorShare and onionRush did not run under identical circuit conditions.** TorShare reused its warm worker circuits; onionRush builds a new circuit for its HEAD
probe and each chunk on every download (a new random SOCKS identity per request, by design; it cannot be configured otherwise for downloads). Its four streams
moved data about as fast as TorShare's (5.7 vs 5.5 s per stream), but it spent about 9 s building circuits before the first file byte. For a 5 MiB file that
set-up cost outweighed the parallel transfer.

Block 2 TorShare 4w: in all three warm downloads, two of the four worker connections never connected (no SOCKS reply). After TorShare's 60 s connect timeout,
their chunks were moved to the two working circuits (failover worked, files were correct) and each download took about 69 s. It repeated every round because each
worker keeps the same SOCKS identity, and therefore the same Tor circuit group, for the whole session, and the failover does not remember a failing worker
between downloads. **This is a reliability defect in the experimental parallel mode** (not in the default single-worker mode). Not fixed in this bounded run.

Resources: the Pi's system CPU averaged 1–2% while serving (peak 38%, 51 °C); no sign of a device limit.

## What can and cannot be inferred
- **A (same TorShare service):** 4 workers were usually faster than 1 worker (6 of 9 rounds; 0.49 and 0.85 in two blocks) but were 3.6x slower throughout the
  block with two dead worker circuits. onionRush was not faster than TorShare's single stream (3 of 9) and slower than TorShare's 4 workers (3 of 9) on the
  same service, under the circuit difference above.
- **B (same OnionShare service):** parallel onionRush **did not** improve downloads from OnionShare in this test: slower than OnionShare's own single-stream downloader
  in 7 of 9 rounds (median ratio 1.33). This agrees with the earlier one-machine run (1.60).
- **C (cross-server):** TorShare 4w beat onionRush→OnionShare in 6 of 9 rounds and OnionShare's own downloader in 6 of 9, but servers, services and circuits all
  differ, so this cannot be attributed to the downloader. The previous focused run found TorShare 4w faster than OnionShare in 9 of 9; this run was weaker (6 of 9).
- More circuits per download means more network load and more visible activity at the serving peer; neither parallel tool is shown to improve anonymity.
- Not tested: OnionShare's protected (default) mode with onionRush, the OnionShare GUI, onionRush's `--adaptive` mode, other file sizes or networks, Mac->Pi.
