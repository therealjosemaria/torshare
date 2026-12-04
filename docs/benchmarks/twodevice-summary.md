# TorShare: Mac and Raspberry Pi, 1 worker vs 4 workers (2026-12-03)

Raw report: `twodevice-20261203T045105Z.json` (harness snapshot beside it). Harness: `../twodevice_bench.py`.
Service addresses, keys and credentials are not in any report. Descriptive results from one run on one home network.
Not an anonymity or security evaluation. No OnionShare comparison was run in this experiment.

## Setup (same on both devices unless stated)
| | Mac | Raspberry Pi |
|---|---|---|
| Hardware | Apple M1 Pro, 8 cores, 16 GB | Pi 5, 4 x Cortex-A76, 8 GB |
| OS / Python | macOS 26.6.1, Python 3.12.0 | Debian 13, aarch64, Python 3.13.5 |
| Tor (fresh isolated instance) | 0.4.9.17 (Homebrew) | 0.4.9.15 (Debian package unpacked in user space) |
| Network | Wi-Fi (`en0`) | Ethernet (`eth0`), Wi-Fi interface down |
| Tor bootstrap / service publication | 15.7 s / 5.6 s | 14.5 s / 7.1 s |
| Setup attempts / failures | 1 / 0 | 1 / 0 |
| TorShare source SHA-256 | `19c364e6…` | `19c364e6…` (identical) |
| Harness SHA-256 | `5ce8f110…` | `5ce8f110…` (identical) |
| Payload | the same 5 MiB `os.urandom` file on both (SHA-256 `2ddc51c9…`), verified after copying | |

Both devices share one home gateway (<lan-ip>) but not one link type. The SSH control channel used Tailscale (tiny traffic).
Sharing/auth: each sender served a generated dummy share through a fresh public ephemeral onion service (v3, no client authorisation,
no password), identical on both devices. The share held the 5 MiB benchmark file, a 1 MiB verification file, a hidden file and a symlink to a file outside the share.

## Design
Both directions were run in one session, interleaved, with arm order shuffled (seed 20261203). Phases: **cold** (first download after
publication, 1 worker), **first-use** (first 4-worker download, new circuits), **warm** (service descriptor cached, worker circuits persist, client connection cache cleared
before each download), **refresh** (first download after `NEWNYM` on both Tors, which clears circuits and descriptors). Two circuit blocks: warm rounds 1-3, `NEWNYM`,
refresh round 4, warm rounds 5-6. 28 benchmark downloads, about 140 MiB, 2 s pause between downloads. "Total" = the whole `download()`:
`/list`, transfer, SHA-256, atomic save. Every published file was independently re-hashed.

## Verification before any speed measurement (both directions, over real Tor)
All passed: 1- and 4-worker downloads with matching checksum; **4 workers used 4 distinct Tor circuits and 4 SOCKS identities** (Tor control events), 1 worker used 1;
bounded range `100-199`, suffix `-50`, open-ended, `416` with `bytes */size`, multiple ranges rejected; resume from a partial file; symlink, hidden-file,
`..%2F`, `%2E%2E%2F` and absolute-path probes all `404` and the outside marker never returned; the listing excludes hidden and symlinked files;
**a dead Tor proxy failed the download with no direct connection** (connection attempts only to the dead proxy port, 0 connections to a decoy proxy named in `HTTP_PROXY`).

## Results, warm downloads (seconds; 5 per cell; 0 failures, 0 retried requests, 0 extra connections)
| Direction | Workers | Samples (execution order) | Median | Range | Transfer-only median | Circuits (verified) |
|---|---|---|---|---|---|---|
| Mac sends, Pi downloads | 1 | 27.0, 31.7, 25.0, 28.7, 20.4 | 27.0 | 20.4-31.7 | 24.5 | 1 |
| Mac sends, Pi downloads | 4 | 10.8, 16.2, 11.2, 14.9, 12.7 | 12.7 | 10.8-16.2 | 10.7 | 4 |
| Pi sends, Mac downloads | 1 | 16.6, 15.4, 19.7, 19.1, 18.6 | 18.6 | 15.4-19.8 | 16.2 | 1 |
| Pi sends, Mac downloads | 4 | 9.9, 9.8, 11.5, 12.9, 13.1 | 11.5 | 9.8-13.1 | 9.2 | 4 |

Paired per-round ratio, 4 workers / 1 worker (below 1 = 4 workers faster): Mac->Pi **0.51** (4 workers faster in 5 of 5 rounds; circuit block 1: 0.45, block 2: 0.57);
Pi->Mac **0.64** (5 of 5; block 1: 0.60, block 2: 0.69).

| Other phases (one sample each) | Mac -> Pi | Pi -> Mac |
|---|---|---|
| Cold, 1 worker | 25.8 s | 17.9 s |
| First-use, 4 workers (new circuits) | 14.0 s | 10.3 s |
| Refresh after `NEWNYM`, 1 worker | 20.3 s | 17.6 s |
| Refresh after `NEWNYM`, 4 workers | 37.9 s | 24.6 s |

Observation: right after circuits and descriptors were cleared, 4 workers were **slower** than 1 worker in both directions (ratio 1.86 and 1.40, n=1 each).
Hypothesis, not tested here: building four new rendezvous circuits costs more than one.

Exact bytes received by the downloader (SOCKS link, includes HTTP and SOCKS headers): 5,243,496 for 1 worker and 5,244,431 for 4 workers, for a 5,242,880-byte payload
(the extra 935 bytes are four ranged requests' headers). Downloader NIC receive counters were 5.46-5.61 MiB per download (includes Tor cell overhead and any other traffic on that interface).

## Device resource observations (warm, 0.5 s sampling)
| Role | System CPU mean (peak of peaks) | Tor CPU mean (peak) | App CPU mean | Memory |
|---|---|---|---|---|
| Pi downloading, 1 / 4 workers | 1% (28% / 16%) | 2.0% (14%) / 3.5% (16%) | 0.6% / 0.9% | Tor 31 MB, app 60 MB; at least 5.9 GB free |
| Pi sending, 1 / 4 workers | 1% (18% / 22%) | 2.7% (30%) / 4.1% (22%) | 0.3% | same |
| Mac sending, 1 / 4 workers | 15% (38% / 42%) | 2.5% (13%) / 3.4% (12%) | 0.6% / 0.7% | Tor 19 MB, app 40 MB |
| Mac downloading, 1 / 4 workers | 17% / 16% (45% / 43%) | 3.8% (16%) / 4.9% (20%) | 1.8% / 3.0% (one 74% spike) | same |

Across all windows the Pi's system CPU peaked at 32%, its temperature at 52 C, the throttling flag read `0x0` at every window start and end, and available memory never fell below 5.9 GB.
At least one 0.5 s sample on a single Pi core reached 100%, so a short single-core burst is not excluded. The Mac's CPU figures include other apps (load average 2-6).
Interpretation: nothing here suggests a sustained Pi CPU, memory or thermal limit; this does not prove the Pi was not a bottleneck, and the limit is more likely in the Tor circuits or home link (untested).

## Findings in plain terms
- Warm 5 MiB downloads: 4 workers took about half to two thirds of the single-worker time in both directions (ratios 0.51 and 0.64, all 10 paired warm rounds favoured 4 workers).
  This agrees in direction and size with the one-machine result (median ratio 0.49, range 0.31 to 0.76).
- Not supported or untested: a benefit for the first download after circuit renewal (1 sample each, 4 workers slower); other file sizes; more than 4 workers; other networks.
- The 1-worker Mac-to-Pi time (27 s) was longer than Pi-to-Mac (18.6 s). Possible causes (Wi-Fi vs Ethernet, Tor 0.4.9.17 vs 0.4.9.15, circuit luck) were not separated.

## Limits
One run, one home network, two physical devices, 5 warm samples per cell from two circuit draws per arm and direction (rounds within a block share worker circuits). Tor and Python versions differ between the devices.
The Mac was on Wi-Fi and carried other load. Not independent of the earlier one-machine runs (same operator, home and code lineage). No claim is made about privacy, anonymity or security,
and none about OnionShare. Opening several concurrent circuits to one service is visible to that service and to network observers; this was not studied.

## Things found and fixed during preparation
- The existing suite passed on the Mac (123/123) but failed 2 tests on the Pi (ext4 coarse timestamps). One was a test assumption (ETag test, fixed). The other was a real defect:
  a client-side hash cache could accept a same-size rewritten file as verified (reproduced deterministically on the Mac too). Client verification is now uncached and the server listing
  cache ignores files modified within 2 s. New tests: `tests/test_hash_integrity.py` (7). Suite after the fix: **130/130 on the Mac and 130/130 on the Pi**.
- A first dry run of the harness aborted on a bug in my controller (report preserved: `twodevice-20261203T043154Z-smoke.json`); the second passed. A self-test fixture hung on the Pi and later on the Mac;
  both were test-fixture bugs (fixed); the stuck processes were mine and were stopped. The dry runs used two local nodes with a 256 KiB payload and real Tor.

## Retained (not deleted; awaiting your approval)
Mac `~/torshare-twodevice/` (82 MB: venv, project copy, fixtures, logs, run directories). Pi `~/torshare-twodevice/` (49 MB: venv, unpacked Tor package, project copy, fixtures, logs).
Preservation copies with SHA-256: `~/torshare-backups/pre-twodevice-20261203-150733/` and `~/torshare-backups/stages/E-hash-integrity-fix/`.
