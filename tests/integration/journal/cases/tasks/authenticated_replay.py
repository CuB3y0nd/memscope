"""Run the same public input with and without a real authenticated task entry."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.authentication import authenticated_caller
from memscope import MemScope
from transport.http import EXECUTION_SOURCE, READ_TOKEN, request
from transport.sdk import sdk_environment


def verify() -> None:
    """Verify that the SDK records only the caller admitted by the socket."""
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        with sdk_environment():
            sdk = MemScope()
            assert sdk.wait_until_ready(3), sdk.issues
            try:
                authentication = authenticated_caller(root)
                for principal in (None, authentication):
                    with sdk.task(
                        input="Read the current task", principal=principal
                    ) as scope:
                        scope.record_result({"accepted": True})
                    assert scope.run_id
                    if principal is None:
                        anonymous = scope.run_id
                    else:
                        admitted = scope.run_id
            finally:
                report = sdk.finish()[EXECUTION_SOURCE]
            assert report is not None and report.delivery == "drained"

    anonymous_run = request(
        f"runs/{EXECUTION_SOURCE}/{anonymous}", token=READ_TOKEN
    )
    admitted_run = request(
        f"runs/{EXECUTION_SOURCE}/{admitted}", token=READ_TOKEN
    )
    assert anonymous_run["session_id"] is admitted_run["session_id"] is None
    assert "authentication" not in anonymous_run["start"]
    assert admitted_run["start"]["authentication"] == {
        "principal": {"issuer": "local-entry", "subject": "local-operator"},
        "method": "unix_peer_credentials",
    }
    assert admitted_run["result"]["output"] == {"accepted": True}
    print(
        "SDK task entry passed actual peer credentials and anonymous controls."
    )


if __name__ == "__main__":
    verify()
