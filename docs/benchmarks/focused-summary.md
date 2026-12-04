# Focused Pi-serves / Mac-downloads comparison (2026-12-04 AEDT)

Raw report: `focused-20261203T134726Z.json` (harness snapshot `focused-20261203T134726Z.harness.py`).
Harness: `../focused_bench.py` (imports `compare_bench.py`, `twodevice_bench.py` and `os_client_helper.py` unchanged).
Smoke run: `focused-20261203T134047Z-smoke.json`. No onion addresses or keys are in any report or log.
Model: claude-opus-5.5 (per the Kiro session context; no fallback observed).
One evening, one home network, 3 fresh Pi->Mac setups plus 1 Mac->Pi control: **descriptive, not conclusive.**

## 1. Corrections to the description of the previous experiment (`compare-20261203T083106Z.json`)
Confirmed: randomised order; TorShare 1 and 4 workers, OnionShare public and protected, onionRush only with the Pi serving; 2 warm rounds,
a refresh round, 2 warm rounds; different services and servers; OnionShare's real `DownloadThread.run()` headless, not the GUI; Mac Wi-Fi, Pi Ethernet;
Tor 0.4.9.17 (Mac) vs 0.4.9.15 (Pi); Python 3.12 vs 3.13. Corrections and additions:
- The `NEWNYM` refresh was sent only to the two node Tor processes (TorShare's service side and the client side). **The four Tor processes that
  OnionShare started itself were not refreshed.** No service was recreated and no Tor was restarted; guards were not changed.
- The pre-benchmark verification downloaded from the **same TorShare service** that was then timed, and the access probe downloaded the whole file
  from the **same OnionShare public service** (Pi->Mac). So "cold" was the first *benchmark* download, not first contact, for every tool.
- "Warm" downloads did build new circuits: TorShare 4-worker warm downloads Pi->Mac built 3, 1, 0 and 3 rendezvous circuits (the harness gave TorShare
  new circuit identities at the refresh), and onionRush built 5 for every download by design.
- The OnionShare protected-share client in that harness removed the client key after every download (`os_client_helper.py`); the desktop app removes it
  only when the download tab is cleaned up (`desktop/onionshare/tab/mode/download_mode/__init__.py`, `cleanup_downloads`). In this new run that caused a
  fresh descriptor fetch on **every** protected download (9 of 9 warm). The previous run very likely had the same artefact (no descriptor events were
  recorded then, so this cannot be confirmed). Earlier protected-share timings therefore overstate per-download cost relative to the desktop app.

## 2. Architecture (both roles; addresses withheld)
```
 SENDER (Pi in blocks 1-3, Mac in block 4)                          RECIPIENT (Mac in blocks 1-3, Pi in block 4)
 ┌───────────────────────────────────────────────┐                  ┌──────────────────────────────────────────────┐
 │ Tor #1  (server node, fresh DataDirectory)     │                  │ Tor #4  (client node, fresh DataDirectory)   │
 │   ├─ onion service ts1 ─┐                      │                  │   ▲ SOCKS (IsolateSOCKSAuth)                 │
 │   └─ onion service ts4 ─┴─> TorShare HTTP server│   Tor network    │   │                                          │
 │                               (same process)    │  <==========>   │ timing SOCKS relay (records phases)          │
 │ Tor #2  (started by onionshare-cli --public)   │                  │   ▲                ▲              ▲          │
 │   └─ onion service osp ──> OnionShare server    │                  │ TorShare 1w     TorShare 4w   OnionShare     │
 │ Tor #3  (started by onionshare-cli, default)   │                  │ download()      download()    DownloadThread │
 │   └─ onion service osk ──> OnionShare server    │                  │ (to ts1)        (to ts4)      .run() headless│
 │        (client authorisation: key required)     │                  │                               (osp / osk*)   │
 └───────────────────────────────────────────────┘                  └──────────────────────────────────────────────┘
 * osk downloads add the key to Tor #4 with OnionShare's own add_onion_client_auth. Block 4 had no osk.
```
| Item | Shared between variants in a block | Separate per variant |
|---|---|---|
| Recipient Tor (#4), its guard, the relay | shared | – |
| Onion service, intro points, rendezvous circuits | – | separate (ts1, ts4, osp, osk) |
| Sender Tor process | ts1 and ts4 share Tor #1; OnionShare services each have their own Tor | – |
| Server implementation | ts1/ts4: TorShare `ThreadingHTTPServer` | osp/osk: OnionShare Flask/Waitress |
| Circuits per download | 1w: 1; 4w: 4 (one per SOCKS identity); OnionShare: 1 | – |

Controlled now: Tor version (all 0.4.9.17), fresh setups per block, never-contacted services for first contact, verification on disposable services.
Still confounded: server implementation, a different onion service and rendezvous path per variant, number of circuits (1 vs 4), Mac Wi-Fi vs Pi
Ethernet, Python 3.12 vs 3.13, Tor build options and libraries (below), time of day.

## 3. Every Tor process and app actually used
| Process | Device | Binary and how it was obtained | Version (verified) | Libraries (compiled/runtime) | Config |
|---|---|---|---|---|---|
| Server node Tor #1 | Pi (blocks 1-3, verify) | built from `tor-0.4.9.17.tar.gz` in `~/torshare-twodevice/tor-0.4.9.17-build/install` (checksum matched dist.torproject.org and Homebrew) | 0.4.9.17 (control port) | libevent 2.1.13 static, OpenSSL 3.5.9 (isolated copy via rpath), zlib 1.3.1 | fresh DataDirectory, `SocksPort … IsolateSOCKSAuth`, cookie auth |
| OnionShare Tor #2, #3 | Pi | the same built binary, found by `onionshare-cli` on `PATH` | 0.4.9.17 (`--version` of the running executable) | same | OnionShare's own torrc in a new short `/tmp/tsos-*` cache dir |
| Client node Tor #4 | Mac (blocks 1-3, verify) | Homebrew `/opt/homebrew/bin/tor` (unchanged system install) | 0.4.9.17 | libevent 2.1.13, OpenSSL 4.1.0, zlib 1.2.12 | fresh DataDirectory, `IsolateSOCKSAuth` |
| Block 4 (control) | roles swapped | Mac server Tor and OnionShare Tor: Homebrew; Pi client: the built binary | 0.4.9.17 everywhere | as above | as above |
| TorShare | both | `torshare.py` SHA-256 `bde02cd9…` (identical on both), default 1 worker; 4 workers only for the `ts-4w` variant | – | Python 3.12.0 (Mac), 3.13.5 (Pi) | open share (no access control) |
| OnionShare | both | `onionshare-cli` 2.7.3 + `threads.py` v2.7.3 unmodified (`275db932…`), helper `c91f3b67…` | 2.7.3 | Python 3.12.0 / 3.13.5 | `--public --no-autostop-sharing`, and default (client auth) `--no-autostop-sharing` |

System Tor installations were not modified. The Pi build used `.deb` packages unpacked in the test directory (no `apt install`).

## 4. Design: what was fresh and what was reused
- **Verification block** (Pi serves, Mac downloads), disposable services `tsv`, `ovp`, `ovk`, then stopped: TorShare 1/4-worker checksum downloads,
  4 distinct circuits, bounded/suffix/416/multi-range, resume, symlink/hidden/traversal probes all 404, **fail-closed with a dead proxy (no direct
  connection, decoy `HTTP_PROXY` untouched)**, and the address-only access probe. All passed.
- **Timed blocks 1-3 (Pi->Mac) and 4 (Mac->Pi)**, each with: a new server-node Tor and a new client Tor (new DataDirectories), new onion keys for every service,
  each OnionShare server with a new config and cache directory (so its own Tor started with new state). Client guards differed in all 4 blocks and
  server-node guards differed in all 4 (salted digests; relays not recorded). OnionShare-owned Tors' guards were not observable.
- Per block: 30 s settle, then each variant's **first contact** with its own never-contacted service (random order), then 3 **warm** rounds (random order per round),
  3 s pause between downloads. Pi->Mac: 4 variants; Mac->Pi control: TorShare 1w, 4w and OnionShare public. 60 timed downloads, 300 MiB in total.
- Definitions as observed: **first-contact** = descriptor fetched and new intro + rendezvous circuits built for every variant (Tor events).
  **warm** = descriptor cached and no new circuit built for the service in all 48 warm downloads (OnionShare protected re-fetched the descriptor, see §1).

## 5. Results (seconds; total = what the user waits for)
TorShare total = whole `download()` (metadata lookup, transfer, SHA-256 verification, save). OnionShare total = `DownloadThread.run()` (request, transfer, save;
no checksum exists in OnionShare to verify against); helper start-up (0.6-0.8 s) excluded. Every completed file was independently re-hashed.

**Pi sends, Mac downloads**
| Variant | Phase | n | Failed | Median | Range | Samples | Size+checksum OK |
|---|---|---|---|---|---|---|---|
| TorShare 1 worker | first contact | 3 | 0 | 27.4 | 24.5–29.6 | 24.5, 29.6, 27.4 | 3/3 |
| TorShare 4 workers | first contact | 3 | 0 | 22.6 | 21.7–23.8 | 22.6, 21.7, 23.8 | 3/3 |
| OnionShare public | first contact | 3 | 0 | 26.0 | 24.3–52.7 | 24.3, 52.7, 26.0 | 3/3 |
| OnionShare protected | first contact | 3 | 0 | 21.7 | 19.3–28.8 | 19.3, 21.7, 28.8 | 3/3 |
| TorShare 1 worker | warm | 9 | 0 | 21.0 | 16.3–33.1 | 20.4, 21.6, 16.3, 25.6, 21.0, 19.8, 33.1, 23.8, 19.0 | 9/9 |
| TorShare 4 workers | warm | 9 | 0 | 11.6 | 9.1–14.9 | 9.1, 9.2, 9.5, 11.6, 11.5, 14.9, 13.4, 13.7, 11.9 | 9/9 |
| OnionShare public | warm | 9 | 0 | 18.6 | 16.3–45.0 | 16.5, 16.8, 16.3, 36.1, 31.9, 45.0, 17.4, 21.7, 18.6 | 9/9 |
| OnionShare protected | warm | 9 | 0 | 20.4 | 13.9–29.6 | 20.2, 15.1, 13.9, 22.5, 29.6, 25.4, 19.2, 20.8, 20.4 | 9/9 |

Per-block warm medians: TorShare 1w 20.4 / 21.0 / 23.8; TorShare 4w 9.2 / 11.6 / 13.4; OnionShare public 16.5 / **36.1** / 18.6; protected 15.1 / 25.4 / 20.4.

Paired warm ratios (same block and round; below 1 = first faster):
| Comparison | Median ratio | First faster in | Per block |
|---|---|---|---|
| TorShare 4w / TorShare 1w | 0.55 | 9/9 | 0.45, 0.55, 0.58 |
| TorShare 1w / OnionShare public | 1.02 | 3/9 | 1.24, 0.66, 1.10 |
| TorShare 4w / OnionShare public | 0.56 | 9/9 | 0.56, 0.33, 0.64 |
| OnionShare protected / public | 0.93 | 6/9 | 0.90, 0.62, 1.10 |

**Mac sends, Pi downloads (control, 1 block)**: first contact 26.1 (1w), 27.7 (4w), 41.5 (OnionShare public). Warm, n=3 each, 0 failures, all checksums OK:
TorShare 1w 19.9, 21.4, 24.9 (median 21.4); 4w 11.4, 11.9, 13.7 (11.9); OnionShare public 42.4, 40.8, 32.4 (40.8). Ratios: 4w/1w 0.56 (3/3), 1w/OnionShare 0.53 (3/3).

Failures, timeouts, retries: **none** in 60 timed downloads or the verification block (0 retried requests, 0 refused connections, 0 failed streams).
Bytes on the SOCKS link per download: 5,243,496 (TorShare 1w), 5,244,431 (4w), 5,243,553 (OnionShare) for a 5,242,880-byte file.

## 6. Where the time went (medians, Pi->Mac)
| Phase (measured at the SOCKS relay unless noted) | TorShare 1w | TorShare 4w | OnionShare public | OnionShare protected |
|---|---|---|---|---|
| First contact: wait for Tor to connect (descriptor + intro + rendezvous) | 5.3 | 6.2 (slowest of 4) | 5.4 | 10.1 |
| Warm: wait for Tor to connect | 0.9 | 1.0 | 1.0 | 2.6 (descriptor re-fetch, §1) |
| First response byte after request | 0.8–0.9 | 0.9–1.0 | 1.0 | 0.8 |
| Metadata lookup (`/list`, app-measured), warm | 2.2 | 2.4 | not exposed | not exposed |
| File transfer, warm (TorShare app-measured; OnionShare = data span at relay) | 18.6 | 9.4 | 16.5 | 17.0 |
| Checksum verification + save | under 0.1 | under 0.1 | save not exposed; under 0.2 after the last byte | same |

Transfer dominates every warm download. Connection set-up adds about 5-10 s once per new service (first contact) and about 1 s per warm download.
TorShare's single stream moved the file over one circuit in about the same time as OnionShare's single stream; its extra `/list` round trip adds about 2 s.
Resources: the Pi's system CPU averaged about 1% (peak 29%) while serving, at 51-52 °C with throttle flag `0x0`; at least 5.7 GB free. No sign of a Pi limit.

## 7. What this says about the earlier difference
- **The earlier Pi->Mac result did not repeat.** Earlier, Pi->Mac TorShare 4w was slower than OnionShare public (median ratio 1.74) with several downloads over 100 s;
  here it was faster in 9 of 9 paired rounds (0.56), with no download over 53 s. Earlier "TorShare single stream slower than OnionShare in 7 of 7 rounds" also did not
  repeat Pi->Mac (1.02, 3 of 9), but the Mac->Pi control here ran the other way (0.53, 3 of 3) in a block where OnionShare's warm downloads were slow (about 40 s).
- In the earlier run the slow TorShare 4w downloads (44.4 s, 135.2 s, 46.1 s) often coincided with new rendezvous circuits being built during "warm" downloads.
  This run removed that (0 new circuits in all warm downloads). **That is a correlation, not a demonstrated cause.**
- Matching Tor versions removed one difference, but many other conditions changed together (fresh services per variant, no verification on timed services, a different time).
  **The evidence does not show that the Tor version caused the earlier difference.**
- Per-service variation is large: OnionShare public warm medians ranged from 16.5 to 36.1 s across blocks with the same code. With a separate service per variant,
  one slow rendezvous path can move a whole block.

## 8. Narrow claim the evidence supports
"In one evening's test between a Raspberry Pi 5 (sending, Ethernet) and a Mac (downloading, Wi-Fi), with Tor 0.4.9.17 on every process and three freshly created setups,
TorShare's experimental 4-worker mode finished warm 5 MiB downloads in a median 11.6 s versus 18.6 s for OnionShare 2.7.3's own download code on a public share
(faster in 9 of 9 paired rounds); TorShare's default single-stream download was slower than OnionShare in 6 of 9 rounds (21.0 s vs 18.6 s); a small, inconclusive sample. It uses four Tor circuits instead
of one, and the OnionShare share was public, which is not OnionShare's default protection."

## 9. Unresolved
Why OnionShare's service was slow in some blocks (block 2 Pi->Mac, block 4 Mac->Pi); how much of TorShare 4w's lead is circuit count vs server implementation;
whether results hold on another network, at another time, or for other file sizes; whether 4 circuits per download is acceptable load and visibility for a peer.
