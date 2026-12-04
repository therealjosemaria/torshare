# TorShare: product assessment and comparison (2026-12-03)

Evidence is in the developer's local benchmark reports (not published; see `BENCHMARKS.md`). "Verified" means observed in a test recorded there;
"claim" means taken from another project's documentation and not tested here.

## 1. What a user can do today (verified)
| Step | How | Mac | Pi |
|---|---|---|---|
| Install | Tor from Homebrew or apt, `pip install -r requirements.txt` into a venv | ✓ | ✓ (fresh venv, 153/153 tests) |
| Start and publish | `torshare.py --share DIR` starts a private Tor, publishes a v3 onion service, prints the address | ✓ | ✓ |
| Persistent identity | the same address after a restart (`onion.key`) | ✓ | not separately checked |
| Add a peer, list peers | `add`, `peers` | ✓ | ✓ |
| Discover peers | `discover`: A knew only B, learned C from B | ✓ (A on Mac) | ✓ (B, C on Pi served) |
| Find a file | `search report` returned matches from two peers on another device | ✓ | – |
| Browse a peer | `ls <onion>`; hidden files and symlinks are not listed | ✓ | ✓ |
| Download | `get`, SHA-256 verified, atomic save | ✓ | ✓ |
| Experimental parallel download | `parallel 4`, 4 distinct Tor circuits confirmed with Tor control events | ✓ | ✓ |
| Resume | interrupted 4-worker download (3 of 4 chunks kept) resumed after both peers restarted; only the missing chunk was fetched | – | ✓ |
| Protections | symlink, hidden, traversal refused; no direct connection when Tor is down; proxy env vars ignored | ✓ | ✓ |
| Clean exit | `quit` stops TorShare's Tor | ✓ | ✓ |

Source: raw reports `e2e-cli-20261203T093728Z.json` (walkthrough through the real prompt), `e2e-resume-20261203T100308Z.json`,
`twodevice-*.json` and `compare-*.json` (verification sections), and the test suite. The raw reports are not in this repository; a
sanitized local copy is in the reproducibility package (see `BENCHMARKS.md`).

## 2. What is distinctive, and what is not
| | TorShare | OnionShare 2.7.3 | onionRush 1.2.0 | RetroShare |
|---|---|---|---|---|
| Serves files over an onion service | yes | yes (also receive, website, chat) | no (client, plus uploader to an existing server) | yes, with Tor/I2P modes (claim) |
| Default access protection | **none** | **Tor client authorisation** (verified: unreachable without key) | n/a | friend-to-friend keys (claim) |
| Address | persistent by default | new per share unless "persistent" | n/a | persistent identity (claim) |
| Peer list and discovery | yes, one hop | no | no | friend-of-friend (claim) |
| Search across peers | file names on every known peer | no | no | yes (claim) |
| Built-in downloader | yes, verified against the SHA-256 the sharer lists | yes (desktop `DownloadThread`, one stream, no checksum; verified in code) | yes; hashes its own chunks to validate resume state; checks a whole-file hash only if the user supplies one | yes, swarming (claim) |
| Multi-circuit download | experimental, 1–8 workers, stable circuits per worker | no (open proposal, issue #1295) | yes, new identity per chunk attempt | not established |
| Resume | yes | no (verified in code: every download starts from zero in a new dated folder) | yes | yes (claim) |
| Size / footprint | one Python file (about 900 lines on 3 Dec; about 1,200 now), terminal | desktop app or CLI | Rust CLI | large desktop app |

**Not unique:** sharing over onion services (OnionShare), multi-circuit downloading (onionRush, Onion Downloader), peer search over
a Tor-capable network (RetroShare, per its documentation). **What TorShare combines** in one small terminal program: serving, a peer list,
one-hop discovery, cross-peer file-name search, verified and resumable downloads, and optional parallel circuits. I found no other
tool among those checked that does all of these in one small program, but that is a statement about these four tools, not a market survey.

## 3. Head-to-head speed
**Superseded in part (2026-12-04).** Later runs are listed in `BENCHMARKS.md`; the newest is `final-large-20261204T110628Z`. The
5 MiB run `fair-20261204T014350Z` (6 fresh setups, after the worker-recovery fix) It did not repeat "single stream slower than OnionShare in 7 of 7 rounds" (5 of 12 faster, pooled ratio 1.06).
The original findings below are kept for the run they came from (`benchmarks/compare-summary.md`, before the fix).
Mac and Raspberry Pi, real Tor, same 5 MiB file, warm downloads, 4 samples per cell, one run:
- TorShare single stream vs OnionShare's own downloader (public share): **TorShare slower in 7 of 7 paired rounds.**
- TorShare 4 workers vs OnionShare public: faster in one direction (3/4), not in the other (2/4). **Mixed.**
- onionRush 4 circuits vs TorShare 4 workers (Pi→Mac only): **inconclusive** (onionRush faster in 2 of 4).
- TorShare 4 workers vs its own single stream across all two-device runs: lower median in 5 of 6 direction-runs (ratios 0.49–0.67),
  the opposite in one run with heavy Tor slowdowns (2.53). After fresh circuits (`NEWNYM`) 4 workers were often slower.

## 4. Missing or confusing for a first-time user
Fixed in this round (with tests):
- A busy local port crashed start-up with `UnboundLocalError` after starting Tor; now a clear message, and nothing is started.
- "tor not found" only suggested Homebrew; now names apt on Linux.
- Network errors printed raw exceptions (200+ characters with internal URLs); now one plain line saying what to try.
- One failing Tor circuit failed the whole parallel download; now its pieces go to the other circuits, with a bounded total.
- No README or requirements file; both added and tested with fresh installs on both devices.
- `--help` called the app "anonymous"; reworded to what it does.

Still open:
- No access control (largest gap; see section 5).
- First contact after a peer starts often times out once (seen in several runs); the message now says to retry. (Since 5 Dec, `get` retries the file list once after a transient Tor error; in the one real case it did not help.)
- The address is long and must be copied by hand; no QR code, no short invite.
- `search` matches names only, on peers already known; `discover` is manual and one hop.
- No sub-folders, no progress for `search`/`discover`, no list of past downloads.

## 5. Privacy limitations (verified with an access probe over Tor, address only)
- `/list` returned all file names, sizes and SHA-256 hashes; `/peers` returned the peer list. No credential was needed.
- OnionShare's default share could not even be reached without its key.
- Recommendation from the first review, still awaiting a decision: Tor v3 client authorisation per peer (option B), which would
  make a TorShare peer unreachable to anyone without a key, at the cost of exchanging a key along with the address and limiting
  discovery to peers that have been authorised.
