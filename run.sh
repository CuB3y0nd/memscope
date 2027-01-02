#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

export PATH="/tmp/memscope-tools/kimi-code/node_modules/.bin:/tmp/memscope-tools/node-v26.13.1-linux-x64/bin:/tmp/memscope-tools/bin:/tmp/memscope-tools/llama-b12977/llama-b12977:/tmp/memscope-windows-bin:$PATH"
export DOCKER_HOST="${DOCKER_HOST:-unix:///var/run/docker.sock}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-/tmp/memscope-issue165-target}"
export MEMSCOPE_MODEL_PORT="${MEMSCOPE_MODEL_PORT:-18080}"
export MEMSCOPE_MODELS_MAX="${MEMSCOPE_MODELS_MAX:-2}"
export MEMSCOPE_MODEL_PROFILE="${MEMSCOPE_MODEL_PROFILE:-$ROOT/benchmarks/walkthrough/model-profile.json}"
export PYTHONPATH="$ROOT/examples/benchmark-agent:$ROOT/python/runner/src:$ROOT"
MODEL_LOG="${MEMSCOPE_MODEL_LOG:-/tmp/memscope-model-router.log}"

for program in cargo pnpm uv docker llama-server kimi curl ss setsid; do
    command -v "$program" >/dev/null || {
        printf 'Missing %s. See benchmarks/walkthrough/README.md\n' "$program" >&2
        exit 1
    }
done
docker compose version >/dev/null
kimi login --region mainland-cn
if [[ ! -s "${KIMI_CODE_HOME:-$HOME/.kimi-code}/credentials/kimi-code.json" ]]; then
    printf 'Sign in with kimi login before starting the demo.\n' >&2
    exit 1
fi

port_open() {
    ss -ltn "sport = :$1" | awk 'NR > 1 { found = 1 } END { exit !found }'
}

for port in 5700 5701; do
    if port_open "$port"; then
        printf 'Port %s is busy. Stop the old Workbench or REPLAY first.\n' "$port" >&2
        exit 1
    fi
done

model_pid=""
cleanup() {
    if [[ -n "$model_pid" ]]; then
        kill -- "-$model_pid" 2>/dev/null || true
        wait "$model_pid" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

if ! curl --silent --fail --max-time 2 --output /dev/null \
    "http://127.0.0.1:$MEMSCOPE_MODEL_PORT/v1/models"; then
    if port_open "$MEMSCOPE_MODEL_PORT"; then
        printf 'Port %s is busy but is not a compatible model router.\n' \
            "$MEMSCOPE_MODEL_PORT" >&2
        exit 1
    fi
    : >"$MODEL_LOG"
    setsid uv run --project examples/benchmark-agent --locked --no-env-file \
        python examples/benchmark-agent/tools/serve_models.py \
        --port "$MEMSCOPE_MODEL_PORT" --models-max "$MEMSCOPE_MODELS_MAX" \
        --threads 4 >"$MODEL_LOG" 2>&1 &
    model_pid=$!
    ready=0
    for _ in {1..90}; do
        if curl --silent --fail --max-time 2 --output /dev/null \
            "http://127.0.0.1:$MEMSCOPE_MODEL_PORT/v1/models"; then
            ready=1
            break
        fi
        if ! kill -0 "$model_pid" 2>/dev/null; then
            break
        fi
        sleep 2
    done
    if (( ! ready )); then
        printf 'Model router failed to start. See %s\n' "$MODEL_LOG" >&2
        exit 1
    fi
fi

printf 'Starting the standard REPLAY and Workbench. Access tokens are printed below.\n'
printf 'If the pinned Kimi image is absent, code.kimi.com must be reachable.\n'
./scripts/demo
