"""Start-up and shutdown behaviour of main() (Tor and onion publishing are mocked; no network).

Found while preparing a first-time user walkthrough: with the local port already in use, main() crashed with an
UnboundLocalError after starting Tor, and did not stop that Tor process.
"""
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from test_security_regressions import app


def run_main(argv, **patches):
    with patch.object(sys, 'argv', ['torshare.py'] + argv), patch.object(app, 'HOME', Path(tempfile.mkdtemp())):
        ctx = [patch.object(app, k, v) for k, v in patches.items()]
        for c in ctx:
            c.start()
        try:
            return app.main()
        finally:
            for c in ctx:
                c.stop()


class Startup(unittest.TestCase):
    def setUp(self):
        self.share = tempfile.mkdtemp()

    def test_port_in_use_gives_a_clear_message_and_starts_nothing(self):
        busy = socket.socket()
        busy.bind(('127.0.0.1', 0))
        busy.listen()
        self.addCleanup(busy.close)
        start_tor = MagicMock()
        with self.assertRaises(SystemExit) as caught:
            run_main(['--port', str(busy.getsockname()[1]), '--share', self.share], start_tor=start_tor)
        self.assertIn('cannot use local port', str(caught.exception))
        self.assertIn('--port', str(caught.exception))
        start_tor.assert_not_called()

    def test_tor_start_failure_releases_the_port(self):
        port = socket.socket()
        port.bind(('127.0.0.1', 0))
        number = port.getsockname()[1]
        port.close()
        with self.assertRaises(OSError):
            run_main(['--port', str(number), '--share', self.share], start_tor=MagicMock(side_effect=OSError('tor failed')))
        again = socket.socket()  # the HTTP server must have been closed, so the port is free again
        again.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        again.bind(('127.0.0.1', number))
        again.close()

    def test_normal_exit_stops_tor_and_server(self):
        port = socket.socket()
        port.bind(('127.0.0.1', 0))
        number = port.getsockname()[1]
        port.close()
        proc, ctl = MagicMock(), MagicMock()
        run_main(['--port', str(number), '--share', self.share], start_tor=MagicMock(return_value=(proc, ctl)),
                 publish=MagicMock(return_value='b' * 56 + '.onion'), repl=MagicMock())
        proc.terminate.assert_called_once()
        ctl.close.assert_called_once()
        with socket.socket() as again:
            again.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            again.bind(('127.0.0.1', number))

    def test_publish_failure_still_stops_tor(self):
        port = socket.socket()
        port.bind(('127.0.0.1', 0))
        number = port.getsockname()[1]
        port.close()
        proc, ctl = MagicMock(), MagicMock()
        with self.assertRaises(RuntimeError):
            run_main(['--port', str(number), '--share', self.share], start_tor=MagicMock(return_value=(proc, ctl)),
                     publish=MagicMock(side_effect=RuntimeError('publish failed')))
        proc.terminate.assert_called_once()

    def test_missing_tor_message_names_the_right_installer(self):
        for platform, expected in (('darwin', 'brew install tor'), ('linux', 'apt install tor')):
            with patch.object(app.shutil, 'which', return_value=None), patch.object(app.sys, 'platform', platform):
                with self.assertRaises(SystemExit) as caught:
                    app.start_tor()
            self.assertIn(expected, str(caught.exception), platform)


if __name__ == '__main__':
    unittest.main(verbosity=2)
