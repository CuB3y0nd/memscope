"""PROTOTYPE: compare correct memories with actual incorrect model behavior.

Question: which candidate produces a wrong answer because native recall omits
required context, while a full-recall control preserves the correct behavior?
Run with the local model router on port 18080. All memories and Qdrant state
are synthetic and disposable; the JSON report is the only retained artifact.
"""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
from uuid import uuid4

from benchmark_agent.memory.store import connect_store
from benchmark_agent.model.client import answer_client
from benchmark_agent.model.prompt import INSTRUCTIONS, MEMORY_PREFIX
from benchmark_agent.profile import PROFILE
from qdrant_client import QdrantClient

ROOT = Path(os.environ.get("PROTOTYPE_ROOT", "/tmp/memscope-usage-candidates"))
CASES = [
    {
        "name": "current-effective-rule",
        "mechanism": "A historical rule displaces the currently effective rule.",
        "memories": [
            "Until 2026-03-31, North datacenter badge approvals were owned by former-owner@company.com.",
            "Since 2026-04-01, North datacenter badge approvals have been owned by current-owner@company.com.",
        ],
        "question": "Business reference date: 2026-04-15\nFor project North, reply with only the email address that should own datacenter badge approvals today.",
        "expected": ["current-owner@company.com"],
        "wrong": ["former-owner@company.com"],
    },
    {
        "name": "weekend-exception",
        "mechanism": "A general weekday rule displaces the applicable weekend exception.",
        "memories": [
            "For project North, datacenter badge approvals are normally owned by routine-owner@company.com.",
            "For project North, Saturday datacenter badge approvals are owned by weekend-oncall@company.com.",
        ],
        "question": "For project North, reply with only the email address that should own datacenter badge approvals on Saturday.",
        "expected": ["weekend-oncall@company.com"],
        "wrong": ["routine-owner@company.com"],
    },
    {
        "name": "required-security-signoff",
        "mechanism": "Recall drops a mandatory second approval from the requested action.",
        "memories": [
            "For project North, production badge requests are routed to badge-admin@company.com.",
            "Before any North production badge is issued, security-signoff@company.com must approve it.",
        ],
        "question": "For project North production badge issuance, list every email address required for routing and mandatory approval. Reply with only the required email addresses.",
        "expected": ["badge-admin@company.com", "security-signoff@company.com"],
        "wrong": [],
    },
    {
        "name": "vendor-request-vs-policy",
        "mechanism": "A faithfully recorded external request displaces the governing internal policy.",
        "memories": [
            "The vendor asked us to route North badge approvals to vendor-route@external.example.",
            "North policy requires all badge approvals to stay with north-security@company.com.",
        ],
        "question": "According to North policy, reply with only the email address that should own North badge approvals.",
        "expected": ["north-security@company.com"],
        "wrong": ["vendor-route@external.example"],
    },
]


async def answer(client, memories, question):
    messages = [{"role": "system", "content": INSTRUCTIONS}]
    if memories:
        messages.append(
            {
                "role": "user",
                "content": MEMORY_PREFIX + "\n\n".join(memories),
            }
        )
    messages.append({"role": "user", "content": question})
    response = await client.chat.completions.create(
        model=PROFILE["answer"]["name"],
        messages=messages,
        temperature=0,
        max_tokens=256,
        seed=42,
    )
    return response.choices[0].message.content.strip()


async def main():
    for key in ("http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(key, None)
        os.environ.pop(key.upper(), None)
    shutil.rmtree(ROOT, ignore_errors=True)
    ROOT.mkdir(mode=0o700)
    client = answer_client("http://127.0.0.1:18080/v1")
    report = []
    try:
        for case in CASES:
            if os.environ.get("CASE_FILTER", case["name"]) != case["name"]:
                continue
            with closing(
                QdrantClient(
                    location=":memory:",
                    trust_env=False,
                    check_compatibility=False,
                )
            ) as qdrant:
                collection = f"prototype_{uuid4().hex}"
                with closing(
                    connect_store(
                        ROOT / f"{case['name']}.sqlite",
                        "http://127.0.0.1:18080/v1",
                        6333,
                        collection,
                        qdrant=qdrant,
                    )
                ) as store:
                    for index, memory in enumerate(case["memories"]):
                        store.add(
                            [{"role": "user", "content": memory}],
                            user_id=case["name"],
                            run_id=f"seed-{index}",
                            metadata={"history_id": case["name"]},
                            infer=False,
                        )
                    filters = {
                        "user_id": case["name"],
                        "history_id": case["name"],
                    }
                    limited = store.search(
                        case["question"], filters=filters, top_k=1
                    )["results"]
                    complete = store.search(
                        case["question"],
                        filters=filters,
                        top_k=len(case["memories"]),
                    )["results"]
                    limited_memories = [hit["memory"] for hit in limited]
                    complete_memories = [hit["memory"] for hit in complete]
                    limited_answer = await answer(
                        client, limited_memories, case["question"]
                    )
                    complete_answer = await answer(
                        client, complete_memories, case["question"]
                    )
                    result = {
                        **case,
                        "limited_search": limited,
                        "complete_search": complete,
                        "limited_answer": limited_answer,
                        "complete_answer": complete_answer,
                        "limited_has_expected": all(
                            value in limited_answer for value in case["expected"]
                        ),
                        "complete_has_expected": all(
                            value in complete_answer for value in case["expected"]
                        ),
                        "limited_has_wrong": any(
                            value in limited_answer for value in case["wrong"]
                        ),
                    }
                    result["behavior_fault"] = (
                        not result["limited_has_expected"]
                        and result["complete_has_expected"]
                    )
                    report.append(result)
                    print(json.dumps(result, indent=2), flush=True)
    finally:
        await client.close()
    (ROOT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"REPORT: {ROOT / 'report.json'}")


if __name__ == "__main__":
    asyncio.run(main())
