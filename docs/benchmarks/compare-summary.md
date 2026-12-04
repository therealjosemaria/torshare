# TorShare vs OnionShare vs onionRush: Mac and Raspberry Pi over real Tor (2026-12-03)

Raw report: `compare-20261203T083106Z.json` (harness snapshot beside it). Harness: `../compare_bench.py`, `../os_client_helper.py`.
Earlier aborted attempt, kept as a setup failure: `compare-20261203T081318Z.json`. Dry runs: `compare-*-smoke.json`.
No onion addresses or private keys are in any report. One run, one home network, 4 warm samples per cell: **descriptive, not conclusive.**

## What ran
| | Mac | Raspberry Pi 5 |
|---|---|---|
| Network | Wi-Fi | Ethernet (same home gateway) |
| Tor | 0.4.9.17 (Homebrew) | 0.4.9.15 (Debian package, unpacked in user space) |
| TorShare | same source on both, SHA-256 `19c364e6…`: before this task's start-up, circuit-failover and prompt-message changes. Only the failover change affects downloads, and only after a request fails; it was re-checked separately below | same |
| OnionShare | `onionshare-cli` 2.7.3 + PySide6-Essentials 6.12.1 in an isolated venv | same |
| onionRush | 1.2.0, pinned commit `5ea0b49`, built from source (binary `db2b8e10…`) | not built (no Rust toolchain installed on the Pi) |

Each sender ran three services, all freshly created for this test and holding the same generated 5 MiB file (SHA-256 `7fa66552…`, copied and verified on both devices):
1. **TorShare's own server** (open: anyone with the address can list and download).
2. **OnionShare's own server**, `onionshare-cli --public`: no access protection, the same openness as TorShare.
3. **OnionShare's own server with its default setting**: Tor v3 client authorisation, so a downloader needs a private key.

OnionShare's servers started their **own** Tor processes (OnionShare's native publishing). TorShare's server was published by the harness's Tor.
OnionShare was started with `--no-autostop-sharing` so it could serve repeated downloads (by default it stops after the first download).

Clients, each downloading through the downloading device's fresh, isolated Tor:
- **TorShare**: its real `download()`: `/list` metadata lookup, transfer, SHA-256 check against the listing, atomic save.
- **OnionShare**: OnionShare's own desktop downloader code, `DownloadThread.run()` from `desktop/onionshare/threads.py` v2.7.3, **unmodified** (SHA-256 `275db932…`),
  run headless with minimal stand-ins for the GUI objects (`os_client_helper.py`). For the private share it adds the key with OnionShare's own `add_onion_client_auth`.
  **This is OnionShare's real download code but not the OnionShare GUI app.** Timing covers `run()` (request, transfer, save into a new dated folder); it does not include
  Python/Qt start-up. OnionShare does not verify a checksum (it has none to compare); the harness re-hashed every saved file for all tools.
- **onionRush**: the real binary, `download -n 4 --sha256 <hash>`, against the TorShare server only, to keep the load bounded. (It also worked against OnionShare's `/download` in the earlier one-machine run, `perf-20261202T152150557581Z-tor.json`, arm `rush-O-n4`.)

Design: both directions interleaved in one session; arm order randomised (seed 20261204); 2 s pause between downloads; phases **cold** (first download from a fresh service),
**first-use**, **warm** (2 rounds, then 2 more after a refresh), **refresh** (first download after `NEWNYM` on every Tor). 54 attempts, about 270 MiB in total.

## Verified before measuring (both directions)
TorShare checksum-verified transfers with 1 and 4 workers; **4 workers used 4 distinct Tor circuits** (Tor control events); bounded/suffix/416/multi-range behaviour; resume;
symlink, hidden-file and traversal probes all 404; **a dead Tor proxy caused no direct connection**.

Who can see what, probed over Tor with only the address (no key, no password):
| Service | Result |
|---|---|
| TorShare `/list` | **200**: file names, sizes and SHA-256 hashes visible |
| TorShare `/peers` | **200**: the peer list is visible |
| OnionShare `--public` `/download` | 200 Pi→Mac (the whole 5 MiB file); timed out Mac→Pi (first contact) |
| OnionShare default (client auth), no key | **connection failed** in both directions: the service cannot be reached without the key |

## Results, warm downloads (seconds; n = attempts, failures in brackets)
| Direction | Client and service | n (failed) | Median | Range | Samples | Transfer-only median | Circuits | Other phases (one sample each) |
|---|---|---|---|---|---|---|---|---|
| Mac sends, Pi downloads | TorShare, 1 worker | 4 (0) | 23.2 | 17.8–27.9 | 17.8, 27.9, 27.1, 19.3 | 19.6 | 1 | first-use 18.2; refresh 37.9 |
| Mac sends, Pi downloads | TorShare, 4 workers | 4 (0) | 12.5 | 10.1–22.8 | 14.5, 10.6, 22.8, 10.1 | 10.7 | 4 | cold 63.5; refresh 25.3 |
| Mac sends, Pi downloads | OnionShare, public share | 4 (0) | 17.1 | 16.0–21.7 | 16.5, 16.0, 21.7, 17.7 | – | 1 | cold 20.3; refresh 32.6 |
| Mac sends, Pi downloads | OnionShare, default private share | 4 (0) | 68.3 | 41.2–93.8 | 41.2, 52.6, 84.0, 93.8 | – | 1 | cold 78.9; refresh 53.5 |
| Pi sends, Mac downloads | TorShare, 1 worker | 4 (1 ConnectTimeout) | 38.0 | 17.6–63.5 | 17.6, 38.0, 63.5 | 18.1 | 1 | cold 29.0; refresh 177.7 |
| Pi sends, Mac downloads | TorShare, 4 workers | 4 (0) | 43.4 | 19.7–135.2 | 44.4, 135.2, 42.3, 19.7 | 41.2 | 4 | first-use 10.2; refresh 46.1 |
| Pi sends, Mac downloads | OnionShare, public share | 4 (0) | 29.1 | 16.1–116.3 | 16.1, 30.8, 116.3, 27.3 | – | 1 | cold 21.8; refresh 142.4 |
| Pi sends, Mac downloads | OnionShare, default private share | 4 (0) | 24.3 | 17.7–57.6 | 17.7, 21.3, 57.6, 27.3 | – | 1 | cold 22.4; refresh 64.1 |
| Pi sends, Mac downloads | onionRush `-n 4`, TorShare server | 4 (0) | 29.9 | 20.6–46.7 | 20.6, 26.4, 46.7, 33.5 | – | 5 | first-use 30.4; refresh 140.4 |

Every completed download had the right size and SHA-256 (53 of 54 attempts completed; bytes received on the SOCKS link were 5.00 MiB for every tool).
"Transfer-only" for TorShare = first file request to start of verification; not separable for the other tools.

Paired per-round ratios (warm; below 1 = first arm faster):
| Comparison | Mac → Pi | Pi → Mac |
|---|---|---|
| TorShare 4 workers / TorShare 1 worker | 0.67, faster in 4/4 | 2.53, faster in 1/3 |
| TorShare 1 worker / OnionShare public | 1.17, faster in **0/4** | 1.24, faster in **0/3** |
| TorShare 4 workers / OnionShare public | 0.77, faster in 3/4 | 1.74, faster in 2/4 |
| OnionShare private / OnionShare public | 3.58 | 0.85 |
| onionRush 4 / TorShare 4 workers | not run | 0.78, faster in 2/4 |
| onionRush 4 / OnionShare public | not run | 1.04, faster in 2/4 |

## What this does and does not show
- **TorShare's normal single-stream download was slower than OnionShare's downloader in all 7 paired warm rounds** (median ratios 1.17 and 1.24). Part of the gap is TorShare's
  extra metadata request; its transfer-only time (19.6 s and 18.1 s) was still not below OnionShare's whole download in the Mac→Pi direction. Server implementations also differ
  (TorShare uses Python's `ThreadingHTTPServer`, OnionShare uses Flask/Waitress) and the services were published by different Tor processes, so the cause is not isolated.
- **TorShare with 4 workers beat OnionShare's public share in one direction (3 of 4 rounds, ratio 0.77) and not in the other** (2 of 4, ratio 1.74), where every tool had
  outliers above 100 s. The result is mixed. It does **not** support a claim that TorShare is faster than OnionShare.
- OnionShare's default private share was much slower than its public share Mac→Pi (3.6x) but not Pi→Mac (0.85x). Client authorisation should add little per-download
  work, so this is more likely circuit or service variation than a cost of authentication; **not established**.
- Comparisons of onionRush (4 circuits) with TorShare's 4 workers and with OnionShare were inconclusive in the one direction tested (2 of 4 rounds each way). It builds new circuits
  for every chunk (5 circuits per download here), which TorShare does not.
- **Security defaults differ materially.** OnionShare's default (client authorisation) keeps the share unreachable without a key; TorShare has no access control, so anyone
  with the address sees the file list, hashes and peer list. A speed comparison against OnionShare `--public` compares equally open services, not the products' defaults.
- Not tested: other file sizes, other networks, several runs on different days, the OnionShare GUI, onionRush on the Pi, anonymity or traffic analysis.

## A smaller follow-up after the circuit-failover change (`twodevice-20261203T102809Z.json`, TorShare source `d31e8cc4…`)
TorShare only (1 vs 4 workers), same devices, 3 warm rounds per direction, 20 attempts: Mac→Pi 4/1 ratio **0.49** (faster in 3/3 warm rounds), Pi→Mac **0.55** (2/3).
In the refresh round (first download after `NEWNYM`) 4 workers were slower Mac→Pi (1.25), and both Pi→Mac refresh downloads (1 and 4 workers) timed out on the first metadata request.
(The summary field `paired_warm_median_ratio_4_over_1` inside that JSON uses a fixed round number from the default design and is wrong for this shorter run; the ratios above were recomputed from the raw samples.)
