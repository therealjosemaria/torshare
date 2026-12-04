# Profiling: would C or another native component help? (2026-12-04)

Sources: `profile-local-mac-*.json`, `profile-local-pi-*.json` (local ceilings, no Tor; `../profile_local.py`), per-process CPU
recorded for every download in `fair-20261204T014350Z.json` (5 MiB, 60 warm downloads) and `fair-20261204T025417Z.json` (50 MiB,
exploratory, one setup, 6 attempts).

## 1. Local ceilings of TorShare's own code (no Tor, 64 MiB)
| Measurement | Mac (M1 Pro) | Pi 5 |
|---|---|---|
| SHA-256 of the file (hashlib) | 1,715 MiB/s | 1,241 MiB/s |
| TorShare server → plain HTTP client, loopback | 1,671 MiB/s | 1,812 MiB/s |
| TorShare `download()` 1 worker via a local Python SOCKS relay (server, client and relay in one process) | 453 MiB/s | 282 MiB/s |
| Same, 4 workers | 154 MiB/s | 48 MiB/s |
Over Tor, payload moved at 0.1–0.4 MiB/s per single stream and 0.3–0.8 MiB/s with four workers (5 MiB, warm), and 0.5–1.2 MiB/s in
the 50 MiB run. The slowest local ceiling (48 MiB/s, Pi, four workers, everything in one process) is still about 40 times the fastest
Tor rate observed.

## 2. CPU seconds per download over Tor (median, warm)
| Component | 5 MiB, TorShare 1w | 5 MiB, TorShare 4w | 5 MiB, OnionShare | 50 MiB, TorShare 1w | 50 MiB, TorShare 4w | 50 MiB, OnionShare (1 sample) |
|---|---|---|---|---|---|---|
| Pi: TorShare server process | 0.05 | 0.04 | – | 0.26 | 0.15 | – |
| Pi: OnionShare server process | – | – | 0.03 | – | – | 0.23 |
| Pi: Tor serving that service | 0.53 | 0.48 | 0.48 | 4.31 | 3.64 | 4.23 |
| Mac: client Tor | 0.62 | 0.55 | 0.56 | 4.80 | 3.88 | 3.50 |
| Mac: harness process (TorShare client **plus** the HTTP-parsing timing relay) | 0.39 | 0.40 | 0.22 | 2.42 | 2.19 | 0.86 |
| Mac: OnionShare downloader process | – | – | 0.79 | – | – | 2.56 |
Wall time per download was 14–18 s (5 MiB) and 46–104 s (50 MiB), so every component used a small fraction of one core. The Mac
harness figure is an upper bound for TorShare's client, because the measuring relay runs in the same process.

## 3. System view
- Pi: system CPU averaged 1.2–1.4% (5 MiB) and 1.9–2.9% (50 MiB); Tor's mean CPU was 4–8% of one core during 50 MiB downloads;
  temperature 53–55 °C; throttle flag `0x0` throughout; at least 5.6 GB memory available. Single 0.5 s samples on the busiest core
  reached 100%, but no sustained saturation was seen.
- Mac: system CPU averaged 16–20% including other applications (load average 2–6).
- Disk: a 5 MiB or 50 MiB write plus one hash pass; verify + save took 0.01–0.2 s.
- Waiting dominated: Tor's SOCKS replies (0.8–3 s warm, up to 120 s in outliers) and the payload transfer through Tor circuits.

## 4. Conclusion
**No demonstrated CPU bottleneck.** The largest CPU consumers are the Tor processes, which are already native code; TorShare's
own process used about 0.05–0.4 s of CPU per 5 MiB. SHA-256 already runs in native code through Python's hashlib. There is no
specific TorShare component where a C rewrite would plausibly shorten end-to-end time on these devices, so no native experiment is
proposed. A native component would add packaging (compilers or prebuilt binaries for macOS and ARM Linux), a larger attack surface for
parsing untrusted peer data, and maintenance cost, and it would still need to pass the same integrity and fail-closed tests.

Not measured: many simultaneous downloaders from one Pi (server concurrency), very slow storage (SD cards), or files of several GB.
Those are the cases where a CPU or I/O limit could appear first.

## 5. The 50 MiB exploratory run (one setup, Pi → Mac, `fair-20261204T025417Z.json`)
| Attempt | Path | Result |
|---|---|---|
| 1 | OnionShare downloader, first attempt on the service | **failed** after 30 s: no SOCKS reply within OnionShare's own 30 s connect timeout (`error_download_timeout`) |
| 2 | TorShare 1 worker, first attempt on the service | 106.5 s |
| 3 | TorShare 4 workers, first use after a successful contact | 47.3 s |
| 4 | OnionShare downloader, its second attempt | 50.1 s |
| 5 | TorShare 4 workers, warm | 46.1 s |
| 6 | TorShare 1 worker, warm | 104.1 s |
All 5 completed files matched the checksum. Single-stream payload rates: TorShare about 0.5 MiB/s, OnionShare about 1.1 MiB/s, on
different services and circuits, one sample each. Whether TorShare's single stream is slower on long transfers, or this was circuit
variation, is not determined; it is the most useful next measurement (repeat 50 MiB over several fresh setups).
