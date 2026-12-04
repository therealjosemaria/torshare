"""Messages a user sees at the TorShare prompt.

Found in the Mac/Pi walkthrough: after a peer restarted, the first request timed out and the prompt printed a raw
200+ character exception (`ConnectTimeout: SOCKSHTTPConnectionPool(host=..., port=80): Max retries exceeded ...`).
"""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

import requests

from test_security_regressions import ONION_B, app

LONG = (f"SOCKSHTTPConnectionPool(host='{ONION_B}', port=80): Max retries exceeded with url: /list "
        "(Caused by ConnectTimeoutError(<SOCKSConnection(...)>, 'Connection timed out. (connect timeout=60)'))")


def run_repl(lines):
    buf = io.StringIO()
    with patch("builtins.input", side_effect=list(lines) + ["quit"]), contextlib.redirect_stdout(buf):
        app.repl()
    return buf.getvalue()


class Explain(unittest.TestCase):
    def test_timeout_is_short_and_actionable(self):
        msg = app.explain(requests.exceptions.ConnectTimeout(LONG))
        self.assertIn("timed out", msg)
        self.assertIn("Try again", msg)
        self.assertNotIn("SOCKSHTTPConnectionPool", msg)
        self.assertNotIn(ONION_B, msg)

    def test_local_tor_down(self):
        e = requests.exceptions.ConnectionError("SOCKSHTTPConnectionPool: Failed to establish a new connection: "
                                                "[Errno 61] Connection refused (127.0.0.1:9251)")
        self.assertIn("local Tor", app.explain(e))
        self.assertIn("local Tor", app.explain(requests.exceptions.ProxyError("x")))

    def test_peer_connection_failure(self):
        self.assertIn("peer may be offline", app.explain(requests.exceptions.ConnectionError("SOCKS5 general failure")))

    def test_invalid_address(self):
        self.assertIn("56 letters", app.explain(ValueError("invalid v3 onion address")))

    def test_unreadable_reply(self):
        self.assertIn("could not read", app.explain(json.JSONDecodeError("x", "doc", 0)))

    def test_unexpected_errors_keep_their_type_but_are_bounded(self):
        msg = app.explain(RuntimeError("z" * 1000))
        self.assertTrue(msg.startswith("RuntimeError: "))
        self.assertLessEqual(len(msg), 220)


class Prompt(unittest.TestCase):
    def test_get_timeout_prints_one_plain_line(self):
        with patch.object(app, "download", side_effect=requests.exceptions.ConnectTimeout(LONG)):
            out = run_repl([f"get {ONION_B} file.bin"])
        errors = [x for x in out.splitlines() if x.startswith("error:")]
        self.assertEqual(len(errors), 1)
        self.assertIn("timed out", errors[0])
        self.assertNotIn("SOCKSHTTPConnectionPool", out)
        self.assertNotIn("Traceback", out)

    def test_ls_with_bad_address_is_explained(self):
        out = run_repl(["ls not-an-address"])
        self.assertIn("error: invalid v3 onion address", out)

    def test_prompt_keeps_running_after_an_error(self):
        with patch.object(app, "download", side_effect=[requests.exceptions.ReadTimeout("slow"), True]) as d:
            out = run_repl([f"get {ONION_B} a.bin", f"get {ONION_B} a.bin"])
        self.assertEqual(d.call_count, 2)
        self.assertEqual(out.count("error:"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
