# TorShare — Kiroween submission draft (updated 2026-12-05)

**Status:** draft, not submitted.
Deadline: 4 December 2026, 2:00 pm PT (5 December, 9:00 am Sydney). Rules: [Kiroween 2026](https://kiroween.devpost.com/rules).

## Category
**Resurrection:** bringing back the search-and-download experience of early peer-to-peer file sharing, rebuilt on Tor onion services.

## Eligibility (facts from the Kiro session records; Jose confirms against the rules)
- The rules ask for new projects built during the submission period (30 Oct – 4 Dec 2026) using Kiro. TorShare's first version was
  written by Kiro CLI on 2 Dec 2026 (7:19–7:25 pm Sydney) at Jose's request, in a session called "Build a LimeWire File Sharing App";
  the earliest project backup matches that Kiro-written file and its two logged edits byte for byte.
- Kiro performed the application fixes, transfer features, tests and benchmarking in a second CLI session, 2–5 Dec 2026.
  OpenAI Codex also independently reviewed results, helped plan follow-up work and prepared repository materials. Details:
  `docs/KIRO_USAGE.md`.

## Short description
TorShare is a small terminal app for sharing your own files with people you already know, peer to peer over Tor onion services. Add
one peer's address, learn other peers from it, search file names across them, and download with SHA-256 verification and resume.

## Try it
- Live demo (landing page with steps and checksums): https://torshare-kiroween.vercel.app
- Demo peer, reachable over Tor only: `hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion` (Tor Browser: `http://hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion/list`)
- Judge instructions: https://github.com/therealjosemaria/torshare/blob/main/docs/JUDGE_WALKTHROUGH.md
- Source and test build: https://github.com/therealjosemaria/torshare (ZIP: https://github.com/therealjosemaria/torshare/archive/refs/heads/main.zip)

## Problem and audience
Small groups (a community group, a research team, friends) who want to pass their own files around without accounts, cloud hosting
or a central server. Not intended for anonymous publishing to strangers or for sensitive use without further review.

## What it does (verified on a Mac and a Raspberry Pi over real Tor)
- Each peer starts its own Tor, publishes a v3 onion service, and talks to other peers only through Tor.
- `add`, `discover` (one hop), `search`, `ls`, `get` with SHA-256 verification against the sharer's listing and resume after restarts.
- Serves only regular, non-hidden files directly in the shared folder; symlinks, hidden files and `..` paths are refused; if Tor is
  unavailable, downloads fail instead of connecting directly.
- **Experimental**, not the default: `parallel 4` requests four Tor circuit identities per download. Not all four always connect;
  since 4 Dec, ranges whose requests get no answer are taken over by other workers and unresponsive identities are paused.
- 195 automated tests, passing on macOS and Raspberry Pi OS.

## Measured results (with their limits)
One home network, a Raspberry Pi 5 (Ethernet) and a Mac (Wi-Fi), synthetic files, real Tor 0.4.9.17 on every process. Every
completed file was re-hashed; every failure is kept. The OnionShare share was public with auto-stop disabled (not its default).

**Final version `1392add8…`, 50 MiB, Pi sending, Mac downloading** (`final-large-20261204T110628Z`, 3 fresh setups, 45 attempts,
40 completed):
- Warm medians: TorShare 4 workers 64.0 s, TorShare 1 worker 171.8 s, OnionShare 2.7.3's own downloader 113.3 s, onionRush with
  4 chunks 77.1 s on the OnionShare server and 139.3 s on the TorShare server.
- TorShare 4 workers beat its single stream and onionRush on the same TorShare service in 4 of 4 paired rounds each. TorShare's
  default single stream was the slowest path: slower than OnionShare's downloader in 3 of 3 rounds and than onionRush in 4 of 4.
- Failures: TorShare 1 worker 1 of 9, TorShare 4 workers 1 of 9, onionRush → TorShare 1 of 9, OnionShare's downloader 2 of 9,
  onionRush → OnionShare 0 of 9. The new stall recovery was not triggered over Tor in this run (tested deterministically only).

The runs below used the previous version, TorShare `bcbf6c78…` (after the worker-recovery fix).

**50 MiB, Pi sending, Mac downloading** (`large-20261204T045649Z`, 3 fresh setups, 45 attempts, 1 failure):
- Warm medians: TorShare 4 workers 62.4 s, TorShare 1 worker 105.3 s, OnionShare 2.7.3's own downloader 87.2 s, onionRush with 4
  chunks 59.7 s on the OnionShare server and 88.3 s on the TorShare server.
- TorShare 4 workers beat its single stream in 5 of 5 paired rounds. TorShare's default single stream was slower than OnionShare's
  downloader in 4 of 6 rounds, and slower than onionRush on the same TorShare server in 4 of 6. onionRush lost to TorShare's 4
  workers in 4 of 5 rounds.
- The one failure was TorShare with 4 workers (Tor could not connect its file-list request); its single stream completed all 9 attempts. The longest downloads in TorShare and onionRush both
  came from one stream stalling part-way and waiting for a timeout.

**5 MiB, Mac sending, Pi downloading** (`reverse-20261204T062638Z`, 6 fresh setups, 90 attempts, 3 failures): TorShare 4 workers
10.8 s, 1 worker 17.2 s, OnionShare 19.7 s, onionRush 22.5 s (TorShare server) and 20.3 s (OnionShare server). Single stream vs
OnionShare inconclusive (6 of 11 rounds). Failures: TorShare 2 of 36, onionRush 1 of 36, OnionShare 0 of 18.

**5 MiB, Pi sending, Mac downloading** (`fair-20261204T014350Z`, six fresh setups, 90 attempts, 0 failures):
- TorShare 4 workers vs 1 worker on the same server: median 14.0 s vs 17.7 s, faster in 10 of 12 paired rounds and all 6 setups.
- TorShare's default single stream vs OnionShare 2.7.3's own download code on a public OnionShare share: 17.7 s vs 16.7 s,
  inconclusive in this small run (TorShare faster in 5 of 12 rounds and 3 of 6 setups).
- onionRush (a parallel Tor downloader) with 4 chunks was slower than TorShare's 4 workers on the same TorShare server in all 12
  rounds, and slower than OnionShare's own downloader on the same OnionShare server in 9 of 12; it builds new circuits for every chunk.
- Limits: one network, few setups, public OnionShare share with auto-stop disabled (not OnionShare's default), different servers in
  the cross-tool comparison. Earlier runs gave other results and are listed in `docs/BENCHMARKS.md`. No general speed or
  anonymity claim.

## Security and privacy limitations (state plainly)
- Anyone with a TorShare address can list its file names, sizes and hashes, download them and read its peer list. There is no client
  authorisation; OnionShare protects shares with it by default.
- The address is persistent; `discover` reveals your peer list; parallel mode adds visible connections and Tor load.
- The hash comes from the same peer, so it detects transfer errors, not a dishonest peer. Not independently audited.

## Honest comparison with existing tools
OnionShare is a more complete and mature tool for one-off sharing with strong defaults (client authorisation, auto-stop,
GUI). onionRush is a general parallel Tor downloader. TorShare's difference is the combination in one small program: a peer list,
one-hop discovery, file-name search across peers, verified and resumable downloads, and optional parallel circuits. None of these
pieces is unique on its own.

## How Kiro was used
See `docs/KIRO_USAGE.md` in the candidate repository. Kiro CLI wrote the first version of `torshare.py` on 2 Dec 2026 when Jose asked
for a simpler peer-to-peer file-sharing program over Tor. In a second Kiro CLI session (2–5 Dec 2026), Kiro reviewed and fixed security issues,
implemented keep-alive, byte ranges and the experimental parallel downloader in tested stages, built the two-device benchmark harnesses
(including OnionShare's real download code and onionRush), found and fixed defects revealed by testing, and corrected its own reports.
Kiro specs, hooks, steering and MCP were not used during development; a steering file recording the working rules was added on 4 Dec and
is labelled as such.

OpenAI Codex provided additional assistance reviewing benchmark evidence and preparing the repository, including its benchmark
charts and demo generator overwrite guard; it also wrote two early comparison scripts (not in the repository), drafted many of the
task prompts given to Kiro, and is helping produce the demo video. Jose directed both tools and made the project decisions.

## Submission checklist
- [ ] Jose: confirm eligibility against the rules (facts above: first version written by Kiro on 2 Dec 2026).
- [x] MIT license selected and included as `LICENSE`.
- [x] Publish the repository with the dated `.kiro/steering` file: https://github.com/therealjosemaria/torshare.
- [ ] Jose: record and upload the video (`docs/VIDEO_OUTLINE.md`, under 3 minutes, synthetic files only).
- [ ] Jose: complete the Devpost form with this text, the repository URL and the video URL.
