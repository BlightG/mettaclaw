import contextlib
import io
from pathlib import Path
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
STOP = object()


class IRCConnectionTests(unittest.TestCase):
    def run_connection(self, relative_path, scenarios):
        path = ROOT / relative_path
        module = types.ModuleType("irc_test")
        exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
        clock = [0]
        sent = []

        def pong():
            ping = next(data for data in reversed(sent) if data.startswith(b"PING :"))
            return b":server PONG server " + ping[len(b"PING "):]

        class Socket:
            def __init__(self, steps):
                self.steps = iter(steps)
                self.closed = False

            def settimeout(self, value):
                pass

            def sendall(self, data):
                sent.append(data)

            def recv(self, size):
                clock[0], value = next(self.steps)
                if value is STOP:
                    module._stop_event.set()
                    return b""
                if isinstance(value, Exception):
                    raise value
                return pong() if value == "pong" else value

            def close(self):
                self.closed = True

        connections = [item if isinstance(item, Exception) else Socket(item) for item in scenarios]
        output = io.StringIO()
        with (
            patch.object(module.socket, "create_connection", side_effect=connections) as connect,
            patch.object(module.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(module.time, "monotonic_ns", side_effect=lambda: int(clock[0] * 1e9)),
            patch.object(module.time, "sleep") as sleep,
            patch.object(module._stop_event, "wait", return_value=False),
            contextlib.redirect_stdout(output),
        ):
            module._irc_loop("#test", "example.invalid", 6667, "bot")
        self.assertTrue(all(item.closed for item in connections if isinstance(item, Socket)))
        self.assertIsNone(module._sock)
        self.assertFalse(module._connected)
        return module, sent, connect.call_count, sleep.call_count, output.getvalue()

    def copies(self):
        return ("channels/irc.py", "repos/mettaclaw/channels/irc.py")

    def test_quiet_connection_responds_to_heartbeats_and_receives_fragments(self):
        for path in self.copies():
            with self.subTest(path=path):
                module, sent, count, sleeps, logs = self.run_connection(path, [[
                    (0, b":server 001 bot :Welcome\r\n:bot!u@host JOIN :#test\r\n"),
                    (60, TimeoutError()),
                    (61, "pong"),
                    (62, b"PI"),
                    (63, b"NG :server-token\r\n:bad PRIVMSG #test\r\n:birhane!u@h PRIVMSG #test :evaluate (+"),
                    (64, b" 1 2)\r\n"),
                    (122, TimeoutError()),
                    (123, "pong"),
                    (124, STOP),
                ]])
                self.assertEqual(count, 1)
                self.assertEqual(logs.count("Client heartbeat confirmed"), 2)
                self.assertIn(b"PONG :server-token\r\n", sent)
                self.assertEqual(module.getLastMessage(), "birhane: evaluate (+ 1 2)")
                self.assertIn("Received from birhane", logs)
                self.assertEqual(sleeps, 3)  # Registration and JOIN, never heartbeat traffic.

    def test_missing_matching_pong_reconnects_even_with_other_traffic(self):
        for path in self.copies():
            with self.subTest(path=path):
                _, sent, count, _, logs = self.run_connection(path, [
                    [(60, TimeoutError()),
                     (61, b":server PONG server :unrelated-token\r\n"),
                     (90, b":other!u@h PRIVMSG #test :still here\r\n")],
                    [(91, b":server 001 bot :Welcome\r\n"), (92, STOP)],
                ])
                self.assertEqual(count, 2)
                self.assertIn("did not answer client PING", logs)
                self.assertEqual(sent.count(b"NICK bot\r\n"), 2)
                self.assertIn(b"JOIN #test\r\n", sent)

    def test_closed_connection_and_nickname_collision_retry_same_identity(self):
        for path in self.copies():
            with self.subTest(path=path):
                _, sent, count, _, logs = self.run_connection(path, [
                    [(0, b"")],
                    [(1, b":server 433 * bot :Nickname in use\r\n")],
                    [(2, b":server 001 bot :Welcome\r\n"), (3, STOP)],
                ])
                self.assertEqual(count, 3)
                self.assertEqual([data for data in sent if data.startswith(b"NICK ")],
                                 [b"NICK bot\r\n"] * 3)
                self.assertIn("Nickname bot is still in use", logs)

    def test_connection_failure_retries(self):
        for path in self.copies():
            with self.subTest(path=path):
                _, _, count, _, logs = self.run_connection(path, [
                    OSError("connection refused"), [(0, STOP)],
                ])
                self.assertEqual(count, 2)
                self.assertIn("connection refused", logs)


if __name__ == "__main__":
    unittest.main()
