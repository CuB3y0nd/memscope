#!/bin/sh
# Run with a dedicated loopback Ollama server and a verified Qdrant binary.
set -eu

test "$#" = 1 || { printf '%s\n' "Usage: $0 NEW_RESULTS_DIR" >&2; exit 2; }
prototype_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
uv_bin=$(command -v uv)
"$uv_bin" sync --project "$prototype_dir" --locked
mkdir -m 700 -- "$1"
results_dir=$(CDPATH= cd -- "$1" && pwd)
ollama_port=${PREFLIGHT_OLLAMA_PORT:-11538}
qdrant_bin=${PREFLIGHT_QDRANT_BIN:-qdrant}
qdrant_pid=
sampler_pid=

stop_qdrant() {
    if test -n "$qdrant_pid"; then
        kill "$qdrant_pid" 2>/dev/null || :
        wait "$qdrant_pid" 2>/dev/null || :
        qdrant_pid=
    fi
}
cleanup() {
    if test -n "$sampler_pid"; then
        kill "$sampler_pid" 2>/dev/null || :
        wait "$sampler_pid" 2>/dev/null || :
    fi
    stop_qdrant
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

qdrant_port=$("$uv_bin" run --project "$prototype_dir" --locked --no-sync --no-env-file \
  python -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
cat > "$results_dir/qdrant.yaml" <<YAML
storage:
  storage_path: storage
  snapshots_path: snapshots
service:
  host: 127.0.0.1
  http_port: $qdrant_port
  grpc_port: null
cluster:
  enabled: false
YAML
"$qdrant_bin" --version > "$results_dir/qdrant-version.txt"
curl --noproxy '*' --fail --silent --show-error --max-time 5 \
  "http://127.0.0.1:$ollama_port/api/version" > "$results_dir/ollama-version.json"

start_qdrant() {
    (
        CDPATH= cd -- "$results_dir"
        exec env -i PATH="$PATH" "$qdrant_bin" --disable-telemetry --config-path qdrant.yaml
    ) >> "$results_dir/qdrant.log" 2>&1 &
    qdrant_pid=$!
    tries=0
    while ! curl --noproxy '*' --fail --silent --max-time 2 \
      "http://127.0.0.1:$qdrant_port/healthz" >/dev/null; do
        tries=$((tries + 1))
        if ! kill -0 "$qdrant_pid" 2>/dev/null || test "$tries" -ge 45; then
            tail -30 "$results_dir/qdrant.log" >&2
            return 1
        fi
        sleep 1
    done
}

run_stage() {
    env -i PATH="$PATH" PYTHONUTF8=1 MEM0_TELEMETRY=false MEM0_DIR="$results_dir/mem0" \
      "$uv_bin" run --project "$prototype_dir" --locked --no-sync --no-env-file \
      python "$prototype_dir/preflight.py" "$1" \
      --results "$results_dir" --ollama-port "$ollama_port" --qdrant-port "$qdrant_port" \
      --extraction-model "${PREFLIGHT_EXTRACTION_MODEL:-qwen3:4b-instruct}" \
      --extraction-max-tokens "${PREFLIGHT_EXTRACTION_MAX_TOKENS:-512}" \
      --embedding-model "${PREFLIGHT_EMBEDDING_MODEL:-qwen3-embedding:0.6b}" \
      --decision-model "${PREFLIGHT_DECISION_MODEL:-qwen3.5:9b}" \
      --embedding-dims "${PREFLIGHT_EMBEDDING_DIMS:-1024}"
}

if command -v nvidia-smi >/dev/null 2>&1; then
    nvidia-smi --query-gpu=timestamp,memory.used,memory.total --format=csv,nounits \
      --loop-ms=1000 --filename="$results_dir/gpu.csv" >/dev/null 2>&1 &
    sampler_pid=$!
fi
start_qdrant
run_stage extract
run_stage recall
run_stage update
stop_qdrant
start_qdrant
run_stage delete
stop_qdrant
start_qdrant
run_stage verify-delete
run_stage upgrade
stop_qdrant

OLLAMA_HOST="127.0.0.1:$ollama_port" ollama ps > "$results_dir/models-before-decision.txt"
awk 'NR > 1 { print $1 }' "$results_dir/models-before-decision.txt" | while IFS= read -r model; do
    OLLAMA_HOST="127.0.0.1:$ollama_port" ollama stop "$model"
done
run_stage decide
printf 'Measured results are in %s\n' "$results_dir"
