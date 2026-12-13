"""Qualify one restored task against a real answer provider and Journal."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from replay.profile import PROFILE

from runner.gateway import answer_gateway
from runner.restored.capture_socket import CAPTURE_ORIGIN, capture_gateway
from runner.restored.launch import (
    RestoredCapabilities,
    RestoredResult,
    run_restored,
)


def verify_restored_capture(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    native_scope: str,
    question: str,
    expected_memory: str,
    canary: Path,
    ollama_port: int,
) -> None:
    """Launch one actual request and verify its exact durable evidence.

    The disposable test Journal grants writes to two sources scoped to the
    attempt. SDK delivery remains on its background threads. The adapter's
    current qualification uses provider usage and actual Journal reads. It
    does not turn an ordinary completed task into an ending manifest.
    """
    from transport.http import BASE_URL, EXECUTION_TOKEN, INGEST_TOKEN
    from transport.sdk import sdk_configuration

    origin = urlsplit(BASE_URL)
    if (
        origin.scheme != "http"
        or origin.hostname != "127.0.0.1"
        or origin.port is None
    ):
        raise ValueError(
            "Expected a disposable loopback Journal for qualification"
        )
    answer = PROFILE["answer"]
    with TemporaryDirectory(prefix="restored-qualify-") as directory:
        scratch = Path(directory)
        authorized = frozenset(
            (f"Bearer {EXECUTION_TOKEN}", f"Bearer {INGEST_TOKEN}")
        )
        with (
            capture_gateway(scratch, origin.port, authorized) as capture,
            sdk_configuration(scratch, CAPTURE_ORIGIN),
            answer_gateway(
                ollama_port,
                answer["tag"],
                answer["digest"],
                dict(answer["options"]),
            ) as model,
        ):
            configuration = scratch / "memscope-sdk.toml"
            configuration.chmod(0o444)
            (reply,) = run_restored(
                image,
                vector_container,
                history,
                collection,
                native_scope,
                (question,),
                canary,
                capabilities=RestoredCapabilities(
                    model, capture, configuration
                ),
            )
        (usage,) = model.usage
        if (
            usage.provider_status != 200
            or usage.input_tokens is None
            or usage.output_tokens is None
            or model.address.exists()
            or capture.exists()
        ):
            raise RuntimeError(
                "Real answer usage or capability removal was not verified"
            )

    coverage = _verify_evidence(reply, question, expected_memory)
    print(
        "Verified the restored application's task, original recall slot, "
        "model context, terminal output, one metered real answer, and cleanup. "
        f"Provider usage included {usage.input_tokens} input and "
        f"{usage.output_tokens} output tokens."
    )
    print(f"Journal source coverage remains {', '.join(coverage)}.")


def _verify_evidence(
    reply: RestoredResult, question: str, expected_memory: str
) -> tuple[str, ...]:
    """Match the exact Worker request to the scoped Journal event chain."""
    from transport.http import EXECUTION_SOURCE, READ_TOKEN, SOURCE_ID, request

    page = request("events?include_runs=true", token=READ_TOKEN)
    assert page["next_cursor"] is None
    events = page["events"]
    (start,) = [
        row
        for row in events
        if row["observation"]["payload"]["kind"] == "task_started"
    ]
    assert start["source_id"] == EXECUTION_SOURCE
    start_event = start["observation"]
    recorded = json.loads(start_event["payload"]["input"]["text"])
    assert recorded["request_id"] == reply.request_id
    assert recorded["question"] == question
    run_id = start_event["run_id"]
    through = page["through"]
    run = request(
        f"runs/{EXECUTION_SOURCE}/{run_id}?through={through}", token=READ_TOKEN
    )
    assert run["start"]["event_id"] == start_event["event_id"]
    assert run["result"]["outcome"] == "completed"
    assert run["result"]["output"] == reply.result["answer"]
    (recall,) = run["recalls"]["searches"]
    assert recall["source_id"] == SOURCE_ID and recall["query"] == question
    (hit,) = recall["hits"]
    assert hit["text"] == expected_memory
    (context,) = [
        row
        for row in events
        if row["observation"]["payload"]["kind"] == "context_use"
    ]
    assert context["source_id"] == EXECUTION_SOURCE
    assert context["observation"]["run_id"] == run_id
    (fragment,) = context["observation"]["payload"]["memories"]
    assert fragment["injected"] == {
        "status": "available",
        "text": expected_memory,
    }
    assert fragment["sources"] == [
        {
            "source_id": SOURCE_ID,
            "event_id": recall["event_id"],
            "position": 0,
            "native_id": hit["native_id"],
        }
    ]
    (submitted,) = run["contexts"]
    assert submitted["event_id"] == context["observation"]["event_id"]
    (resolved,) = submitted["memories"]
    assert resolved["injected"] == fragment["injected"]
    assert resolved["sources"] == [
        {
            "source_id": SOURCE_ID,
            "event_id": recall["event_id"],
            "position": 0,
            "version_id": hit["version_id"],
        }
    ]
    report = run["coverage"]
    assert report["through"] == through
    assert tuple(source["source_id"] for source in report["sources"]) == (
        SOURCE_ID,
        EXECUTION_SOURCE,
    )
    statuses = tuple(str(source["status"]) for source in report["sources"])
    assert statuses == ("unknown", "unknown")
    return statuses
