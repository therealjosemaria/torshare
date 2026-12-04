# TorShare: the Resurrection story (draft)

## The older experience
In the early 2000s, peer-to-peer file-sharing clients let you type a word into a search box, see matching files
on other people's computers, and download them directly from those people, with no website in between.
That experience had well-known downsides: peers saw each other's IP addresses, files were often not what their
names said, and a lot of what was shared was shared without the rights holders' permission.

## What TorShare brings back, and what it changes
TorShare keeps the parts of that experience that were genuinely useful: a list of peers, finding more peers
through the ones you know, searching file names across them, and downloading straight from the person who has
the file. It changes how it works underneath:
- every peer is a Tor onion service and connects to others only through Tor, which is designed to keep peers' network
  addresses from each other (TorShare itself has not been audited), and no central server exists;
- every download is checked against the SHA-256 the sharer lists before it is saved, and interrupted downloads resume;
- you only find peers through people who already know them, instead of joining a public network.

## Who it is for
Small groups who already know each other and need to pass their own files around without an account, a cloud
provider or a central server: for example a community group sharing meeting recordings, researchers exchanging
their own datasets, or a small team sharing documents. It is meant for files you own or have permission to share.

## Demonstrated today
- The whole workflow (add a peer, discover a third peer through it, search, list, download, resume) through the
  real app between a Mac and a Raspberry Pi over real Tor.
- File protections and Tor-only networking, covered by 195 automated tests on both devices and checked over real Tor.
- An experimental mode that asks for four Tor circuits per download. It was faster than TorShare's single stream in most paired
  rounds of each run (runs are not pooled): 10 of 12 at 5 MiB Pi to Mac (14.0 vs 17.7 s median), 5 of 5 and 4 of 4 in the two
  50 MiB Pi-to-Mac runs (62.4 vs 105.3 s; 64.0 vs 171.8 s) and 10 of 11 at 5 MiB Mac to Pi (10.8 vs 17.2 s). Not all four circuits always connect: it routes around ones that never answer, and since the
  final pass an idle worker also takes over a stream that stops part-way, fetching only the missing bytes. That last part is
  covered by tests; no such stall happened in the final run over Tor. Details in `BENCHMARKS.md`.

## Still goals, not achievements
- Access control. Today anyone with your address can see your file list and peer list. OnionShare protects shares
  by default; TorShare does not yet.
- Being faster than OnionShare: TorShare's normal single-stream download was slower than OnionShare's own download code in both
  50 MiB runs (4 of 6 and 3 of 3 paired rounds) and inconclusive at 5 MiB in both directions (public OnionShare share). An earlier
  run found TorShare slower. The 4-circuit mode finished first more often, but on a different server and with more circuits, so
  this is not a like-for-like product comparison.
- Reliability on bad circuits: TorShare failed 2 of 18 attempts in the final 50 MiB run, 1 of 18 in the earlier 50 MiB run and
  2 of 36 in the 5 MiB Mac-to-Pi run (Tor could not connect the file-list request, or a single stream slowed and broke); onionRush
  failed 1 of 18, 0 of 18 and 1 of 36, and OnionShare's downloader 2 of 9, 0 of 9 and 0 of 18 in the same runs. TorShare now retries the
  file list once (in the one case seen it did not help). It does not switch circuits when its single stream slows down or breaks;
  running `get` again resumes.
- A graphical interface, easier address sharing, and automatic retries after a peer has just started.

## What the benchmarks establish
On one home network with two devices and a handful of fresh setups: TorShare works end to end, its experimental 4-circuit mode was
usually quicker than its own single stream once circuits were warm, TorShare's default single stream is not shown to be faster than
OnionShare (it was slower at 50 MiB), and onionRush's parallel download beat TorShare's single stream at 50 MiB but not at 5 MiB.
They say nothing about anonymity, security against a capable adversary, or performance on other networks.

## How Kiro was used (from this project's session history)
Kiro wrote the first version. On 2 Dec 2026 Jose asked Kiro CLI to build a simpler peer-to-peer file-sharing program over Tor,
in Python, for the terminal; Kiro wrote the single-file `torshare.py` (about 300 lines), ran two peers over real Tor and added
`peer.sh` (7:19–7:33 pm Sydney). In a second, longer Kiro CLI session (2–5 Dec) Kiro was used to:
- review that first version for security, confirm and fix two weaknesses (symbolic links that escaped the shared folder, and
  environment proxies that could bypass Tor) and write regression tests that require the fixes;
- implement HTTP keep-alive, correct byte ranges and the experimental parallel downloader in tested stages;
- build benchmark harnesses that measure on one machine and then between a Mac and a Raspberry Pi, including
  a comparison with OnionShare's own downloader and with onionRush, and keep every failed attempt;
- find and fix defects that only showed up on the Pi or over real Tor (a stale hash cache on ext4, a crash on a
  busy port, a single failing circuit stopping a parallel download, and unanswered worker connections delaying every later
  download by about 60 s) and correct its own reporting mistakes (`benchmarks/corrections-20261204.md`).
No Kiro specs, hooks or steering files were used during development; the work was done through conversation and the CLI's tools.
Details and timestamps: `KIRO_USAGE.md`.

## Branding note
TorShare does not use the name, logo, artwork or content of any historical file-sharing product.
Demonstrations should use only files the presenter created or has permission to share.
