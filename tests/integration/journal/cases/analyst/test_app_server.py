"""Exercise the preflight's stdio boundary with deterministic transcripts."""

import io
import os
import unittest
from unittest.mock import patch

from cases.analyst.app_server import MAX_FRAME, AppServerRpc

REPLY = b'{"id":1,"result":{"ephemeral":true}}\n'


class AppServerRpcTests(unittest.TestCase):
    """Verify bounded replies and errors observed after a matching response."""

    def test_rejects_bad_stdout_after_final_reply(self) -> None:
        """The probe fails even when the requested response arrived first."""
        for trailing in (b"{\n", b"[]" + b" " * MAX_FRAME + b"\n", b"[]\n"):
            with self.subTest(trailing=trailing[:8]):
                read_fd, write_fd = os.pipe()
                with (
                    os.fdopen(read_fd, "rb") as stdout,
                    os.fdopen(write_fd, "wb", buffering=0) as server,
                ):
                    client = AppServerRpc(io.BytesIO(), stdout, timeout=1)
                    server.write(REPLY)
                    self.assertEqual(
                        client.apply("thread/start", {}, ident=1),
                        {"ephemeral": True},
                    )
                    server.write(trailing)
                    server.close()
                    with self.assertRaises((RuntimeError, ValueError)):
                        client.finish()

    def test_skips_notification_bursts(self) -> None:
        """Notifications can precede a reply without filling the reply backlog."""
        stdout = io.BytesIO(
            b'{"method":"thread/status/changed"}\n' * 1024 + REPLY
        )
        client = AppServerRpc(io.BytesIO(), stdout, timeout=1)
        self.assertEqual(
            client.apply("thread/start", {}, ident=1), {"ephemeral": True}
        )
        client.finish()

    def test_unrelated_replies_do_not_renew_the_deadline(self) -> None:
        """An unrelated reply observed before expiration cannot extend the wait."""
        stdout = io.BytesIO(b'{"id":2,"result":{}}\n' + REPLY)
        client = AppServerRpc(io.BytesIO(), stdout, timeout=1)
        with (
            patch(
                "cases.analyst.app_server.monotonic",
                side_effect=(0, 0.25, 0.5, 1),
            ),
            self.assertRaises(TimeoutError),
        ):
            client.apply("thread/start", {}, ident=1)
        client.finish()

    def test_rejects_unconsumed_reply_backlog(self) -> None:
        """A process sending unsolicited replies fails before filling memory."""
        stdout = io.BytesIO(b'{"id":2,"result":{}}\n' * 1024)
        client = AppServerRpc(io.BytesIO(), stdout, timeout=1)
        with self.assertRaisesRegex(RuntimeError, "pending reply limit"):
            client.finish()


if __name__ == "__main__":
    unittest.main()
