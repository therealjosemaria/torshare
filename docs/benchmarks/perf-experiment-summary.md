# TorShare transfer-performance experiment: summary

Scope: 5 MiB random payload, one Mac, one network path, Tor 0.4.9.17, seven separate runs, each with its own fresh
isolated Tor daemon, fresh onion-service keys and fresh payload bytes. The runs were NOT independent in every respect;
see "Corrections and clarifications" at the end for exactly what was and was not independent. Descriptive results only. Not an anonymity or security evaluation,
and not a general speed ranking. Raw samples: `perf-20261202T*-tor.json` (each has a `.harness.py` snapshot).
Harness: `../benchmark_perf.py`.

## Runs
| Run | File | Arms | Purpose |
|---|---|---|---|
| R1 | perf-20261202T152150557581Z-tor.json | 14 | Full matrix: workers, chunk size, streams per circuit, plain GET, onionRush, OnionShare server |
| R2 | perf-20261202T155858227600Z-tor.json | 8 | Replicate of the promising subset, adds 3 workers |
| R3 | perf-20261202T162439916005Z-tor.json | 8 | Replicate on a fresh service |
| R4, R5 | perf-20261202T165520264076Z-tor.json, perf-20261202T172036693755Z-tor.json | 4 | Final source vs the preserved pre-experiment source |
| R6, R7 | perf-20261202T173709187233Z-tor.json, perf-20261202T175354889059Z-tor.json | 4 | A/A control: the same final source loaded twice |

## Definitions
- cold: first download of a service after publication. first-use: first download of an arm on a used service.
  warm: later rounds, arm order shuffled each round, service descriptor cached, client connection cache cleared.
- total: the whole native workflow. TorShare: `/list`, transfer, SHA-256, atomic save. plain: GET, write, SHA-256, rename.
  onionRush: whole process (HEAD probe, chunks, `--sha256`).
- Conns, circuits used and rendezvous circuits built come from a counting SOCKS relay and Tor control events.
  They exclude Tor cell overhead.
- Statistics: the per-round ratio (arm / reference in the same round) removes slow drift, but rounds inside one run
  share the same worker circuits, so **the independent unit is the run, not the round.**

## Results (warm downloads, seconds)
| Arm | Runs | n (failed) | Median | IQR | Min-Max | Per-run medians | Conns | Circuits | Rend. built | MiB down |
|---|---|---|---|---|---|---|---|---|---|---|
| ts-p1 (default) | 7 | 41 (0) | 26.5 | 28.1 | 15.7-73.4 | 17.2, 26.3, 25.6, 62.9, 21.8, 52.0, 23.5 | 1 | 1 | 0 | 5.00 |
| ts-p2 | 3 | 17 (0) | 17.5 | 7.5 | 10.6-28.2 | 15.1, 23.9, 20.6 | 2 | 2 | 0 | 5.00 |
| ts-p3 | 2 | 12 (1) | 13.7 | 6.1 | 11.8-31.4 | 13.4, 15.9 | 3 | 3 | 0 | 5.00 |
| ts-p4 | 7 | 41 (0) | 14.4 | 9.7 | 7.5-30.3 | 11.1, 10.9, 17.4, 20.6, 14.3, 19.5, 9.2 | 4 | 4 | 0 | 5.00 |
| ts-p4, 512 KiB chunks | 3 | 17 (1) | 15.3 | 8.8 | 9.0-34.9 | 11.5, 17.1, 20.6 | 4 | 4 | 0 | 5.00 |
| ts-p4, 256 KiB chunks | 1 | 5 (0) | 11.6 | 3.7 | 10.5-18.4 | 11.6 | 4 | 4 | 0 | 5.01 |
| ts-p2, 512 KiB chunks | 1 | 5 (0) | 20.9 | 12.5 | 13.3-46.2 | 20.9 | 2 | 2 | 0 | 5.00 |
| ts-p2, 2 streams on 1 circuit, 256 KiB | 1 | 5 (0) | 25.9 | 6.1 | 20.2-36.6 | 25.9 | 2 | 1 | 0 | 5.01 |
| ts-p4, 2 streams per circuit, 256 KiB | 1 | 5 (0) | 15.3 | 4.9 | 11.8-65.1 | 15.3 | 4 | 2 | 0 | 5.01 |
| plain single GET vs TorShare server | 3 | 17 (0) | 21.7 | 4.7 | 15.4-34.4 | 19.1, 21.6, 24.1 | 1 | 1 | 0 | 5.00 |
| plain single GET vs OnionShare 2.7.3 server | 3 | 17 (1) | 23.4 | 5.1 | 15.4-45.2 | 21.3, 26.1, 22.7 | 1 | 1 | 0 | 5.00 |
| onionRush n=2 vs TorShare server | 1 | 5 (0) | 23.5 | 3.0 | 20.7-27.1 | 23.5 | 3 | 3 | 3 | 5.00 |
| onionRush n=4 vs TorShare server | 3 | 17 (0) | 29.4 | 10.8 | 22.3-87.3 | 24.3, 30.7, 33.8 | 5 | 5 | 5 | 5.00 |
| onionRush n=4 adaptive 1 MB units | 1 | 5 (0) | 29.7 | 3.6 | 26.3-32.3 | 29.7 | 6 | 6 | 7 | 5.00 |
| onionRush n=4 vs OnionShare server | 1 | 5 (0) | 27.6 | 9.4 | 24.7-55.5 | 27.6 | 5 | 5 | 5 | 5.00 |
| preserved pre-experiment source, p1 | 2 | 12 (0) | 36.6 | 36.9 | 17.0-87.2 | 61.4, 20.5 | 1 | 1 | 0 | 5.00 |
| preserved pre-experiment source, p4 | 4 | 24 (0) | 13.5 | 6.4 | 8.0-70.3 | 16.1, 9.6, 26.0, 10.0 | 4 | 4 | 0 | 5.00 |
| final source loaded again (A/A), p4 | 2 | 12 (0) | 15.5 | 2.5 | 11.2-20.6 | 16.3, 14.1 | 4 | 4 | 0 | 5.00 |

## Paired ratios, one value per run (median of per-round arm/reference; below 1 = faster)
| Comparison | Per-run values | Median of runs |
|---|---|---|
| ts-p2 / ts-p1 | 0.77, 0.86, 0.79 | 0.79 |
| ts-p3 / ts-p1 | 0.58, 0.66 | 0.62 |
| ts-p4 / ts-p1 | 0.51, 0.49, 0.69, 0.31, 0.76, 0.36, 0.41 | 0.49 (7 of 7 runs faster) |
| ts-p4 at 512 KiB / ts-p4 default chunks | 1.28, 1.19, 1.39 | 1.28 (slower in 3 of 3) |
| ts-p1 / plain single GET (same server) | 1.08, 1.15, 1.06 | 1.08 |
| ts-p4 / plain single GET (same server) | 0.49, 0.51, 0.73 | 0.51 |
| onionRush n=4 / plain single GET (same server) | 1.45, 1.45, 1.40 | 1.45 |
| onionRush n=4 / ts-p4 (same server) | 2.98, 2.50, 2.22 | 2.50 |
| final p4 / preserved-source p4 | 1.16, 1.60, 1.00, 0.90 | 1.08 (no consistent direction) |
| A/A control: same code, different SOCKS identities | 0.93, 1.61 | spread of identical code |

## Failures (7 of 310 attempts, all preserved in the raw reports; corrected 2026-12-03)
Recounted from the raw JSON: 3 `ConnectionError` + 3 `ConnectTimeout` + 1 `ValueError` = 7.

| Run | Arm | Phase | Error | Time | Bytes received (SOCKS link) | Detail |
|---|---|---|---|---|---|---|
| R2 | ts-p3 | warm | ConnectionError | 5.4 s | 12 (handshake only) | Tor connection failure, no payload |
| R3 | ts-p4-512K | warm | ConnectionError | 0.5 s | 12 (handshake only) | Tor connection failure, no payload |
| R3 | plain-O | warm | ConnectionError | 120.1 s | 315,409 (about 6% of the file) | failed mid-transfer, not before it |
| R5 | ts-p4 | first-use | ValueError (harness: "no file published") | 183.1 s | 2,622,324 (50%) | app output: `interrupted (ConnectTimeout); 2/4 chunks kept`; the download stopped part-way, nothing was published |
| R7 | ts-p1 | cold | ConnectTimeout | 60.0 s | 2 | first contact with the fresh service |
| R7 | ts-p1 | cold | ConnectTimeout | 60.0 s | 2 | same |
| R7 | ts-p1 | cold | ConnectTimeout | 60.0 s | 2 | same; the arm then succeeded in later rounds |

No checksum failure, no corrupt file published, no leftover partial files.
Retries: two warm p4 downloads used extra connections (7 and 6 instead of 4).

## Not directly comparable
- Services differ (TorShare ThreadingHTTPServer vs OnionShare 2.7.3 Flask/Waitress). Both were `--public` and published by the
  harness with the same stem call. OnionShare's own Tor integration and default client auth were not exercised.
- The "OnionShare standard download" is a benchmark client that reproduces the v2.7.3 desktop downloader's request strategy
  (one streaming GET, timeout 30/30). The GUI client was not run.
- TorShare's native client can only talk to a TorShare server. OnionRush needs HEAD, so a HEAD handler was added to the
  TorShare server for this test; onionRush's own server-side differences are not measured.
- OnionRush draws a fresh SOCKS identity for every chunk attempt and keeps no idle connections, so it builds new circuits on
  every download by design. It cannot be configured otherwise for downloads.
- Cross-service ratios mix server, circuit and time effects. Only same-service ratios are used for conclusions.

## Limits
One machine, one network, 5 MiB only, 2 to 7 runs per arm, about 1.5 GiB of payload moved in total. Circuit choice is random and
persists across the rounds of a run, so run-to-run spread (identical code differed 0.93 to 1.61) is the honest noise level.
Not tested: files other than 5 MiB, more than 4 workers, different Tor versions, independent machines, anonymity or traffic analysis.

## Corrections and clarifications (2026-12-03)
The original text of this file is preserved with its SHA-256 in `~/torshare-backups/pre-twodevice-20261203-150733/`.

1. **Old TorShare/Tor processes.** Both statements were about different moments and are both consistent with the evidence.
   - End of the earlier paired-benchmark task (about 23:45 AEDT, 2 Dec): two Tor processes owned by two `torshare.py` instances
     (started 19:33 and 19:34 AEDT, matching `peer.sh a` and `peer.sh b`) were running.
   - Start of the performance task (01:51 AEDT, 3 Dec): no such processes existed.
   - Evidence for when they ended: the Tor `state` files of `~/.torshare-a` and `~/.torshare-b` were last written at 01:40:35 and
     01:40:38 AEDT (14:40 UTC, 2 Dec); only file timestamps were read, no keys or contents. The Mac did not reboot (uptime 21 days).
     The saved session log shows no activity of mine between about 13:10 UTC and the performance task's first message at 14:50:03 UTC,
     so the processes ended while I was idle. My harness stops only the Tor process it launched. A text search of the session found no
     kill command aimed at them.
   - Not determinable: why they ended. A state-file write is consistent with a clean exit, but Tor also writes it periodically, so the
     timestamps alone do not prove an exit time. Please confirm if you closed them.
2. **Failure count.** 7 is correct (3 + 3 + 1, table above). An earlier chat message grouped "four" connection errors or a timeout
   and then listed the three cold timeouts again, which made the categories look like 8. That was a wording error, not an extra failure.
   Two statements in this file were also wrong and are fixed above: "zero bytes received" (R3 plain-O had 315,409 bytes; R5 had 2.6 MB)
   and "cause not captured" for R5 (the app output was saved).
3. **What "7 of 7 independent runs" means.** Independent: each run was a separate Python process with its own freshly started Tor
   daemon (empty DataDirectory, fresh consensus, bootstrap 10.5 to 13.6 s), freshly generated onion-service keys (`NEW` ED25519-V3),
   a fresh random payload (seven different SHA-256 values), new SOCKS identities and newly built circuits. Not independent: all runs
   used the same Mac, home network and uplink, Tor 0.4.9.17 with the same configuration, identical TorShare code (same source hash),
   and the same operator and harness. They ran back to back between 15:21 and 18:05 UTC with 1 to 4 minutes between them, so slowly
   varying network conditions were shared. R2/R3 and R6/R7 were launched from one chained command. R4 to R7 were added after seeing
   R1 to R3 (to check for a regression and to measure A/A spread); no completed run containing both 1-worker and 4-worker arms was
   excluded. Onion-service ids and guard relays were deliberately not recorded, so whether any two runs picked the same guard cannot
   be determined. "7 of 7" therefore means: in each of seven separately built Tor and service setups on one home connection, the
   median per-round ratio was below 1. It is not seven independent samples of "the internet".
4. **Clocks.** Shell time on this Mac is AEDT (UTC+11); the JSON reports use UTC. The performance runs (15:21 to 18:05 UTC) were
   02:21 to 05:05 AEDT on 3 Dec, after the 01:51 AEDT backup.
5. **Later source change (2026-12-03).** The source measured in R1 to R7 (`torshare.py`, SHA-256 `b92093fa…`) had a stale-hash cache on the client
   verification path, found when the test suite was run on a Raspberry Pi (ext4 has coarse timestamps). It was fixed afterwards (new hash `19c364e6…`):
   client verification is now uncached and the server's listing cache ignores recently modified files. R1 to R7 were not affected: every published
   file in them was also verified independently by the harness against the payload bytes, and APFS timestamps are nanosecond-precise. The fix does not
   change the download logic or timing. See `twodevice-summary.md`.
