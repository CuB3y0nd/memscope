"""Measure alternative investigation paths on an offline llama.cpp socket."""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

import httpx2 as httpx
from agents.tracing.provider import DefaultTraceProvider
from agents.tracing.setup import set_trace_provider
from openai import AsyncOpenAI

from benchmarks.compare.review import Pair, Study, investigate


async def study(
    socket: Path,
    inputs: list[Path],
    output: Path,
    method: Study,
) -> None:
    """Alternate the method order by case. Log all attempts, including errors."""
    cases = [Pair.model_validate_json(path.read_bytes()) for path in inputs]
    order = list(method.strategies)
    calls: list[dict[str, object]] = []

    async def observe(reply: httpx.Response) -> None:
        """Record actual transport receipts, even when the request failed."""
        await reply.aread()
        call: dict[str, object] = {
            "status": reply.status_code,
            "request_sha256": hashlib.sha256(reply.request.content).hexdigest(),
        }
        calls.append(call)
        if reply.is_success:
            response = reply.json()
            call.update(
                model=response.get("model"), usage=response.get("usage")
            )

    if not socket.is_socket():
        raise ValueError("Start a private local inference socket first")
    with output.open("x", encoding="utf-8") as log:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(socket)),
            event_hooks={"response": [observe]},
            trust_env=False,
            timeout=360,
        ) as http:
            client = AsyncOpenAI(
                base_url="http://localhost/v1",
                api_key="local-only",
                http_client=http,
                max_retries=0,
            )
            for n, case in enumerate(cases):
                digest = hashlib.sha256(
                    case.model_dump_json().encode()
                ).hexdigest()
                for mode in order:
                    together = mode in {"shared", "group"}
                    for subset in [(0, 1)] if together else [(0,), (1,)]:
                        calls.clear()
                        record = await investigate(
                            client,
                            case,
                            mode,
                            subset,
                            method=method,
                        )
                        record.update(
                            case=n,
                            input_sha256=digest,
                            calls=calls,
                            method=method,
                        )
                        print(
                            json.dumps(record, ensure_ascii=False),
                            file=log,
                            flush=True,
                        )
                        print(
                            n,
                            mode,
                            subset,
                            len(calls),
                            record["duration_s"],
                            flush=True,
                        )
                order.reverse()


def main() -> None:
    """Read owner-selected evidence exports and write a new private ledger."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="+", type=Path)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    for method in Study:
        if method != Study.DRAFT:
            mode.add_argument(
                f"--{method}", dest="method", action="store_const", const=method
            )
    parser.set_defaults(method=Study.DRAFT)
    args = parser.parse_args()
    if args.method == Study.PREFIX and len(args.cases) != 1:
        parser.error("Use one dedicated server per source in the prefix study")
    os.umask(0o077)
    # An offline study owns this process. Even a disabled run would otherwise
    # initialize the SDK's cloud exporter and the host's proxy transports.
    local = DefaultTraceProvider()
    local.set_disabled(True)
    set_trace_provider(local)
    asyncio.run(study(args.socket, args.cases, args.output, args.method))


if __name__ == "__main__":
    main()
