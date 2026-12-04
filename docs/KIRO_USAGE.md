# How Kiro was used (factual record)

Sources: the Kiro CLI session records on the developer's Mac (timestamps, tool calls and approvals), the project's backups with
SHA-256 lists, and the benchmark reports. The raw session logs are not included because they contain local paths, machine details
and unrelated conversation; they can be reviewed on request. Times are Sydney (AEDT, UTC+11).

## Session 1: Kiro created the prototype (2 Dec 2026, 7:02–8:05 pm)
Kiro CLI session "Build a LimeWire File Sharing App" (model setting: Auto). Jose asked Kiro to build a simpler peer-to-peer
file-sharing program that uses Tor, runs in a terminal and is written in Python. In that session Kiro:
- installed Tor with Homebrew, created the `torshare` folder and its Python virtual environment (stem, requests with SOCKS);
- wrote `torshare.py` (about 300 lines: an onion-service peer with `/list`, `/peers` and `/file/`, and a command prompt). Kiro
  proposed the file at 7:19 pm and Jose approved the write at 7:23 pm;
- made two small fixes at 7:23 and 7:25 pm (a configurable data folder with Tor ports derived from `--port`, and a renamed stem
  function), ran two peers over real Tor on the Mac, and wrote `peer.sh` at 7:33 pm;
- answered Jose's questions about how it works until about 8:05 pm.
The earliest project backup (taken at 9:07 pm, before any later change) is byte-for-byte that Kiro-written file with those two
logged edits (SHA-256 `197af4f8…`). A short second session (7:12–7:28 pm) only looked at the first one and made no changes.

Not created in a recorded Kiro session: `compare_torshare.py`, a small comparison script dated 8:54 pm that had flagged two
weaknesses. OpenAI Codex wrote it (see "Other assistance"). Jose passed its findings to Kiro in session 2. It is not part of
this repository.

## Session 2: Kiro developed, tested and measured it (2 Dec 2026, 9:06 pm, to the early morning of 5 Dec 2026 Sydney time)
One long Kiro CLI session (model: claude-opus-5.5), driven by Jose's requests:
1. **Security review and fixes (2 Dec):** confirmed that a symbolic link in the shared folder exposed files outside it and that
   proxy environment variables bypassed Tor; fixed both (descriptor-based opening with `O_NOFOLLOW`, `trust_env=False`,
   destination validation, no redirects) and wrote 21 regression tests that fail on the first version.
2. **Transfer features in tested stages (2 Dec):** HTTP/1.1 keep-alive, correct byte ranges (the first version ignored the end of
   a range), and an experimental parallel downloader with resume, validation and fail-closed routing.
3. **Measurement (2–5 Dec):** wrote benchmark harnesses for one machine, then for a Mac and a Raspberry Pi over real Tor, including
   OnionShare 2.7.3's real download code and the onionRush binary; kept every failed attempt; built Tor 0.4.9.17 (and, for the
   reverse direction, onionRush) in isolated test directories on the Pi so the tools matched on both devices.
4. **Defects found by testing and fixed:** a stale hash cache on Linux (ext4 timestamps), a crash on a busy port, one failing
   circuit stopping a parallel download, raw exceptions at the prompt, and two workers whose connections never got a reply
   delaying every later download by about 60 s (fixed with takeover and pausing; 16 new tests).
5. **Correcting its own reports:** recomputed published numbers from raw data and documented the errors
   (`docs/benchmarks/corrections-20261204.md`).
6. **Final reliability pass (4–5 Dec, overnight):** after a 50 MiB run showed one worker's request stalling mid-body until the
   120 s read timeout, Kiro added recovery for stalled requests (an idle worker fetches only the bytes not yet written, and
   the stalled request is cancelled), counted and limited requests left over from earlier downloads, and added at most one
   retry of the file list for transient Tor errors; 26 new tests (195 in total). It also made its test and benchmark runs keep
   intercepted removals in a test-only retention layer, because earlier runs had deleted their own temporary files and
   download folders without asking. Retained contents could be moved or linked elsewhere while original paths were removed.
7. **Live judge demo (5 Dec):** Kiro set up the public demo peer on the Raspberry Pi (a sandboxed systemd user service with a
   health-check timer, a fresh onion identity and synthetic files; `demo/live-peer/`), the static landing page
   (`demo/landing/`, deployed on Vercel) and the live-demo instructions in `docs/JUDGE_WALKTHROUGH.md`, and checked them from a
   separate computer over Tor.

## Other assistance
OpenAI Codex independently reviewed security and performance findings and the saved benchmark results, helped plan follow-up
work with Jose and Kiro, and prepared the public repository and submission materials. Codex also added the README benchmark
charts and the demo generator's overwrite guard. On 2 Dec Codex also wrote two early scripts that are not in this repository:
`compare_torshare.py` (the local check that flagged the two weaknesses Kiro then fixed) and a first TorShare-versus-OnionShare
script over real Tor, whose results are not among the runs in `docs/BENCHMARKS.md`. Many of the task prompts Jose gave Kiro were
drafted with Codex, and Codex is helping produce the demo video. Kiro created the initial application and implemented the application
features, fixes, and test suites described above. Jose directed the work and decided what to publish.

## Kiro features used
Conversation-driven development in the Kiro CLI with its shell, file and web tools. **Specs, hooks, steering files and MCP servers
were not used** during development. The `.kiro/steering` file in this repository was written on 4 Dec 2026 to record the rules the
work followed; it is labelled as such and did not guide earlier work.
