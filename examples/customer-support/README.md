# Trace a real support memory

Run this example to inspect what Mem0 stored for a fictional customer and what it returned to a later support session. MemScope saves both observations in its PostgreSQL Journal. You can follow the recall back to the exact version and the write event that captured it.

## Before you begin

- Install the [repository's Rust toolchain](../../rust-toolchain.toml), Node.js, pnpm, Docker with Compose, OpenSSL, curl, and [uv](https://docs.astral.sh/uv/). The example pins Python dependencies in `uv.lock` and uses Python 3.14.
- Use a local Ollama server with a context limit of at least 16,384 tokens and cloud mode disabled. If you start it yourself, run this command in a separate terminal.

  ```sh
  OLLAMA_NO_CLOUD=1 OLLAMA_CONTEXT_LENGTH=16384 ollama serve
  ```

- Pull the models into that server's model store. `ollama list` shows completed downloads.

  ```sh
  ollama pull gemma4:e4b-it-qat
  ollama pull all-minilm:22m
  ```

- Free loopback ports 5700, 55432, and 56333, or choose other ports in your local configuration. The launcher uses the repository's [Compose configuration](../../compose.yaml) for PostgreSQL 19.0 and Qdrant 1.20.3.

## Configure local ports

To change the defaults, create a root `.env` from the checked-in template. You can skip this step when the default ports and Ollama address work.

```sh
cp .env.example .env
```

Edit `MEMSCOPE_PORT`, `MEMSCOPE_POSTGRES_PORT`, `MEMSCOPE_QDRANT_PORT`, or `OLLAMA_URL` as needed. You can override any of these values for one run by setting it in your terminal. The launcher accepts a loopback Ollama address.

Git ignores `.env` and its variants. Keep the file for local settings. The launcher generates fresh credentials, mounts the PostgreSQL password as a temporary Compose secret, and prints the workbench's read token. Read and ingest tokens are separate.

## Run and inspect the example

1. From the repository root, run the launcher.

   ```sh
   ./examples/customer-support/demo.sh
   ```

2. When the terminal reports one written record and one recall hit, open the printed workbench address and enter the read token. The default address is [http://127.0.0.1:5700](http://127.0.0.1:5700).
3. Under **Memories**, find the record for Cedar account Maple's **Basic** plan. Open its version and select **Open write event**.
4. Under **Timeline**, open **Memory recalled**. Verify that the recall has a different session ID from the write. Select **Open observed version** and check that both paths lead to the same version.
5. Press Ctrl+C in the launcher terminal to stop the demo and remove its Compose project and volumes. Models remain in the Ollama model store.

## Inspect a support run

1. On **Timeline**, select **Support decision recorded** to open the **Run Inspector**.
2. Under **Context sent to the model**, read the text from the outgoing request. Use **Open recall** and **Open observed version** to follow the verified links to the original version.
3. Under **Model decision**, check the recorded eligibility and reason. This is the model's response to the supplied text. An independent entitlement check requires a separate subscription source.

The inspector indicates missing context, missing outcomes, and unverified links. The API serves the same evidence at `GET /v1/runs/{source_id}/{run_id}` with the read token. Use `GET /v1/events?include_runs=true` to list context and result observations in the Timeline feed. The default event feed retains the original observation kinds.

## Browse a fixed Timeline

Open **Timeline** and select **Load older events** when the button appears. The Timeline keeps the Journal boundary from the first page, including which historical versions were available to resolve recalls. Select **Refresh** to open a new history and see events and links that arrived later.

Use `GET /v1/events/page?include_runs=true` with the read token for the same history. The first request accepts `limit` from 1 to 100 and defaults to 20. Continue with the returned `next_cursor` as `after` and use the same `include_runs` setting. The `through` field gives the inclusive Journal position as a decimal string. Open a fresh Timeline after a server restart.

## Find where a version was used

1. Under **Memories**, select the Basic memory's version.
2. Under **Recorded uses**, select **Open Run Inspector** to see the request fragment and model decision.
3. From the run, use **Open observed version** to return to the same version.

The list shows contexts linked to that exact version by verified evidence. An empty list means the Journal has no verified use for that version. If **Load older uses** appears, select it to continue within the same Journal history. Select **Refresh** to include evidence that arrived during the review.

To read these pages programmatically, use `GET /v1/memory-versions/{version_id}/uses/page` with the read token. The first request accepts a `limit` from 1 to 100 and defaults to 20. Continue with `after` set to the returned `next_cursor`. Treat the cursor as opaque. The response's `through` field gives the inclusive Journal position as a decimal string. Open a fresh page after a server restart. The existing `/uses` route returns the most recent 100 uses as an array.

## Read current-state evidence

Open any version under **Memories** and check **Current state**. The historical card shows the exact recorded text and capture. The current-state section shows **Unknown** when the available write observations lack a verified baseline or native write order. You can open each version independently even when the current state is unknown.

Use `GET /v1/memory-versions/{version_id}/head` with the read token to check the same native identity. The response reports `no_verified_baseline` for a single observed write or `unordered_writes` for multiple observed versions.

## Save the support trace locally

To also save the trace locally, start a demo with a fresh trace path.

```sh
trace_dir=$(mktemp -d)
./examples/customer-support/demo.sh --trace-output "$trace_dir/support.json"
```

Open that JSON file while the demo runs. The support task asks whether Maple's Atlas plan includes priority support. The trace records the subscription text observed in the outgoing model request, its zero-based position in the recall, and the model's structured decision. Use the recall event ID and the version ID to open the matching records in the workbench.

To verify the links automatically, open another terminal at the repository root and run the verifier. Pass the path printed by the launcher and enter the workbench read token when prompted. Use `--port` if your demo runs on a different port.

```sh
uv run --project examples/customer-support --locked \
  tests/integration/journal/verify_support_trace.py TRACE_JSON
```

An unknown fragment or version appears as `null`. The trace is a local file with owner-only permissions. It captures the model's decision from the supplied context. Independent subscription validation belongs to a separate check.

## Check Journal health

With the launcher running on the default port, call the health endpoint without a token. If you changed `MEMSCOPE_PORT`, use that port instead.

```sh
curl -i http://127.0.0.1:5700/v1/health
```

The endpoint returns HTTP 200 with `{"status":"ok"}` when the server can read the Journal on PostgreSQL. It returns HTTP 503 with `{"status":"unavailable"}` when that check fails or takes longer than one second. This check covers Journal access. Mem0, Qdrant, and Ollama are needed to produce new observations.

The demo exposes one local source. Separate bearer tokens authorize writes and reads. The producer stores a bounded queue in memory and reports known capture gaps when delivery recovers. Keep the example on loopback and use the synthetic support record.
