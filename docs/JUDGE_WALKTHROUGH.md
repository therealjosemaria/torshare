# Judge walkthrough (about 10 minutes, synthetic files only)

Two TorShare peers on one computer, talking to each other only over Tor. Works on macOS and Linux (tested on macOS 26 and
Raspberry Pi OS / Debian 13). Requires internet access for Tor.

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
Stop Tor's connection (quit a peer) and try a download from the other: it fails instead of connecting directly.

## 7. Stop
`quit` in each terminal stops that peer and its Tor. The demo folder contains throwaway onion keys; keep it private.

## What to know
- Anyone who has a TorShare address can list that peer's file names, sizes and hashes, download them and see its peer list.
  There is no password or Tor client authorisation yet (OnionShare protects shares with client authorisation by default).
- Performance results and their limits are in `docs/BENCHMARKS.md`.
