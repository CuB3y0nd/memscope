#!/usr/bin/env bash
# Check the reference Mem0 configuration with disposable native storage.
set -euo pipefail
umask 077

usage() {
    printf 'Usage: %s [--snapshot | --retrieval-lifecycle | --extraction PREPARED_INPUT] [NEW_RESULTS_DIR]\n' "$0" >&2
    exit 2
}

extraction=()
snapshot=false
retrieval_lifecycle=false
case ${1:-} in
    --snapshot)
        snapshot=true
        shift
        ;;
    --retrieval-lifecycle)
        retrieval_lifecycle=true
        shift
        ;;
    --extraction)
        (( $# >= 2 )) || usage
        [[ -f $2 ]] || usage
        extraction=(--input "$(realpath -- "$2")")
        shift 2
        ;;
    -*) usage ;;
esac
(( $# <= 1 )) || usage
[[ ${1:-} != -* ]] || usage

cd "$(dirname "$0")/../../../.."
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
    local phase=$1
    shift
    local -a deadline=()
    if [[ $phase == extraction ]]; then
        deadline=(timeout --signal=INT --kill-after=15s 180s)
    fi
    env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
        MEM0_TELEMETRY=false MEM0_DIR="$scratch/mem0" PYTHONOPTIMIZE=0 \
        PYTHONPATH="$root/python/runner/src:$root/tests/integration:$root/tests/integration/journal:$root/examples/benchmark-agent:$root" \
        uv run --project examples/benchmark-agent --locked --no-env-file \
        "${deadline[@]}" python -m backends.mem0.suite "$phase" --scratch "$scratch" --report "$results/$phase.json" \
        --qdrant-port "$qdrant_port" --model-url "${MEMSCOPE_MODEL_URL:-http://127.0.0.1:8080/v1}" "$@"
}

"${compose[@]}" up --detach --wait --wait-timeout 45 qdrant
wait_for_qdrant
if (( ${#extraction[@]} )); then
    run_check extraction "${extraction[@]}"
    printf 'Mem0 extraction evidence saved in %s/extraction.json\n' "$results"
    exit 0
fi
if [[ $snapshot == true ]]; then
    run_check snapshot --fixture-embeddings
    printf 'Native baseline restore evidence saved in %s/snapshot.json\n' "$results"
    exit 0
fi
if [[ $retrieval_lifecycle == true ]]; then
    run_check retrieval-lifecycle
    printf 'Native retrieval lifecycle evidence saved in %s/retrieval-lifecycle.json\n' "$results"
    exit 0
fi
run_check capture
run_check update
"${compose[@]}" restart qdrant
wait_for_qdrant
run_check delete
"${compose[@]}" restart qdrant
wait_for_qdrant
run_check verify
run_check reset
run_check snapshot
run_check retention
run_check continuation
printf 'Controlled Mem0 checks passed. Reports are in %s\n' "$results"
