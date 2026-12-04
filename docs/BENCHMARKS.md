# TorShare benchmarks: index (as of 2026-12-04)

All runs used synthetic random files, fresh test Tor state and onion keys, and real Tor between a Raspberry Pi 5 (Ethernet) and a
Mac (Wi-Fi) on one home network, unless noted. Results from different directions and file sizes are never pooled. Every completed file was independently re-hashed. No run establishes a general speed
ranking, statistical significance or any anonymity property. Full reports are in `benchmarks/`. Raw JSON, the exact harness snapshot for
each run, dependency lists and reproduction steps are in a sanitized reproducibility package that is kept locally and has not been
published yet.

| Run | TorShare code | Design | Main finding | Report |
|---|---|---|---|---|
| `final-large-20261204T110628Z` | `1392add8` (stall recovery, file-list retry) | **Pi→Mac, 50 MiB**, 5 paths, 3 fresh setups, 45 attempts; intercepted file removals retained separately | 40 of 45 completed: TorShare 1w 1/9, 4w 1/9, onionRush→TorShare 1/9, OnionShare 2/9, onionRush→OnionShare 0/9 failed. Warm medians: TorShare 4w 64.0 s, 1w 171.8 s, OnionShare 113.3 s, onionRush→OnionShare 77.1 s, onionRush→TorShare 139.3 s. 4w vs 1w faster 4/4 rounds; 1w slower than OnionShare 3/3 and than onionRush 4/4; onionRush slower than TorShare 4w 4/4. Stall recovery not triggered over Tor; the file-list retry ran once and did not help. Reverse direction not run (time budget). | `benchmarks/final-large-summary.md` |
| `large-20261204T045649Z` | `bcbf6c78` | **Pi→Mac, 50 MiB**, 5 paths, 3 fresh setups, 45 attempts | 44 of 45 completed (TorShare 4 workers failed once at the file list). Warm medians: TorShare 4w 62.4 s, 1w 105.3 s, onionRush→OnionShare 59.7 s, OnionShare 87.2 s, onionRush→TorShare 88.3 s. 4w vs 1w faster 5/5 rounds; 1w slower than OnionShare 4/6; onionRush faster than TorShare 1w 4/6 and than OnionShare 4/6, slower than TorShare 4w 4/5. Long downloads came from stalled streams in both TorShare and onionRush. | `benchmarks/large-summary.md` |
| `reverse-20261204T062638Z` | `bcbf6c78` | **Mac→Pi, 5 MiB**, 5 paths, 6 fresh setups, 90 attempts | 87 of 90 completed (TorShare 2 of 36, onionRush 1 of 36, OnionShare 0 of 18 failed). 4w vs 1w faster 10/11 rounds (10.8 vs 17.2 s); 1w vs OnionShare inconclusive (6/11); onionRush slower than TorShare 4w 10/10 and than OnionShare 9/12. | `benchmarks/reverse-summary.md` |
| `fair-20261204T014350Z` | `bcbf6c78` (worker-recovery fix) | Pi→Mac, 5 paths, 6 fresh setups, 90 attempts, boundary-accurate timing | 4 workers vs 1: faster in 10/12 rounds, 6/6 setups (14.0 vs 17.7 s). Single stream vs OnionShare's downloader (public share): inconclusive (TorShare faster in 5/12 rounds, 3/6 setups; 17.7 vs 16.7 s). onionRush slower than TorShare 4 workers in 12/12 rounds and slower than OnionShare's downloader in 9/12. 0 failures. | `benchmarks/fair-summary.md` |
| `fair-20261204T025417Z` (exploratory, superseded by `large-…`) | `bcbf6c78` | Pi→Mac, 50 MiB, one setup, TorShare 1w/4w and OnionShare | 4 workers 46–47 s vs 1 worker 104–106 s; OnionShare 50.1 s after its first attempt failed (30 s timeout). One setup only. | `benchmarks/profile-summary.md` |
| `rush-20261203T151549Z` | `bde02cd9` (before the fix) | Pi→Mac, same 5 paths, 3 setups | 4 workers vs 1 faster in 6/9 rounds; one setup had two silent workers costing about 69 s per download (the defect since fixed). | `benchmarks/rush-summary.md` + corrections |
| `focused-20261203T134726Z` | `bde02cd9` | Pi→Mac, separate service per path, 3 setups + 1 Mac→Pi | 4 workers vs OnionShare public: faster in 9/9 rounds (3/3 setups); single stream vs OnionShare: 3/9. | `benchmarks/focused-summary.md` |
| `compare-20261203T083106Z` | `19c364e6` | both directions, 4 warm samples per cell, shared services after verification | single stream slower than OnionShare in 7/7 rounds (not repeated later); results mixed by direction | `benchmarks/compare-summary.md` |
| `twodevice-20261203T045105Z` and `…102809Z` | `19c364e6`, `d31e8cc4` | TorShare only, 1 vs 4 workers, both directions | 4/1 median ratios 0.49–0.64 in warm rounds; slower right after `NEWNYM` | `benchmarks/twodevice-summary.md` |
| `perf-20261202T*` (7 runs) | `b92093fa` | one Mac, many TorShare variants, plain GET, onionRush | 4 workers vs 1 lower median in 7 of 7 runs | `benchmarks/perf-experiment-summary.md` |

Known corrections to earlier reports: `benchmarks/corrections-20261204.md`.

Harness and helper file names mentioned in the reports (`large_bench.py`, `fair_bench.py`, `timing_relay.py`, `os_client_helper*.py`,
`*.harness.py` snapshots) belong to the benchmark workspace and the reproducibility package, not to this repository.

Timing definitions (latest run): TorShare's time includes the file-list lookup, the transfer, SHA-256 verification and saving;
OnionShare's includes the download and saving (it has no checksum; its process start-up is excluded); onionRush's is the whole process
including its own hash check. The OnionShare server ran `--public --no-autostop-sharing`, which is not its default protected setup.

Local ceilings (no Tor, `profile-local-*.json`): TorShare's server and client moved 64 MiB at 48–1,812 MiB/s on loopback and SHA-256 ran
at 1,241–1,715 MiB/s, against 0.04–1.8 MiB/s of payload over Tor (completed downloads in the runs above). Per 5 MiB download over Tor, TorShare's process used about 0.4 s CPU on the Mac
(including the measuring relay) and 0.05 s on the Pi; the Tor processes used 0.5–1.0 s.
