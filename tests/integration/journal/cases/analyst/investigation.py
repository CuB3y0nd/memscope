"""Verify scoped proposal submission and the same receipts read by Workbench."""

import os

from transport.http import INGEST_TOKEN, READ_TOKEN, WireObject, request
from transport.investigation import investigation, investigation_bridge


def inspect_write(
    finding: WireObject, claim: str, source: str, reason: str
) -> str:
    """Deny sibling observations, counterfeit citations and implicit repair authority."""
    path = f"findings/{finding['id']}/{finding['revision']}"
    request(path + "/investigation", token=READ_TOKEN, body={})
    assert request(path, token=READ_TOKEN)["finding"]["investigation"] == {
        "stage": "prepared"
    }
    proposal = path + "/proposal"
    request(proposal, 401, token=INGEST_TOKEN)
    assert request(proposal, token=READ_TOKEN) is None
    if probe := os.environ.get("MEMSCOPE_TEST_APP_SERVER"):
        isolated = investigation_bridge(probe, finding)
        assert isolated["finding"] == {
            "id": finding["id"],
            "revision": finding["revision"],
        }
        assert isolated["read"]["text"] == claim
        assert isolated["repeat"] == {
            "status": "already_read",
            "citations": [2],
        }
        assert isolated["review"] == {
            "status": "already_read",
            "citations": [1],
        }
        assert isolated["date"]["text"] == "2026-05-10"
        assert request(proposal, token=READ_TOKEN) is None
        print(
            "App Server bridge verified preloaded evidence, three tools, and citation denial."
        )
    with investigation(finding) as peer:
        tools = peer.send("tools/list", {})["result"]["tools"]
        assert {tool["name"] for tool in tools} == {
            "investigation_context",
            "read_linked_evidence",
            "read_published_result",
            "submit_hypothesis",
        }
        peer.call(
            "investigation_context",
            {"finding": "ungranted"},
            error="invalid_parameters",
        )
        ctx = peer.call("investigation_context")
        assert not ctx["initial_evidence"] and not ctx["comparisons"]
        published = ctx["review"]
        assert published["text"].startswith(reason + "\nSource excerpt: ")
        assert "\nStored memory excerpt: " in published["text"]
        peer.call("investigation_context", error="conflict")
        question = {"question": "Was the action confirmed by the user?"}
        link = question | {"kind": "stored_memory"}
        peer.call(
            "read_linked_evidence",
            link | {"event_id": "sibling"},
            error="invalid_parameters",
        )
        memory = peer.call("read_linked_evidence", link)["passage"]
        assert memory["text"] == claim
        assert peer.call("read_linked_evidence", link)["passage"] == {
            "status": "already_read",
            "citations": [memory["citation"]],
        }
        candidate = {
            "hypothesis": "The extraction treated a denial as a booking.",
            "prediction": "The booking claim disappears. The stated travel preference remains.",
            "affected_task": "What is my current booking status?",
            "normal_task": "What are my travel preferences?",
            "replacement": "The user has not booked anything.",
            "citations": [memory["citation"]],
        }
        submit = "submit_hypothesis"
        peer.call(submit, candidate, error="invalid_evidence_request")
        peer.call(
            submit,
            candidate | {"citations": [99]},
            error="invalid_evidence_request",
        )
        peer.call(
            submit, candidate | {"execute": True}, error="invalid_parameters"
        )
        original = peer.call(
            "read_linked_evidence", question | {"kind": "source_message"}
        )["passage"]
        assert original["text"].strip() == source
        for passage in (memory, original):
            assert set(passage) == {
                "citation",
                "status",
                "text",
                "earlier",
                "later",
            }
        current = peer.call(
            "read_linked_evidence", question | {"kind": "model_use"}
        )
        assert current["passage"] == {"status": "unavailable"}
        date = peer.call(
            "read_linked_evidence",
            {
                "question": "What date did the extractor receive?",
                "kind": "extraction_date",
            },
        )["passage"]
        assert date["text"] == "2026-05-10"
        direct_input = peer.call(
            "read_linked_evidence",
            question | {"kind": "extraction_conversation"},
        )["passage"]
        assert source in direct_input["text"]
        assert original["text"] != direct_input["text"]
        assert "I like trains." not in direct_input["text"]
        recent = peer.call(
            "read_linked_evidence",
            {
                "question": "What earlier message did it see?",
                "kind": "extraction_recent_messages",
            },
        )["passage"]
        assert (
            "I like trains." in recent["text"] and source not in recent["text"]
        )
        review = peer.call(
            "read_published_result", question | {"result": {"kind": "review"}}
        )
        assert review["passage"] == {
            "status": "already_read",
            "citations": [published["citation"]],
        }
        refs = [memory["citation"], original["citation"], date["citation"]]
        candidate["citations"] = refs
        peer.call(
            submit,
            candidate | {"citations": refs + refs},
            error="invalid_evidence_request",
        )
        for invalid in (" ", candidate["affected_task"], "x" * 1025):
            peer.call(
                submit,
                candidate | {"normal_task": invalid},
                error="invalid_evidence_request",
            )
        assert peer.call(submit, candidate) == {"status": "recorded"}
        assert peer.call(submit, candidate) == {"status": "already_recorded"}
        peer.call(
            submit, candidate | {"normal_task": "new request"}, error="conflict"
        )
        saved = request(proposal, token=READ_TOKEN)
        assert request(path, token=READ_TOKEN)["finding"]["investigation"] == {
            "stage": "patch_proposed"
        }
        for location, passage, field in zip(
            saved["citations"],
            (memory, original, date),
            ("stored_memory", "source_message", "extraction_date"),
            strict=True,
        ):
            assert location["origin"]["field"] == field
            assert location["origin"]["event"]["event_id"]
            assert location["start"] == 0
            assert location["end"] == len(passage["text"].encode())
        assert saved["citations"][1]["origin"]["slot"] == 4
        assert saved["citations"][2]["origin"]["slot"] == 5
        assert (
            saved["citations"][2]["origin"]["event"]
            == saved["citations"][1]["origin"]["event"]
        )
        for field in ("affected_task", "normal_task", "replacement"):
            assert saved[field] == candidate[field]
        assert (
            request(path, token=READ_TOKEN)["finding"]["check_id"]
            == finding["check_id"]
        )
        for _ in range(review["reads_left"]):
            assert (
                peer.call("read_linked_evidence", link)["passage"]["status"]
                == "already_read"
            )
        peer.call("read_linked_evidence", link, error="content_budget_exceeded")
    return proposal


def inspect_comparison(finding: WireObject, report: WireObject) -> None:
    """A summary admits both verdicts but no private task text or repair state."""
    path = f"findings/{finding['id']}/{finding['revision']}"
    request(path + "/investigation", token=READ_TOKEN, body={})
    with investigation(finding) as peer:
        revision = report["reference"]["revision"]
        context = peer.call("investigation_context")
        assert context["comparisons"] == [
            {"revision": revision, "includes_text": False}
        ]
        query = {"kind": "comparison", "revision": revision, "part": "outcome"}
        question = {
            "question": "Did the original task fail only in the control?"
        }
        tool = "read_published_result"
        peer.call(
            tool,
            question | {"result": query | {"revision": "0"}},
            error="not_found",
        )
        summary = peer.call(tool, question | {"result": query})["passage"]
        assert (
            report["outcome"] in summary["text"]
            and "capture_gaps" in summary["text"]
        )
        assert (
            "approval" not in summary["text"]
            and "check_id" not in summary["text"]
        )
        missing = peer.call(
            tool, question | {"result": query | {"part": "original_answer"}}
        )
        assert missing["passage"] == {"status": "unavailable"}
        assert peer.call(
            "submit_hypothesis",
            {
                "hypothesis": "Missing capture evidence may obscure the measured difference.",
                "prediction": "The recorded gap should resolve with complete capture.",
                "affected_task": "Where will I collect my order?",
                "normal_task": "When is my order due?",
                "citations": [summary["citation"]],
            },
        ) == {"status": "recorded"}
    assert request(path + "/proposal", token=READ_TOKEN)
