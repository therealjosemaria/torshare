#!/usr/bin/env python3
"""Run TorShare as a long-lived service.

TorShare's prompt exits when its input ends, and a service manager gives it no input. This runner starts the
command after `--` with a stdin pipe that stays open and is never written to, except for one `quit` line when the
runner is asked to stop (SIGTERM, SIGINT or SIGHUP), so TorShare shuts its own Tor down cleanly. If the command
exits by itself, the runner exits with a non-zero status so the service manager restarts it.

Usage: hold_stdin.py [--stop-timeout SECONDS] -- COMMAND [ARGS...]
"""
import signal
import subprocess
import sys
import time


def log(msg):
    """One timestamped line on stderr, starting on a new line (TorShare's prompt leaves the last line open)."""
    sys.stderr.write(f"\n[runner {time.strftime('%Y-%m-%dT%H:%M:%S%z')}] {msg}\n")
    sys.stderr.flush()


def main(argv):
    if "--" not in argv:
        print(__doc__, file=sys.stderr)
        return 2
    opts, cmd = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    stop_timeout = float(opts[opts.index("--stop-timeout") + 1]) if "--stop-timeout" in opts else 25.0
    if not cmd:
        print("no command given", file=sys.stderr)
        return 2
    child = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    log(f"started pid {child.pid}")
    stop_at = [None]

    def stop(signum, _frame):
        if stop_at[0] is not None:
            return
        stop_at[0] = time.monotonic() + stop_timeout
        log(f"signal {signum}: asking TorShare to quit")
        try:
            child.stdin.write(b"quit\n")
            child.stdin.flush()
        except OSError:
            pass

    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, stop)
    while True:
        try:
            rc = child.wait(timeout=1)
            break
        except subprocess.TimeoutExpired:
            if stop_at[0] is not None and time.monotonic() > stop_at[0]:
                log("did not quit in time: terminating")
                child.terminate()
                try:
                    rc = child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    rc = child.wait()
                break
    log(f"child exited with status {rc}")
    if stop_at[0] is not None:
        return 0
    return rc if rc else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
