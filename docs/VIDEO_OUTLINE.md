# Demo video outline (target 2:45, public on YouTube)

Use only the synthetic files from `demo/make_demo_files.sh` and your own narration. Do not show real onion addresses you
intend to keep (the demo addresses are throwaway), personal files, SSH sessions, or third-party logos.

| Time | Show | Say (summary) |
|---|---|---|
| 0:00–0:20 | Title card, then two terminals side by side (Mac and Raspberry Pi if available) | Early file sharing let you search and download from people directly. TorShare brings that back over Tor onion services, for small groups who already know each other. |
| 0:20–0:45 | Both peers starting; "Your address" lines | Each peer starts its own Tor and becomes an onion service. No server, no account. |
| 0:45–1:20 | `add`, `discover` (if three peers), `search`, `ls` | Add one peer, learn others from it, search file names across peers. The hidden file is not listed. |
| 1:20–1:50 | `get` and "sha256 verified"; compare with the hash printed by the demo script | Every download is checked against the sharer's listed hash and resumes if interrupted. |
| 1:50–2:15 | `parallel 4`, then `get` again | Experimental: four Tor circuit identities. In our tests on one home network it was often faster than one stream, but not always, and it adds network load. |
| 2:15–2:35 | Refused `.private-notes` and `../` requests | Only regular files directly in the shared folder are served. Traffic goes only through Tor; if Tor is down, downloads fail. |
| 2:35–2:45 | Limitations card | Anyone with your address can see your file list. Not audited. Built and tested with Kiro (tests, benchmarks, fixes). |

Benchmark graphic, if shown: one chart from `docs/BENCHMARKS.md` with its conditions written on it (5 MiB, Pi to Mac, home
network, N setups, public OnionShare share), not a general claim.
