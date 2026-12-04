---
inclusion: always
---
<!-- Written on 2026-12-04 in the final Kiro CLI session to record the rules that session followed.
     It did not exist during earlier development (see docs/KIRO_USAGE.md). -->

# TorShare working rules

- All client traffic goes through the local Tor SOCKS port. Never add a direct-connection fallback; keep `trust_env=False`.
- Serve only regular, non-hidden files directly inside the shared folder; open by descriptor with `O_NOFOLLOW`.
- The default download mode stays single-worker. Parallel mode is experimental and labelled as such.
- Every behaviour change needs a deterministic test; the security regression tests must keep passing on macOS and Linux.
- Tests and benchmarks use synthetic files and fresh Tor state only. Never record onion addresses, keys or relay identities.
- Performance statements name the benchmark they come from, keep failures, and avoid general superiority or anonymity claims.
