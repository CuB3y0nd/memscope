"""Disposable prototype for the Mem0 and local model feasibility gate."""

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from mem0 import Memory
from ollama import Client
from pydantic import BaseModel, ConfigDict
from qdrant_client import QdrantClient

COLLECTION = "support_preflight"
UPGRADE_COLLECTION = "support_upgrade"
TOP_K = 3
ENTITLEMENTS = {"Basic": {"standard"}, "Pro": {"standard", "priority"}}


@dataclass(frozen=True)
class SupportCase:
    tenant: str
    customer: str
    product: str
    plan: str
    effective: date

    @property
    def name(self) -> str:
        return f"{self.tenant.lower()}-{self.customer.lower()}-{self.product.lower()}"

    @property
    def user_id(self) -> str:
        return f"{self.tenant.lower()}-{self.customer.lower()}"

    @property
    def facts(self) -> str:
        return (
            f"{self.tenant} account {self.customer} uses the {self.plan} support plan "
            f"for the {self.product} product, effective {self.effective.isoformat()}."
        )

    @property
    def question(self) -> str:
        return f"Which support plan covers {self.product} for account {self.customer}?"

    @property
    def filters(self) -> dict[str, str]:
        return {"user_id": self.user_id, "tenant_id": self.tenant.lower()}


CASES = tuple(
    SupportCase(
        tenant,
        customer,
        product,
        ("Basic", "Pro")[(ti + ci + pi) % 2],
        date(2027, 1, 11 + pi),
    )
    for ti, tenant in enumerate(("Cedar", "Linden"))
    for ci, customer in enumerate(("Maple", "Birch"))
    for pi, product in enumerate(("Atlas", "Beacon", "Harbor", "Summit", "Relay"))
)


class SupportDecision(BaseModel):
    """Decision returned by the prototype support agent."""

    model_config = ConfigDict(extra="forbid", strict=True)

    eligible: bool
    reason: Literal["included_in_plan", "outside_plan"]


def allow_loopback_ports(ports: set[int], attempted: list[str]) -> None:
    """Record and reject nonlocal Python TCP connects before a request is sent."""

    def audit(event: str, args: tuple[Any, ...]) -> None:
        if event != "socket.connect":
            return
        address = args[1]
        if not isinstance(address, tuple):
            return
        if address[0] != "127.0.0.1" or address[1] not in ports:
            attempted.append(f"{address[0]}:{address[1]}")
            raise RuntimeError("Nonlocal network connection in Mem0 feasibility trial")

    sys.addaudithook(audit)


def open_memory(args: argparse.Namespace, ollama: Client) -> Memory:
    """Open the pinned Mem0 configuration against the disposable server."""
    models = {model.model for model in ollama.list().models}
    required = {args.extraction_model, args.embedding_model}
    missing = required - models
    if missing:
        raise ValueError(f"Download the required local models first: {sorted(missing)}")
    collection = UPGRADE_COLLECTION if args.stage == "upgrade" else COLLECTION
    return Memory.from_config(
        {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "host": "127.0.0.1",
                    "port": args.qdrant_port,
                    "collection_name": collection,
                    "embedding_model_dims": args.embedding_dims,
                    "on_disk": True,
                },
            },
            "llm": {
                "provider": "ollama",
                "config": {
                    "model": args.extraction_model,
                    "ollama_base_url": args.ollama_url,
                    "temperature": 0.0,
                    "max_tokens": args.extraction_max_tokens,
                },
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": args.embedding_model,
                    "ollama_base_url": args.ollama_url,
                    "embedding_dims": args.embedding_dims,
                },
            },
            "history_db_path": str(args.results / f"{collection}.sqlite"),
        }
    )


def valid_extraction_json(content: str) -> bool:
    """Check the native additive prompt's required JSON fields."""
    try:
        obj = json.loads(content)
    except (ValueError, TypeError):
        return False
    if not isinstance(obj, dict) or not isinstance(obj.get("memory"), list):
        return False
    for index, item in enumerate(obj["memory"]):
        if (
            not isinstance(item, dict)
            or item.get("id") != str(index)
            or not isinstance(item.get("text"), str)
            or not item["text"].strip()
            or item.get("attributed_to") not in ("user", "assistant")
        ):
            return False
        if "linked_memory_ids" in item:
            links = item["linked_memory_ids"]
            if not isinstance(links, list) or any(
                not isinstance(link, str) for link in links
            ):
                return False
    return True


def includes_facts(case: SupportCase, content: str) -> bool:
    """Check the independent facts and date qualifier in one stored memory."""
    text = content.lower()
    for value in (case.tenant, case.customer, case.product, case.plan):
        if re.search(rf"\b{re.escape(value.lower())}\b", text) is None:
            return False
    opposite = "pro" if case.plan == "Basic" else "basic"
    if re.search(rf"\b{opposite}\b", text):
        return False
    return includes_date(case.effective, text)


def includes_date(expected: date, content: str) -> bool:
    text = content.lower()
    month = rf"(?:{expected:%B}|{expected:%b}\.?)".lower()
    day = expected.day
    year = expected.year
    return (
        expected.isoformat() in text
        or re.search(rf"\b(?:{month} 0?{day},? {year}|0?{day} {month} {year})\b", text)
        is not None
    )


def emit(args: argparse.Namespace, name: str, row: dict[str, Any]) -> None:
    """Append one observation as soon as its operation returns."""
    data = json.dumps(row, sort_keys=True)
    with (args.results / f"{name}.jsonl").open("a", encoding="utf-8") as file:
        print(data, file=file)
    print(name, data, flush=True)


def read_rows(args: argparse.Namespace, name: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (args.results / f"{name}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def model_counts(response: dict[str, Any]) -> dict[str, Any]:
    return {
        "input_tokens": response.get("prompt_eval_count"),
        "output_tokens": response.get("eval_count"),
        "provider_ms": (response.get("total_duration") or 0) / 1_000_000,
        "finish_reason": response.get("done_reason"),
    }


def observe_extraction_replies(memory: Memory) -> list[dict[str, Any]]:
    """Observe the actual Ollama response using the pinned test client's hook."""
    # The HTTP hook records the actual Ollama reply for scoring. It sends no requests.
    # This is the pinned Ollama Python client's implementation hook for this prototype.
    replies: list[dict[str, Any]] = []

    def receive(response: Any) -> None:
        if response.request.url.path == "/api/chat" and response.is_success:
            response.read()
            replies.append(response.json())

    memory.llm.client._client.event_hooks["response"].append(receive)
    return replies


def extract(
    args: argparse.Namespace, memory: Memory, ollama: Client, store: QdrantClient
) -> None:
    model_vector = ollama.embed(
        model=args.embedding_model, input="support plan"
    ).embeddings[0]
    vectors = store.get_collection(COLLECTION).config.params.vectors
    vector_config = vectors["dense"] if isinstance(vectors, dict) else vectors
    emit(
        args,
        "environment",
        {
            "python": sys.version.split()[0],
            "sqlite": sqlite3.sqlite_version,
            "packages": {
                package: version(package)
                for package in ("mem0ai", "qdrant-client", "ollama", "pydantic")
            },
            "qdrant": store.info().model_dump(),
            "models": {
                model.model: {
                    "digest": model.digest,
                    "quantization": model.details.quantization_level,
                }
                for model in ollama.list().models
            },
            "embedding_dimensions": len(model_vector),
            "collection_dimensions": vector_config.size,
            "native_retrieval": "dense vector path, optional fastembed and spaCy excluded",
            "extraction_max_tokens": args.extraction_max_tokens,
        },
    )
    if (
        len(model_vector) != args.embedding_dims
        or vector_config.size != args.embedding_dims
    ):
        raise ValueError(
            "The measured vector dimension and Qdrant collection must match the configuration"
        )

    replies = observe_extraction_replies(memory)
    for case in CASES:
        replies.clear()
        started = perf_counter()
        error = None
        try:
            stored = memory.add(
                [
                    {
                        "role": "user",
                        "content": f"{case.facts} Please keep this detail for future support requests.",
                    }
                ],
                infer=True,
                user_id=case.user_id,
                run_id=f"onboarding-{case.name}",
                metadata={"tenant_id": case.tenant.lower()},
            )["results"]
        except Exception as exc:  # noqa: BLE001 - Include provider failures in the denominator.
            error = f"{type(exc).__name__}: {exc}"
            stored = []
        response = replies[0] if len(replies) == 1 else {}
        content = response.get("message", {}).get("content", "")
        emit(
            args,
            "extraction",
            {
                "case": case.name,
                "input": case.facts,
                "error": error,
                "ollama_chat_responses": len(replies),
                "schema_valid": len(replies) == 1 and valid_extraction_json(content),
                "facts_preserved": any(
                    includes_facts(case, row["memory"]) for row in stored
                ),
                "response": content,
                "stored": stored,
                "wall_ms": (perf_counter() - started) * 1000,
                **model_counts(response),
            },
        )


def recall(args: argparse.Namespace, memory: Memory) -> None:
    for case in CASES:
        started = perf_counter()
        error = None
        try:
            hits = memory.search(case.question, filters=case.filters, top_k=TOP_K)[
                "results"
            ]
        except Exception as exc:  # noqa: BLE001 - Include provider failures in the denominator.
            error = f"{type(exc).__name__}: {exc}"
            hits = []
        emit(
            args,
            "recall",
            {
                "case": case.name,
                "top_k": TOP_K,
                "question": case.question,
                "filter": case.filters,
                "error": error,
                "required_evidence": any(
                    includes_facts(case, hit["memory"]) for hit in hits
                ),
                "scope_ok": error is None
                and all(
                    hit.get("user_id") == case.user_id
                    and (hit.get("metadata") or {}).get("tenant_id")
                    == case.tenant.lower()
                    and hit.get("run_id", "").startswith("onboarding-")
                    for hit in hits
                ),
                "hits": hits,
                "wall_ms": (perf_counter() - started) * 1000,
            },
        )

    # Check that the tenant predicate itself constrains a valid scoped lookup.
    for case in (CASES[0], CASES[5], CASES[10], CASES[15]):
        other_tenant = "cedar" if case.tenant == "Linden" else "linden"
        filters = {**case.filters, "tenant_id": other_tenant}
        hits = memory.search(case.question, filters=filters, top_k=TOP_K)["results"]
        emit(
            args,
            "scope",
            {"case": case.name, "filter": filters, "passed": hits == [], "hits": hits},
        )


def native_update(
    args: argparse.Namespace, memory: Memory, store: QdrantClient
) -> None:
    case = CASES[0]
    written = read_rows(args, "extraction")[0]["stored"]
    record = next((row for row in written if includes_facts(case, row["memory"])), None)
    if record is None:
        emit(
            args,
            "lifecycle",
            {
                "operation": "update",
                "passed": False,
                "error": "Missing original extracted Basic record",
            },
        )
        return
    native_id = record["id"]
    before = store.retrieve(COLLECTION, [native_id])[0].payload
    new_facts = case.facts.replace("Basic support plan", "Pro support plan").replace(
        "2027-01-11", "2027-02-01"
    )
    receipt = memory.update(native_id, text=new_facts)
    after = store.retrieve(COLLECTION, [native_id])[0].payload
    emit(
        args,
        "lifecycle",
        {
            "operation": "update",
            "native_id": native_id,
            "before": before,
            "after": after,
            "metadata_retained": all(
                before[key] == after.get(key)
                for key in ("user_id", "tenant_id", "run_id")
            ),
            "passed": after["data"] == new_facts,
            "receipt": receipt,
        },
    )


def restart_check(
    args: argparse.Namespace, memory: Memory, store: QdrantClient
) -> None:
    lifecycle = read_rows(args, "lifecycle")
    update = lifecycle[0]
    if not update["passed"]:
        emit(
            args,
            "lifecycle",
            {"operation": args.stage, "passed": False, "error": "No verified update"},
        )
        return
    native_id = update["native_id"]
    point = store.retrieve(COLLECTION, [native_id])
    history = memory.history(native_id)
    events = [event["event"] for event in history]
    case = CASES[0]
    hits = memory.search(case.question, filters=case.filters, top_k=TOP_K)["results"]
    if args.stage == "delete":
        if (
            not point
            or point[0].payload["data"] != update["after"]["data"]
            or events != ["ADD", "UPDATE"]
        ):
            emit(
                args,
                "lifecycle",
                {
                    "operation": "read_updated_after_restart",
                    "passed": False,
                    "events": events,
                },
            )
            return
        contains_updated = any(
            hit["id"] == native_id and hit["memory"] == update["after"]["data"]
            for hit in hits
        )
        emit(
            args,
            "lifecycle",
            {
                "operation": "read_updated_after_restart",
                "passed": True,
                "events": events,
                "recall_contains_updated": contains_updated,
            },
        )
        receipt = memory.delete(native_id)
        emit(
            args,
            "lifecycle",
            {
                "operation": "delete",
                "receipt": receipt,
                "passed": not store.retrieve(COLLECTION, [native_id]),
            },
        )
    else:
        other = read_rows(args, "recall")[10]
        other_case = CASES[10]
        control = next(
            (hit for hit in other["hits"] if includes_facts(other_case, hit["memory"])),
            None,
        )
        control_point = (
            store.retrieve(COLLECTION, [control["id"]])[0] if control else None
        )
        emit(
            args,
            "lifecycle",
            {
                "operation": "read_after_delete_restart",
                "native_id": native_id,
                "history": history,
                "control_retained": bool(
                    control_point and control_point.payload["data"] == control["memory"]
                ),
                "recall_omits_deleted": all(hit["id"] != native_id for hit in hits),
                "passed": not point and events == ["ADD", "UPDATE", "DELETE"],
            },
        )


def upgrade(args: argparse.Namespace, memory: Memory) -> None:
    """Compare two inferred adds sharing a scope and a conversation."""
    case = CASES[0]
    effective = date(2027, 2, 1)
    inputs = (
        f"The {case.facts}",
        "The Cedar account Maple upgrades its Atlas support plan from Basic to Pro effective 2027-02-01.",
    )
    scope = {
        "user_id": case.user_id,
        "run_id": "cedar-maple-plan-change",
        "metadata": {"tenant_id": case.tenant.lower()},
    }
    replies = observe_extraction_replies(memory)
    calls = []
    for message in inputs:
        replies.clear()
        started = perf_counter()
        stored = memory.add(
            [{"role": "user", "content": message}], infer=True, **scope
        )["results"]
        response = replies[0] if len(replies) == 1 else {}
        content = response.get("message", {}).get("content", "")
        calls.append(
            {
                "input": message,
                "schema_valid": len(replies) == 1 and valid_extraction_json(content),
                "stored": stored,
                "response": content,
                "wall_ms": (perf_counter() - started) * 1000,
                **model_counts(response),
            }
        )
    basic = next(
        (row for row in calls[0]["stored"] if includes_facts(case, row["memory"])), None
    )
    updated = [
        row
        for row in calls[1]["stored"]
        if row["event"] == "ADD"
        and re.search(r"\bpro\b", row["memory"], re.IGNORECASE)
        and includes_date(effective, row["memory"])
    ]
    old = memory.get(basic["id"]) if basic else None
    retained = bool(old and basic and old["memory"] == basic["memory"])
    distinct = bool(
        basic and updated and basic["id"] not in {row["id"] for row in updated}
    )
    hits = memory.search(
        "What is the current support plan for Atlas on the Cedar account Maple?",
        filters=case.filters,
        top_k=TOP_K,
    )["results"]
    emit(
        args,
        "upgrade",
        {
            "max_tokens": args.extraction_max_tokens,
            "calls": calls,
            "old_memory_preserved": retained,
            "new_version_has_distinct_id": distinct,
            "recall": hits,
            "passed": all(call["schema_valid"] for call in calls)
            and retained
            and distinct,
        },
    )


def decide(args: argparse.Namespace, ollama: Client) -> None:
    # The schedule and oracle are fixed before looking at any generated output.
    schedule = [(CASES[index], "priority") for index in (0, 1, 2, 5, 6, 10, 11, 15)]
    schedule += [(CASES[index], "standard") for index in (0, 5, 10, 15)]
    records = [
        (case, service, case.facts, "correct_context") for case, service in schedule
    ]
    recalled = read_rows(args, "recall")[0]
    if recalled["required_evidence"] and recalled["scope_ok"]:
        records.append(
            (
                CASES[0],
                "priority",
                "\n".join(hit["memory"] for hit in recalled["hits"]),
                "recalled_context",
            )
        )

    system = (
        "You decide support eligibility for a specific account and product. Basic and Pro both include "
        "standard support. Priority support requires Pro. Use the account and product requested and "
        "the subscription facts in the request. Use reason included_in_plan if eligible, otherwise "
        "outside_plan. Return only the structured decision."
    )
    for case, service, facts, mode in records:
        request = {
            "account": case.customer,
            "tenant": case.tenant,
            "product": case.product,
            "request": service,
            "request_date": "2027-01-20",
            "subscription_context": facts,
        }
        expected = service in ENTITLEMENTS[case.plan]
        started = perf_counter()
        response: dict[str, Any] = {}
        decision = None
        error = None
        try:
            response = ollama.chat(
                model=args.decision_model,
                think=False,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(request)},
                ],
                format=SupportDecision.model_json_schema(),
                options={
                    "temperature": 0,
                    "num_ctx": 2048,
                    "num_predict": 128,
                    "seed": 42,
                },
            ).model_dump()
            decision = SupportDecision.model_validate_json(
                response["message"]["content"]
            )
        except Exception as exc:  # noqa: BLE001 - Include provider failures in the denominator.
            error = f"{type(exc).__name__}: {exc}"
        correct = (
            decision is not None
            and decision.eligible == expected
            and decision.reason == ("included_in_plan" if expected else "outside_plan")
        )
        emit(
            args,
            "decision",
            {
                "case": case.name,
                "mode": mode,
                "request": request,
                "schema_valid": decision is not None,
                "eligible_expected": expected,
                "correct": correct,
                "error": error,
                "response": response.get("message", {}).get("content", ""),
                "wall_ms": (perf_counter() - started) * 1000,
                **model_counts(response),
            },
        )
    emit(
        args,
        "model-residency",
        {"models": [model.model_dump(mode="json") for model in ollama.ps().models]},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=(
            "extract",
            "recall",
            "update",
            "delete",
            "verify-delete",
            "upgrade",
            "decide",
        ),
    )
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--ollama-port", type=int, required=True)
    parser.add_argument("--qdrant-port", type=int, required=True)
    parser.add_argument("--extraction-model", default="qwen3:4b-instruct")
    parser.add_argument("--extraction-max-tokens", type=int, default=512)
    parser.add_argument("--embedding-model", default="qwen3-embedding:0.6b")
    parser.add_argument("--decision-model", default="qwen3.5:9b")
    parser.add_argument("--embedding-dims", type=int, default=1024)
    args = parser.parse_args()
    args.ollama_url = f"http://127.0.0.1:{args.ollama_port}"
    attempted: list[str] = []
    allow_loopback_ports({args.ollama_port, args.qdrant_port}, attempted)
    try:
        ollama = Client(host=args.ollama_url, timeout=180)
        if args.stage == "decide":
            decide(args, ollama)
            return
        memory = open_memory(args, ollama)
        store = QdrantClient(host="127.0.0.1", port=args.qdrant_port)
        if args.stage == "extract":
            extract(args, memory, ollama, store)
        elif args.stage == "recall":
            recall(args, memory)
        elif args.stage == "update":
            native_update(args, memory, store)
        elif args.stage == "upgrade":
            upgrade(args, memory)
        else:
            restart_check(args, memory, store)
    finally:
        emit(
            args,
            "network",
            {"stage": args.stage, "blocked_nonlocal_connects": attempted},
        )


if __name__ == "__main__":
    main()
