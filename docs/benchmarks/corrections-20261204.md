# Corrections to earlier benchmark reports (dated 2026-12-04)

The original summaries and raw JSON are unchanged (preserved, with SHA-256, in
`~/torshare-backups/pre-reliability-20261204-115747/`). This file lists what was wrong or ambiguous in them, recomputed from
the raw JSON with a script (sample lists, medians, ranges and pairs). Findings that were correct for their study are not
repeated here and remain valid with the caveats already stated in each summary.

## 1. OnionShare warm samples in `rush-summary.md` (transcription error)
`rush-summary.md` listed OnionShare's warm samples by block as `14.6, 17.7, 15.8 | 15.7, 15.6, 22.6 | 26.9, 40.7, 15.6`.
The raw JSON (`rush-20261203T151549Z.json`, execution order within each block) is:

| Block | Transcribed | Raw |
|---|---|---|
| 1 | 14.6, 17.7, 15.8 | 14.6, 17.7, 15.8 |
| 2 | 15.7, 15.6, 22.6 | **13.6**, 15.7, 15.6 |
| 3 | 26.9, 40.7, **15.6** | **22.6**, 26.9, 40.7 |

13.6 was omitted, 22.6 was placed in block 2 instead of block 3, and 15.6 appeared twice. The pooled median (15.8) and range
(13.6–40.7) in the main table were correct. A programmatic check of every other sample list, median and range in
`rush-summary.md`, `focused-summary.md` and `compare-summary.md` against their raw JSON found no other discrepancy.

## 2. First-contact labels in `rush-summary.md`
The harness marked a service as "contacted" when an attempt started, not when it succeeded. Relabelled from what actually happened:

| Block | Order | Downloader | Recorded label | What actually happened | Result |
|---|---|---|---|---|---|
| 1 | 1 | onionRush → OnionShare | first-contact | first attempt on that service | ok, 28.2 s |
| 1 | 2 | TorShare 1w | first-contact | first attempt on that service | ok, 27.5 s |
| 1 | 3–5 | TorShare 4w, onionRush → TorShare, OnionShare | first-use | first use after a successful contact | ok, 18.4 / 34.8 / 21.5 s |
| 2 | 1 | TorShare 4w | first-contact | first attempt on the TorShare service | **failed** (60 s connect timeout) |
| 2 | 2 | TorShare 1w | first-use | **after a failed contact** (no earlier success) | **failed** (60 s) |
| 2 | 3 | onionRush → TorShare | first-use | **first successful contact** with that service | ok, 134.0 s |
| 2 | 4 | onionRush → OnionShare | first-contact | first attempt on that service | ok, 21.3 s |
| 2 | 5 | OnionShare | first-use | first use after a successful contact | ok, 18.7 s |
| 3 | 1 | onionRush → OnionShare | first-contact | first attempt on that service | ok, 119.8 s |
| 3 | 2 | TorShare 1w | first-contact | first attempt on that service | ok, 23.6 s |
| 3 | 3–5 | onionRush → TorShare, OnionShare, TorShare 4w | first-use | first use after a successful contact | ok, 50.9 / 29.6 / 27.6 s |

So the "onionRush → TorShare, first use: median 50.9 s (34.8–134.0)" row mixed one first *successful* contact (134.0 s, after two
failed attempts by other downloaders) with two uses after a successful contact (34.8, 50.9 s). Only these 2-3 observations exist
per downloader; all cold results are exploratory.

## 3. "First file byte" in `rush-summary.md`
The column "First file byte after start" (1.7 / 1.8 / 9.2 / 2.1 / 8.5 s) recorded the first bytes the relay saw arriving on a
connection that later carried data. For TorShare that first response on the kept-alive connection is the **`/list` response**; for
onionRush and OnionShare it is the **HTTP response headers**, not file payload. It should have been labelled "first response bytes on
a data connection". The new harness (`timing_relay.py`) parses HTTP boundaries and reports the first payload byte separately.

## 4. Circuit-setup wording in `rush-summary.md`
The report said onionRush "spent about 9 s building circuits before the first file byte". What was observed: a median of about
9 s from process start to the first response bytes on a chunk connection; Tor control events recorded 5 newly built rendezvous
circuits for the service during every onionRush download, against none for TorShare's and OnionShare's warm downloads; and the
SOCKS connect waits (request to Tor's reply) were longer for onionRush (median first wait 3.3 s, slowest per download 8.2 s) than
for TorShare (about 0.9 s). The share of those waits spent constructing circuits, versus introduction and rendezvous handshakes or
other Tor scheduling, was not measured. "For a 5 MiB file that set-up cost outweighed the parallel transfer" is a hypothesis
consistent with these observations, not a demonstrated cause.

## 5. Statistics (same-server run, `rush-20261203T151549Z.json`, warm only)
The nine warm rounds are three rounds in each of **three** fresh setups; rounds within a setup share circuits and are not independent.

| Comparison | Ratio of pooled medians | Median of paired ratios | Rounds first faster / slower | Per-setup median ratio | Setups first faster |
|---|---|---|---|---|---|
| TorShare 4w / TorShare 1w | 0.77 | 0.85 | 6 / 3 | 0.49, 3.57, 0.85 | 2 of 3 |
| onionRush / TorShare 1w (TorShare server) | 1.12 | 1.10 | 3 / 6 | 0.86, 1.12, 1.29 | 1 of 3 |
| onionRush / TorShare 4w (TorShare server) | 1.45 | 1.42 | 3 / 6 | 1.66, 0.31, 1.52 | 1 of 3 |
| onionRush / OnionShare (OnionShare server) | 1.43 | 1.33 | 2 / 7 | 1.38, 1.31, 0.94 | 1 of 3 |
| TorShare 4w / onionRush → OnionShare (cross-server) | 0.67 | 0.54 | 6 / 3 | 0.44, 3.89, 0.50 | 2 of 3 |
| TorShare 4w / OnionShare (cross-server) | 0.95 | 0.71 | 6 / 3 | 0.71, 4.48, 0.47 | 2 of 3 |
| TorShare 1w / OnionShare (cross-server) | 1.23 | 1.26 | 3 / 6 | 1.40, 1.26, 0.61 | 1 of 3 |
Failures in that run: 2 (both TorShare, block 2, first attempts on the TorShare service, 60 s connect timeouts). No checksum failure.

The summary's "TorShare 4w / TorShare 1w: 0.85, faster in 6/9" used the median of paired ratios; the ratio of pooled medians is 0.77.
"TorShare 4w / OnionShare downloader 0.71, faster in 6/9" is the median of paired ratios; the pooled-median ratio is 0.95, and the
result depends heavily on setup 2 (4.48).

## 6. `focused-summary.md`
Its sample lists, medians and ranges match the raw JSON. Clarifications:
- "Faster in 9 of 9 paired rounds" = 3 rounds in each of 3 setups; per-setup median ratios for TorShare 4w / OnionShare public were
  0.56, 0.33, 0.64 (3 of 3 setups). Ratio of pooled medians 11.6 / 18.6 = 0.62.
- Its first contacts were real first attempts (each variant had its own never-contacted service) and all succeeded.
- "First response byte after request" for TorShare was the `/list` response; "file transfer" for OnionShare was the relay data span,
  which starts at the response headers. Neither is a first-payload-byte measurement.

## 7. Project wording that relied on superseded results
- README: "TorShare's normal single-stream download was slower than OnionShare 2.7.3's downloader in every paired comparison" came
  from `compare-20261203T083106Z.json` (7 of 7 rounds, two setups sharing services). Later runs did not repeat it
  (`focused-…`: 3 of 9 rounds faster, pooled ratio 1.13; `rush-…`: 3 of 9, pooled ratio 1.23). Replaced with run-specific wording.
- `docs/RESURRECTION.md`: "peers do not see each other's IP addresses" was absolute; replaced with qualified wording.
