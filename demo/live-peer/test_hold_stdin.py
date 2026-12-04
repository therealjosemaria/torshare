"""Tests for hold_stdin.py (run: python demo/live-peer/test_hold_stdin.py). Uses small Python child processes only;
creates no files."""
import os
import signal
import subprocess
import sys
import time
import unittest

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hold_stdin.py")
# A stand-in for TorShare's prompt: prints each line it reads, exits on "quit", reports end of input.
PROMPT = ("import sys\n"
          "for line in sys.stdin:\n"
          "    print('got', line.strip(), flush=True)\n"
          "    if line.strip() == 'quit':\n"
          "        sys.exit(0)\n"
          "print('EOF', flush=True)\n"
          "sys.exit(7)\n")


def start(child_code, *opts):
    return subprocess.Popen([sys.executable, RUNNER, *opts, "--", sys.executable, "-c", child_code],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


class HoldStdin(unittest.TestCase):
    def test_input_stays_open_until_stopped_then_quit_is_sent(self):
        p = start(PROMPT)
        time.sleep(1.5)
        self.assertIsNone(p.poll(), "the child must not see end of input")
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 0)
        self.assertIn("got quit", out)
        self.assertNotIn("EOF", out)
        lines = [x for x in err.splitlines() if x.startswith("[runner ")]
        self.assertEqual(len(lines), 3, err)  # started, signal, exited: each on its own line with a timestamp
        self.assertRegex(lines[1], r"^\[runner \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}\] signal 15: asking TorShare to quit$")

    def test_child_exit_on_its_own_is_reported_as_failure_for_a_restart(self):
        p = start("import sys; sys.exit(0)")
        p.communicate(timeout=20)
        self.assertEqual(p.returncode, 1)
        p = start("import sys; sys.exit(5)")
        p.communicate(timeout=20)
        self.assertEqual(p.returncode, 5)

    def test_child_that_ignores_quit_is_terminated_after_the_timeout(self):
        p = start("import time\nwhile True: time.sleep(1)\n", "--stop-timeout", "1")
        time.sleep(1)
        t0 = time.monotonic()
        p.send_signal(signal.SIGTERM)
        _, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0)
        self.assertIn("terminating", err)
        self.assertLess(time.monotonic() - t0, 15)

    def test_usage_error_without_command(self):
        p = subprocess.run([sys.executable, RUNNER], capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
