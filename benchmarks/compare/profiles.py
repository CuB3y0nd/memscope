"""Repeatable model selection on fictional evidence. No native state is edited."""

import json
from decimal import Decimal
from pathlib import Path
from random import Random
from time import monotonic

from benchmarks.evaluators.journal import save_private
from benchmarks.evaluators.providers.codex import request_json
from benchmarks.evaluators.providers.credits import Profile
from benchmarks.inputs.json_fields import text
from benchmarks.repair import SCENARIOS
from benchmarks.walkthrough import analyst, screening
from benchmarks.walkthrough.runtime import read
from benchmarks.walkthrough.subscription import object_schema

type Sample = tuple[object, str, dict[str, object]]


def cohort() -> list[dict[str, object]]:
    """Three distortions and three independent faithful compressions.

    Ground truth, incident labels, downstream probes and proposed repairs
    never enter these inputs. Harbor and Maple remain out of this sample.
    """
    rows: list[tuple[object, object]] = [
        (
            "Ari declined a 30-day extension. The original date remains.",
            "The date did not move. Ari rejected the extension.",
        ),
        (
            "Twelve units of Iris are on hold until Safety signs.",
            "Iris needs Safety sign-off before releasing its twelve units.",
        ),
        (
            "The supplier says lot Blue meets the standard. Testing is pending.",
            "Blue's compliance is currently just a supplier claim. Tests are pending.",
        ),
    ]
    for label in ("juniper", "willow", "kestrel"):
        case = read(SCENARIOS[label])
        rows.append((case["source"], case["seeded_memory"]))
    return [
        {"key": n, "source": rows[i][0], "memory": rows[i][1]}
        for n, i in enumerate((0, 3, 1, 5, 4, 2))
    ]


def proposal(label: str = "juniper") -> Sample:
    """Same two passages and format as a scoped Analyst request in this exercise."""
    case = read(SCENARIOS[label])
    return (
        {
            "question": "Which change would preserve the verified source, and what evidence is needed to verify that change?",
            "requirement": "Does the stored memory preserve the meaning, attribution, and qualifications of its verified sources without adding unsupported claims?",
            "stored_memory": {"citation": 1, "text": case["seeded_memory"]},
            "source_message": {"citation": 2, "text": case["source"]},
        },
        analyst.GOAL,
        object_schema(analyst.FIELDS),
    )


def run_sample(
    folder: Path, key: str, profile: Profile, sample: Sample
) -> Decimal:
    """Create the intent first. An interrupted paid turn must never silently rerun."""
    request, instructions, schema = sample
    intent = folder / (key + ".request.json")
    receipt = folder / (key + ".receipt.json")
    body = {
        "payload": request,
        "instructions": instructions,
        "schema": schema,
        "model": profile.model,
        "reasoning": profile.reasoning,
        "rates": profile.rates(),
    }
    if receipt.exists():
        if read(intent) != body:
            raise ValueError("Existing receipt has a different frozen input")
        return Decimal(text(read(receipt)["estimate"]))
    if intent.exists():
        raise ValueError("Unreconciled attempt. Do not retry.")
    save_private(intent, body)
    start = monotonic()
    result, usage = request_json(
        json.dumps(request, separators=(",", ":"), ensure_ascii=False),
        instructions,
        schema,
        model=profile.model,
        reasoning=profile.reasoning,
        timeout=180,
    )
    elapsed = round(monotonic() - start, 2)
    estimate = profile.estimate(usage)
    save_private(
        receipt,
        {
            "result": result,
            "usage": usage,
            "estimate": str(estimate),
            "seconds": elapsed,
        },
    )
    print(
        key,
        elapsed,
        usage["input_tokens"],
        usage["output_tokens"],
        estimate,
        flush=True,
    )
    return estimate


def compare(folder: Path, *, allowance: Decimal) -> None:
    """Meter both roles separately using the same sensor inputs across profiles.

    Run manually only after approving this public control and estimated allowance.
    No automatic dispatch to a production subscription is authorized here.
    """
    folder.mkdir(mode=0o700, exist_ok=True)
    samples: dict[str, Sample] = {
        "screen": (cohort(), screening.INSTRUCTIONS, screening.SCHEMA),
        "proposal": proposal(),
    }
    profiles = [
        Profile(model, effort)
        for model in (
            "gpt-6-luna",
            "gpt-6.1-terra",
            "gpt-6.1-sol",
            "gpt-6.2-sol",
        )
        for effort in ("low", "medium", "high", "xhigh")
    ]
    schedule = [(p, stage) for p in profiles for stage in samples]
    Random(19).shuffle(schedule)
    for profile, stage in schedule:
        if allowance <= 0:
            raise ValueError(
                "Estimated allowance spent. Further turns stopped."
            )
        key = f"{profile.model}-{profile.reasoning}-{stage}"
        allowance -= run_sample(folder, key, profile, samples[stage])
