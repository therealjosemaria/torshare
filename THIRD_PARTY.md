# Third-party software

## Installed with `pip install -r requirements.txt` (not included in this repository)
| Package | Version tested | License (from package metadata) | Used for |
|---|---|---|---|
| requests | 2.34.2 | Apache-2.0 | HTTP client (all traffic through Tor's SOCKS port) |
| PySocks | 1.7.1 | BSD | SOCKS5 support for requests |
| stem | 1.8.2 | LGPL-3.0 | starting and controlling the private Tor process |
| urllib3 | 2.8.0 | MIT | dependency of requests |
| certifi | 2026.11.20 | MPL-2.0 | dependency of requests |
| idna | 3.20 | BSD-3-Clause | dependency of requests |
| charset-normalizer | 3.5.3 | MIT | dependency of requests |

## Required separately (not included)
| Program | Version tested | License | Notes |
|---|---|---|---|
| Tor | 0.4.9.17 (macOS Homebrew; Raspberry Pi: built from the official release tarball, checksum verified) | BSD-3-Clause | TorShare starts its own private Tor process |
| Python | 3.12 (macOS), 3.13 (Raspberry Pi OS) | PSF | |

## Used only for benchmarking (not included, not required to run TorShare)
| Program | Version | License | How it was used |
|---|---|---|---|
| OnionShare CLI and desktop download code | 2.7.3 | GPL-3.0-or-later | `onionshare-cli` served the comparison share; the desktop app's unmodified `DownloadThread` was run headless as the comparison downloader. Its source is not copied into this repository. |
| onionRush | 1.2.0, commit 5ea0b49 | MIT | real binary built from source, used as a comparison downloader |

TorShare does not include or modify code from OnionShare or onionRush.

TorShare's own code is released under the MIT license. Third-party components retain their own licenses; if you redistribute or bundle them, follow their individual notice and distribution terms, including Stem's LGPL requirements.
