# Mem0 and local model feasibility prototype

Use this disposable prototype to check whether a Mem0 OSS configuration can retain and recall subscription facts and support a local agent's structured decisions. It uses fictional accounts, a loopback Qdrant server with its own storage, and a separate SQLite history file.

The source code, dependency pins, and measured results live in this repository. Keep model weights in Ollama's model store, normally `~/.ollama/models` for a user-level Linux server. Use a separate store when replaying the exact manifest from this experiment. Run `ollama list` against the server you intend to use to check which models it can load without downloading.

## Prepare the runtime

- Use Python 3.14.10 and install the frozen dependencies with `uv pip sync`.
- Download the Linux x86-64 archive for Qdrant 1.20.3. Verify SHA-256 `9d81bf527fdb7e4c95b18f30f96237d70d5625719ec4d6511f1a45019a1bcea9` before extracting the executable. [Qdrant 1.20.3 release](https://github.com/qdrant/qdrant/releases/tag/v1.20.3)
- Use Ollama 0.40.19 with a separate model directory and an available loopback port. Start the local server in a separate terminal. Replace `MODEL_DIR` with the absolute path to the model cache.

```sh
OLLAMA_HOST=127.0.0.1:11538 OLLAMA_MODELS=MODEL_DIR OLLAMA_NO_CLOUD=1 \
  OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_MAX_LOADED_MODELS=2 OLLAMA_KEEP_ALIVE=2m ollama serve
```

Fetch the model manifests and check the digests reported by the local server. The tested model IDs are in the [recorded observations](observations.json).

```sh
OLLAMA_HOST=127.0.0.1:11538 ollama pull gemma4:e4b-it-qat
OLLAMA_HOST=127.0.0.1:11538 ollama pull all-minilm:22m
curl --fail --silent http://127.0.0.1:11538/api/tags
```

The measured Gemma registration uses the saved manifest SHA-256 `65da2fa3cd9d19d86c7fe3c871b1050a4ac1fbbbd80e51be7789fa9fbfa9f908`. The public registry manifest observed on the same date uses `ee665637121887cf3befff38abbb1be4ee117c7db867d97a67e29049ecd7e15f` and references the same model blobs.

If a fresh pull reports the registry digest, stop the dedicated Ollama server and restore the measured registration in that cache. From this directory, replace `MODEL_DIR` with the same absolute cache path as before.

```sh
(
  set -e
  trial_models=MODEL_DIR
  trial_v2="$trial_models/manifests-v2/ollama.com/library/gemma4/e4b-it-qat"
  trial_legacy="$trial_models/manifests/registry.ollama.ai/library/gemma4/e4b-it-qat"
  trial_blob="$trial_models/blobs/sha256-ee665637121887cf3befff38abbb1be4ee117c7db867d97a67e29049ecd7e15f"

  cmp model-manifests/gemma4-registry.json "$trial_v2"
  cmp model-manifests/all-minilm-22m.json \
    "$trial_models/manifests-v2/ollama.com/library/all-minilm/22m"
  mkdir -p "$trial_models/provenance" "$(dirname "$trial_legacy")"
  if test -e "$trial_blob"; then
    cmp model-manifests/gemma4-registry.json "$trial_blob"
  else
    cp model-manifests/gemma4-registry.json "$trial_blob"
  fi
  mv "$trial_v2" "$trial_models/provenance/gemma4-v2.json"
  cp model-manifests/gemma4-e4b-it-qat.json "$trial_legacy"
)
```

Restart the dedicated Ollama server. Check that `/api/tags` reports the measured Gemma digest and MiniLM digest `1b226e2802dbb772b5fc32a58f103ca1804ef7501331012de126ab22f67475ef`.

## Reproduce the measured configuration

From this directory, replace `VENV_DIR` with the absolute path for the disposable Python environment. Replace `QDRANT_BINARY` with the absolute path to the verified executable. Choose a fresh directory for `NEW_RESULTS_DIR`.

```sh
uv venv --python 3.14.10 VENV_DIR
uv pip sync --python VENV_DIR/bin/python requirements.txt
PREFLIGHT_PYTHON=VENV_DIR/bin/python PREFLIGHT_QDRANT_BIN=QDRANT_BINARY \
  PREFLIGHT_EXTRACTION_MODEL=gemma4:e4b-it-qat \
  PREFLIGHT_EMBEDDING_MODEL=all-minilm:22m PREFLIGHT_EMBEDDING_DIMS=384 \
  PREFLIGHT_DECISION_MODEL=gemma4:e4b-it-qat PREFLIGHT_EXTRACTION_MAX_TOKENS=1024 \
  ./run.sh NEW_RESULTS_DIR
```

The runner restarts its own Qdrant process twice and stops it on exit. Stop the dedicated Ollama process when the trial finishes.

## Read the evidence

- `extraction.jsonl` records 20 real inferred adds, the original Ollama JSON, the stored facts, and request latency. The schema check validates the upstream prompt's required fields. The fact check uses the expected account, product, plan, and effective date.
- `recall.jsonl` records 20 top-three queries from a fresh Python process. Each query uses an account and tenant filter and omits the original onboarding session. `scope.jsonl` records four additional empty-result controls for incompatible account and tenant pairs.
- `lifecycle.jsonl` distinguishes native update and delete from verification after restarting the Qdrant process. It also records SQLite history and an unaffected control.
- `upgrade.jsonl` records two inferred adds using the same conversation, with their native results and later recall. Run with `PREFLIGHT_EXTRACTION_MAX_TOKENS=512` in a fresh directory to compare the smaller generation budget.
- `decision.jsonl` records 12 schema-validated model responses with complete, correct context and one separate recalled-context task when the required memory is available. The independent eligibility table is separate from the model response.
- `environment.jsonl` records model hashes, measured vector dimensions, and runtime versions. `network.jsonl` records blocked nonlocal Python connects. `gpu.csv` contains sampled memory on systems with `nvidia-smi`.

Compare the formal counts with the MemScope preflight thresholds. Keep schema validity, business correctness, and evidence availability visible separately.

## Reproduce the capture-boundary check

Run against the same local Ollama configuration and dependencies. The program starts a disposable Qdrant process and removes its stores afterward. Use the same absolute paths for `VENV_DIR` and `QDRANT_BINARY` as in the model run.

```sh
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
  -u http_proxy -u https_proxy -u all_proxy \
  NO_PROXY=127.0.0.1 MEM0_TELEMETRY=false MEM0_DIR=SCRATCH_MEM0_DIR \
  VENV_DIR/bin/python capture.py --qdrant-bin QDRANT_BINARY \
  --ollama-port 11538 --output CAPTURE_RESULTS_JSON
```

Replace `SCRATCH_MEM0_DIR` with a fresh local Mem0 configuration directory and `CAPTURE_RESULTS_JSON` with a writable output path. A successful run produces JSON like the [recorded capture observations](capture-observations.json). See the [capture-boundary report](../../../docs/mem0-capture.md) for the interpretation and gaps.
