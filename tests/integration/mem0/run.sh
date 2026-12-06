#!/usr/bin/env bash
# Check the reference Mem0 configuration with disposable native storage.
set -euo pipefail
umask 077

if (( $# > 1 )); then
    printf 'Usage: %s [NEW_RESULTS_DIR]\n' "$0" >&2
    exit 2
fi

cd "$(dirname "$0")/../../.."
root=$PWD
if (( $# == 1 )); then
    results=$1
    mkdir -m 700 -- "$results"
else
    mkdir -p benchmarks/results
    results=$(mktemp -d benchmarks/results/mem0-controls.XXXXXX)
fi
scratch=$(mktemp -d)
project="memscope-native-check-$(openssl rand -hex 6)"
export MEMSCOPE_POSTGRES_PASSWORD_FILE=/dev/null
export MEMSCOPE_QDRANT_PORT=0
compose=(docker compose --env-file /dev/null --project-directory . --file deploy/compose.yaml --project-name "$project")

cleanup() {
    local status=$?
    "${compose[@]}" down --volumes || status=1
    rm -rf -- "$scratch"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

wait_for_qdrant() {
    local address
    address=$("${compose[@]}" port qdrant 6333)
    qdrant_port=${address##*:}
    curl --noproxy '*' --fail --silent --output /dev/null \
        --retry-all-errors --retry 20 --retry-delay 1 --max-time 2 \
        "http://127.0.0.1:$qdrant_port/readyz" || {
        printf 'Qdrant did not become ready on 127.0.0.1:%s\n' "$qdrant_port" >&2
        return 1
    }
}

run_check() {
    env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
        MEM0_TELEMETRY=false MEM0_DIR="$scratch/mem0" PYTHONOPTIMIZE=0 \
        PYTHONPATH="$root/tests/integration/mem0:$root/examples/conversation-agent:$root" \
        uv run --project examples/conversation-agent --locked --no-env-file \
        python -m suite "$1" --scratch "$scratch" --report "$results/$1.json" \
        --qdrant-port "$qdrant_port" --ollama-url "${OLLAMA_URL:-http://127.0.0.1:11434}"
}

"${compose[@]}" up --detach --wait --wait-timeout 45 qdrant
wait_for_qdrant
run_check capture
run_check update
"${compose[@]}" restart qdrant
wait_for_qdrant
run_check delete
"${compose[@]}" restart qdrant
wait_for_qdrant
run_check verify
printf 'Controlled Mem0 checks passed. Reports are in %s\n' "$results"
