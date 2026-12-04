# Judge walkthrough (synthetic files only)

Two ways to try TorShare:
- **Live demo peer** (2–5 minutes): a TorShare peer on a Raspberry Pi that serves synthetic files, reachable only over Tor.
  Use Tor Browser, or the TorShare app itself. Landing page: https://torshare-kiroween.vercel.app
- **Two peers on your own computer** (about 10 minutes, sections 1–7 below): needs no outside peer. Works on macOS and Linux
  (tested on macOS 26 and Raspberry Pi OS / Debian 13). Requires internet access for Tor.

## Live demo peer
Address: `hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion`

| File | Bytes | SHA-256 |
|---|---|---|
| `synthetic-recording.bin` | 3,145,728 | `255e8509e4ae0f481c552a3606c5c901a76b60e36010c4fcfd8cdc58793c2bcd` |
| `meeting-notes-synthetic.txt` | 166 | `339f2aa96ef54f1a332a0a521c44a4da5f508a208fdf356587389fcdb1bed393` |
| `demo-readme.txt` | 274 | `8ff65be0453ed84bd302aa6b958cfcce1ece7df6591dc15e6c81f69f7581d33d` |

### A. With Tor Browser (no install)
Open `http://hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion/list` in Tor Browser: it shows the file list as JSON (names, sizes, SHA-256). Then download
`http://hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion/file/synthetic-recording.bin` and compare its SHA-256 with the table (`shasum -a 256` on macOS,
`sha256sum` on Linux, `certutil -hashfile synthetic-recording.bin SHA256` on Windows). The address on its own answers
`{"error": "not found"}`; that is expected, because a TorShare peer is not a website.

### B. With the TorShare app
Follow section 1 (Install), then start your own throwaway peer:
```
TORSHARE_HOME=judge-client .venv/bin/python torshare.py --port 8720
```
It starts its own Tor and prints `Your address: <56 characters>.onion`, which can take a few minutes. Then:
```
torshare> add hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion
torshare> ls hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion
torshare> search synthetic
torshare> get hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion synthetic-recording.bin
torshare> get hx3ndsmx5h6ru3msk3y72zjwr5fupmfmupj5uhvs6zbn3zlwhlgy5ayd.onion link-to-outside.txt
torshare> quit
```
The first `get` ends with `saved judge-client/downloads/synthetic-recording.bin (sha256 verified)`: TorShare has checked the file
against the SHA-256 in the peer's listing. Compare it with the table as well: `shasum -a 256 judge-client/downloads/synthetic-recording.bin`
(Linux: `sha256sum`). The second `get` answers `file not found on peer`: the demo peer also holds a hidden file and a symbolic link
to a file outside its shared folder, and serves neither. If a command times out on the first try, run it again.

**Availability:** the demo peer runs on a Raspberry Pi on a home internet connection, as a supervised service with a health check,
and is intended to stay online through the end of judging, 30 January 2027 at 8:00 am Sydney time (29 January 2027 at 1:00 pm Pacific time). Power or network outages can interrupt it; sections 1–7 need no outside
peer. It shares only synthetic files and, like any TorShare peer, anyone with its address can list and download them.

## 1. Install
Clone the repository and enter the project directory:

```sh
git clone https://github.com/therealjosemaria/torshare.git
cd torshare
```

Install Tor for your platform. The macOS instructions require Homebrew:

macOS:

```sh
brew install tor
```

Debian / Ubuntu / Raspberry Pi OS:

```sh
sudo apt install tor python3-venv
```

Then, on either platform, check that `python3` is version 3.10 or newer. The project was tested with 3.12 on
macOS and 3.13 on Raspberry Pi OS. If `python3` is older, install a compatible version and use its executable
in the environment-creation command below, for example `python3.12 -m venv .venv`.

Check the version, set up the Python environment and run the tests:

```sh
python3 --version
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests
```

The 195 automated tests use synthetic fixtures and do not require network access.

## 2. Create synthetic peers
```
sh demo/make_demo_files.sh demo-peers
```
This creates `demo-peers/alice/shared` (a 3 MiB random file) and `demo-peers/bob/shared` (a random file, a small text file and a
hidden file that TorShare must not serve). It prints each file's SHA-256 so you can compare later. The generator refuses an existing
destination to avoid overwriting files; supply a new directory if `demo-peers` already exists.

## 3. Start two peers (two terminals)
```
TORSHARE_HOME=demo-peers/alice .venv/bin/python torshare.py --port 8700 --share demo-peers/alice/shared
TORSHARE_HOME=demo-peers/bob   .venv/bin/python torshare.py --port 8710 --share demo-peers/bob/shared
```
Each starts its own Tor (which may take a minute or more) and prints `Your address: <56 characters>.onion`. These are throwaway test addresses.

## 4. Find and download a file (in Alice's terminal)
```
torshare> add <Bob's address>
torshare> ls <Bob's address>
torshare> search notes
torshare> get <Bob's address> sensor-log.bin
saved demo-peers/alice/downloads/sensor-log.bin (sha256 verified)
```
The first request to a peer that has just started can time out once; run it again. Compare the hash with step 2.
The listing includes `meeting-notes.txt` and `sensor-log.bin`; the hidden file is not listed.

## 5. Optional: the experimental parallel mode
```
torshare> parallel 4
torshare> get <Bob's address> sensor-log.bin
```
Four Tor circuit identities are requested. Not all four always connect; unanswered ones are routed around and paused.

## 6. Things to try that should fail safely
```
torshare> get <Bob's address> .private-notes
torshare> get <Bob's address> ../torshare.py
torshare> add not-an-address
```
Quit Bob's peer and run `get` from Alice: it fails once Tor gives up on the offline peer (from seconds to about two minutes,
because `get` retries the file list once). That shows an offline peer. The separate guarantee that TorShare never connects directly
when its own Tor is unavailable is checked by the automated tests (for example `test_tor_failure_does_not_fall_back_to_direct`),
which point TorShare at a dead Tor proxy and watch for any other connection.

## 7. Stop
`quit` in each terminal stops that peer and its Tor. The demo folder contains throwaway onion keys; keep it private.

## What to know
- Anyone who has a TorShare address can list that peer's file names, sizes and hashes, download them and see its peer list.
  There is no password or Tor client authorisation yet (OnionShare protects shares with client authorisation by default).
- Performance results and their limits are in `docs/BENCHMARKS.md`.
