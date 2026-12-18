"""Guide a local operator from an empty Workbench through one verified edit."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp

from httpx import HTTPError

from benchmarks.inputs.json_fields import record, text
from benchmarks.repair import SCENARIOS
from benchmarks.runner.image import ROOT
from benchmarks.walkthrough.analyst import offer_investigation
from benchmarks.walkthrough.review import (
    Stopped,
    choose_case,
    confirm,
    selected_check,
    task_reviews,
)
from benchmarks.walkthrough.runtime import (
    CLI,
    Deployment,
    Journal,
    process,
    read,
)


def _run(
    owner: Journal,
    name: str,
    args: list[str],
    *,
    grants: dict[str, str] | None = None,
    review: tuple[Path, ...] = (),
) -> None:
    """Use the existing local owner commands and their bounded JSONL review input."""
    log = owner.directory / f"{name}.log"
    with process(
        owner.directory, name, args, {**owner.environment(), **(grants or {})}
    ) as child:
        if review:
            # All observations are collected before a single review is disclosed.
            deadline = time.monotonic() + 900
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Could not collect all observations. Inspect {log}"
                    )
                if all(path.exists() for path in review):
                    try:
                        for path in review:
                            read(path)
                    except json.JSONDecodeError:
                        pass
                    else:
                        break
                time.sleep(0.25)
            if child.poll() is None:
                decisions = task_reviews(
                    list(review), publish=name == "compare"
                )
                assert child.stdin is not None
                for decision in decisions:
                    child.stdin.write(json.dumps(decision).encode() + b"\n")
                child.stdin.close()
        if child.wait(timeout=1000):
            if review and all(path.exists() for path in review):
                raise Stopped(
                    f"The required outcome was not verified. No further action. Inspect {log}"
                )
            raise RuntimeError(f"Could not complete {name}. Inspect {log}")


def _reports(folder: Path) -> tuple[Path, ...]:
    return tuple(
        folder / f"{slot}-check.json"
        for slot in ("state", "behavior", "regression")
    )


def _compare(
    deployment: Deployment, origin: Journal, root: Path, scenario: str
) -> None:
    case = read(root / "case.json")
    offer_investigation(origin, root, case)
    print(
        "\n4   The finding is visible before the assistant receives its first question.\n"
        "    Close the review. Open the finding on Overview and compare the highlighted words.\n\n"
        f"    Stored   {case['seeded_memory']}\n    Proposed {case['source']}\n\n"
        f"    Risk     {case['question']}\n    Control  {case['normal_question']}\n"
    )
    confirm(
        "Test this single edit and both questions on independent copies",
        "compare",
    )
    print(
        "Restoring Mem0 and testing two questions on each copy. This can take a few minutes."
    )
    _run(
        deployment.journal("edit"),
        "edit",
        [
            sys.executable,
            "-m",
            "benchmarks.repair.scenario",
            "treatment",
            scenario,
            str(root),
        ],
    )
    left, right = deployment.journal("original"), deployment.journal("changed")
    registration = left.directory / "restored-capture.json"
    shutil.copyfile(right.capture, registration)
    deployment.resources.callback(registration.unlink, missing_ok=True)
    pair = root / "pair"
    _run(
        left,
        "compare",
        [
            sys.executable,
            "-m",
            "benchmarks.repair.comparison",
            "8080",
            str(root / "plan.json"),
            str(pair),
        ],
        grants={
            "MEMSCOPE_EVALUATION_DATABASE": left.database,
            "MEMSCOPE_RESTORED_DATABASE": right.database,
            "MEMSCOPE_RESTORED_URL": right.url,
            "MEMSCOPE_RESTORED_READ_TOKEN": right.read_token,
            "MEMSCOPE_FINDING_DATABASE_URL": origin.database,
        },
        review=(*_reports(pair / "control"), *_reports(pair / "treatment")),
    )


def _repair(deployment: Deployment, origin: Journal, root: Path) -> None:
    pair, target = root / "pair", root / "target"
    publication = read(pair / "publication.json")
    reference = record(publication["reference"])
    label = "Operations desk · stopped copy"
    run = [sys.executable, "-m", "benchmarks.repair.application"]
    files = [str(root / "plan.json"), str(pair), str(target)]
    print(
        "\n5   Open View comparison from the finding.\n"
        "    Compare the edit, the affected decision and the unchanged answer.\n"
        "    The original memory stays intact. Only a new stopped copy is eligible."
    )
    confirm(f"Prepare and register {label}")
    _run(origin, "prepare", [*run, "prepare", *files, "--label", label])
    entry = target / "registration.json"
    _run(
        origin, "register", [str(CLI), "repair", "register-target", str(entry)]
    )
    confirm(
        f"Authorize this exact edit once for {label} (valid for 10 minutes)",
        "approve",
    )
    _run(
        origin,
        "approve",
        [
            str(CLI),
            "repair",
            "approve",
            text(reference["id"]),
            text(reference["revision"]),
            text(read(entry)["target_id"]),
            "--expires-at",
            str(int(time.time()) + 600),
        ],
    )
    print("\n6   Approval is recorded. The instance has not changed.")
    confirm("Apply once to the stopped copy and retest both questions", "apply")
    fresh = deployment.journal("recheck")
    grants = {
        "DATABASE_URL": origin.database,
        "MEMSCOPE_RECHECK_DATABASE_URL": fresh.database,
    }
    _run(fresh, "apply", [*run, "apply", *files], grants=grants)
    print(
        "The write committed. Replaying both tasks from the actual post-write state."
    )
    _run(
        fresh,
        "recheck",
        [*run, "recheck", *files],
        grants=grants,
        review=_reports(target / "fresh"),
    )
    if read(target / "recheck.json")["state"] != "verified":
        raise Stopped("The applied edit could not be verified.")
    print(
        "\n7   Repair verified. Review the fresh evidence in the comparison.\n"
        "    The finding preserves the original write and its source."
    )
    confirm("Close the Workbench and remove the disposable services")


def _walk(deployment: Deployment) -> None:
    origin = deployment.start()
    root = deployment.directory / "case"
    print(
        "\n1   Open the empty Workbench\n"
        f"    {origin.url}/setup\n    Workbench access token   {origin.read_token}\n\n"
        "    This exercise controls the extractor reply. The memory, assistant\n"
        "    and repair run locally. No real transaction occurs. Type q to stop."
    )
    confirm("After signing in, connect the Python SDK")
    origin.connect()
    approval = selected_check(origin)
    scenario = choose_case()
    case = read(SCENARIOS[scenario])
    print(
        "\nYour check is active. Go to Overview and watch the empty inbox.\n"
        f"\nOperator   {case['source']}\n"
    )
    confirm("Record this statement and inspect the resulting memory")
    print(
        "\n3   Review the memory before asking a question\n"
        "    Wait for Checks · 1 awaiting review on Overview. Open it → Review evidence.\n"
        "    Decide whether the stored memory preserves the operator’s instruction.\n"
        "    If it changed, select both excerpts and publish your reason to compare copies.\n"
        "    The next step waits for your decision in the browser. Ctrl-C stops here."
    )
    _run(
        origin,
        "observe",
        [
            sys.executable,
            "-m",
            "benchmarks.repair.scenario",
            "origin",
            scenario,
            str(root),
            "--workbench-approval",
            str(approval),
        ],
    )
    if not (root / "finding.json").is_file():
        receipt = root / "source-review.json"
        outcome = record(read(receipt)["result"])["outcome"]
        print(
            f"Decision recorded as {outcome}. A current public finding with supporting excerpts "
            "is required for comparison. No edit was made."
        )
        confirm("Inspect the decision, then close the Workbench")
        raise Stopped("Stopped before comparison.")
    _compare(deployment, origin, root, scenario)
    _repair(deployment, origin, root)


def main() -> int:
    """Keep local evidence private and clean up the disposable deployment on exit."""
    os.umask(0o077)
    results = ROOT / "benchmarks/results"
    results.mkdir(exist_ok=True)
    directory = Path(mkdtemp(prefix="walkthrough-", dir=results))
    print(f"Local evidence   {directory}\nChecking the pinned local models…")
    for closing in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(closing, signal.default_int_handler)
    try:
        with ExitStack() as resources:
            _walk(Deployment(directory, resources))
    except (EOFError, KeyboardInterrupt, Stopped) as stop:
        print(f"\n{stop or 'Stopped.'}")
        return 1
    except (
        OSError,
        ValueError,
        HTTPError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        print(f"\n{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
