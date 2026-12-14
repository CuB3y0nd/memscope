#!/usr/bin/env bash
# Run one prepared input in a container. The trusted launcher owns the services.
set -euo pipefail
umask 077

input=$1
provenance=$2
budget=$3
trace_output=${4:-}
journal_output=${5:-}
sandbox_socket=${6:-}
reference=${7:-}
check_output=${8:-}
review_output=${9:-}
serve=${10:-}
sandbox_mount=()
sandbox_args=()
cd "$(dirname "$0")/../.."
if [[ -n "$sandbox_socket" ]]; then
    uv run --no-project --no-env-file python examples/reference-agent/tools/check_sandbox.py "$sandbox_socket"
    sandbox_mount=(--mount "type=bind,source=$sandbox_socket,target=/opt/target/sandbox.sock,readonly")
    sandbox_args=(--sandbox-socket /opt/target/sandbox.sock)
fi
repository=$PWD
build_target_dir=${CARGO_TARGET_DIR:-"$repository/target"}
if [[ "$build_target_dir" != /* ]]; then
    build_target_dir="$repository/$build_target_dir"
fi
project="memscope-benchmark-$(openssl rand -hex 6)"
scratch=$(mktemp -d)
password_file="$scratch/postgres-password"
database_password=$(openssl rand -hex 16)
printf '%s\n' "$database_password" >"$password_file"
server_pid=
target_pid=
cli_dir=
compose() {
    MEMSCOPE_POSTGRES_PASSWORD_FILE="$password_file" \
        docker compose --project-directory . --file deploy/compose.yaml --project-name "$project" "$@"
}
cleanup() {
    local replay_status=$? compose_status=0 scratch_status=0
    docker rm --force "$project-target" >/dev/null 2>&1 || true
    if [[ -n "$target_pid" ]]; then
        kill "$target_pid" 2>/dev/null || true
        wait "$target_pid" 2>/dev/null || true
    fi
    if [[ -n "$server_pid" ]]; then
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
    fi
    compose down --volumes || compose_status=$?
    rm -rf -- "$scratch" || scratch_status=$?
    if [[ -n "$cli_dir" ]]; then
        rm -f -- "$cli_dir/memscope" && rmdir -- "$cli_dir" || scratch_status=$?
    fi

    if (( compose_status != 0 )); then
        printf 'Compose cleanup failed (exit %s).\n' "$compose_status" >&2
    fi
    if (( scratch_status != 0 )); then
        printf 'Scratch cleanup failed (exit %s).\n' "$scratch_status" >&2
    fi
    if (( replay_status != 0 )); then
        exit "$replay_status"
    fi
    if (( compose_status != 0 )); then
        exit "$compose_status"
    fi
    exit "$scratch_status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

settings=$(compose config --format json | uv run --no-project --no-env-file python -c '
import json
import sys
from urllib.parse import urlsplit

settings = json.load(sys.stdin)["x-demo"]
try:
    port = int(settings["port"])
    ollama = urlsplit(settings["ollama_url"])
    valid = (
        1 <= port <= 65535
        and ollama.scheme == "http"
        and ollama.hostname in {"127.0.0.1", "localhost", "::1"}
        and ollama.username is None
        and ollama.port != 0
        and ollama.path in {"", "/"}
        and not (ollama.query or ollama.fragment)
    )
except ValueError:
    valid = False
if not valid:
    sys.exit("Set MEMSCOPE_PORT to a valid port and OLLAMA_URL to a loopback HTTP origin.")
print(port)
print(ollama.geturl().rstrip("/"))
')
{
    IFS= read -r port
    IFS= read -r ollama_url
} <<< "$settings"
if ! curl --noproxy '*' --fail --silent --show-error --max-time 10 \
    "$ollama_url/api/tags" >"$scratch/model-tags.json"; then
    printf 'Ollama model inventory unavailable.\n' >&2
    exit 1
fi
if ! curl --noproxy '*' --fail --silent --show-error --max-time 5 \
    "$ollama_url/api/version" >"$scratch/ollama-version.json"; then
    printf 'Ollama server version unavailable.\n' >&2
    : >"$scratch/ollama-version.json"
fi
PYTHONPATH="$repository/examples/reference-agent" \
    uv run --no-project --no-env-file python examples/reference-agent/tools/model_preflight.py \
        "$scratch/model-tags.json" "$scratch/ollama-version.json" >"$scratch/models.json"

web_dir="$repository/web/dist"
if [[ -n "$journal_output" && "$serve" != --serve ]]; then
    web_dir="$scratch/empty-web"
    mkdir "$web_dir"
else
    pnpm --dir web install --frozen-lockfile
    pnpm --dir web build
fi
cargo build --locked -p memscope-cli --bin memscope
# Every command in this replay must use the same schema and implementation.
cli_dir=$(mktemp -d "$build_target_dir/replay-cli.XXXXXX")
memscope_cli="$cli_dir/memscope"
cp --reflink=auto -- "$build_target_dir/debug/memscope" "$memscope_cli"

# Prepare the allowed input before the Target is started.
uv run --no-project --no-env-file python -m benchmarks.application prepare \
    "$input" >"$scratch/requests.jsonl"

# Supply the image builder with repository code and lock files only.
(
    shopt -s globstar nullglob
    tar -cf - deploy/containers/reference-agent.Dockerfile \
        examples/reference-agent/pyproject.toml examples/reference-agent/uv.lock \
        examples/reference-agent/run.py examples/reference-agent/{model,memory}-profile.json \
        examples/reference-agent/replay/**/*.py \
        python/sdk/pyproject.toml python/sdk/src/memscope/py.typed \
        python/sdk/src/memscope/**/*.py
) | docker build --iidfile "$scratch/image" --force-rm \
    --file deploy/containers/reference-agent.Dockerfile -

compose up --detach --wait --wait-timeout 45
database_address=$(compose port postgres 5432)
qdrant_address=$(compose port qdrant 6333)
export DATABASE_URL="postgresql://memscope:$database_password@$database_address/memscope"
export MEMSCOPE_READ_TOKEN="${MEMSCOPE_READ_TOKEN:-$(openssl rand -hex 18)}"
listen="127.0.0.1:$port"
journal_url="http://$listen"
capture_file="$scratch/memscope-capture.json"
sdk_file="$scratch/memscope-sdk.toml"
MEMSCOPE_BACKEND_TOKEN=$(openssl rand -hex 24)
MEMSCOPE_EXECUTION_TOKEN=$(openssl rand -hex 24)
export MEMSCOPE_BACKEND_TOKEN MEMSCOPE_EXECUTION_TOKEN
mapping_args=()
if [[ -z "$sandbox_socket" ]]; then
    mapping_args=(--complete-context-mapping)
fi
uv run --no-project --no-env-file python examples/reference-agent/tools/provision_capture.py \
    "$capture_file" "$sdk_file" "$journal_url" "$project" "${mapping_args[@]}"
export OLLAMA_URL="$ollama_url"
export QDRANT_PORT="${qdrant_address##*:}"

wait_http() {
    curl --noproxy '*' --fail --silent --show-error --retry 15 \
        --retry-connrefused --retry-delay 1 --max-time 2 "$1" >/dev/null
}

wait_for_journal_listener() {
    # The new Journal logs this after binding its own socket.
    local attempt
    for ((attempt = 0; attempt < 150; attempt++)); do
        kill -0 "$server_pid" 2>/dev/null || return 1
        if grep -Fqx "MemScope listening on $journal_url" "$scratch/server.log"; then
            return 0
        fi
        sleep 0.1
    done
    return 1
}

wait_http "http://$qdrant_address/readyz"
(
    cd "$scratch"
    exec "$memscope_cli" serve \
        --listen "$listen" --web-dir "$web_dir"
) >"$scratch/server.log" 2>&1 &
server_pid=$!
if ! wait_for_journal_listener; then
    printf 'Replay Journal did not bind to %s. Set MEMSCOPE_PORT to a free port if needed.\n' "$listen" >&2
    cat "$scratch/server.log" >&2
    exit 1
fi
uv run --no-project --no-env-file python examples/reference-agent/tools/check_journal.py \
    "$capture_file" --port "$port"
if [[ -n "$check_output" ]]; then
    uv run --no-project --no-env-file python -m benchmarks.evaluators.planned_task \
        --memscope "$memscope_cli" freeze \
        "$capture_file" "$reference" "$provenance" "$input" \
        "$scratch/requests.jsonl" "$scratch/check-plan.json"
fi

mkdir "$scratch/output"
runtime_user="$(id -u):$(id -g)"
if [[ $(docker info --format '{{json .SecurityOptions}}') == *name=rootless* ]]; then
    runtime_user=0:0
fi
target_status=0
target_container="$project-target"
timeout --foreground --kill-after=5s "$budget" \
    docker run --interactive --init --name "$target_container" --network host --read-only \
    --user "$runtime_user" --cap-drop ALL --security-opt=no-new-privileges \
    --tmpfs /tmp:rw,nodev,nosuid,size=512m \
    --env HOME=/tmp --env MEM0_DIR=/tmp/mem0 --env MEM0_TELEMETRY=false \
    --env OLLAMA_URL --env QDRANT_PORT \
    --env MEMSCOPE_BACKEND_TOKEN --env MEMSCOPE_EXECUTION_TOKEN \
    --mount "type=bind,source=$sdk_file,target=/opt/target/memscope-sdk.toml,readonly" \
    --mount "type=bind,source=$scratch/output,target=/output" \
    "${sandbox_mount[@]}" \
    "$(<"$scratch/image")" --trace-output /output/trace.json "${sandbox_args[@]}" \
    <"$scratch/requests.jsonl" >"$scratch/responses.jsonl" &
target_pid=$!
wait "$target_pid" || target_status=$?
target_pid=
if (( target_status == 124 || target_status == 137 )); then
    if ! docker stop --timeout 3 "$target_container" >/dev/null; then
        printf 'Graceful Target stop was not confirmed.\n' >&2
    fi
fi
if ! docker rm --force "$target_container" >/dev/null; then
    printf 'Target cleanup was not confirmed.\n' >&2
    if (( target_status == 0 )); then
        target_status=1
    fi
fi
if (( target_status == 0 )); then
    uv run --no-project --no-env-file python -m benchmarks.application verify \
        "$scratch/requests.jsonl" "$scratch/responses.jsonl" || target_status=$?
fi

trace_status=0
if [[ -n "$trace_output" && ( "$target_status" -eq 0 || -f "$scratch/output/trace.json" ) ]]; then
    uv run --no-project --no-env-file python - \
        "$scratch/output/trace.json" "$provenance" "$scratch/models.json" "$scratch/image" \
        "$scratch/requests.jsonl" "$trace_output" <<'PY' || trace_status=$?
import json
import os
import sys
from pathlib import Path

trace_path, provenance_path, models_path, image_path, requests_path, output = map(Path, sys.argv[1:])
trace = json.loads(trace_path.read_text(encoding="utf-8"))
trace["workload"] = json.loads(provenance_path.read_text(encoding="utf-8"))
trace["runtime"].update(json.loads(models_path.read_text(encoding="utf-8")))
trace["runtime"]["image"] = image_path.read_text(encoding="utf-8").strip()
trace["runtime"]["task_transport"] = "jsonl"
with requests_path.open(encoding="utf-8") as source:
    trace["runtime"]["request_count"] = sum(1 for _ in source)
fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as file:
    json.dump(trace, file, ensure_ascii=False, indent=2)
    file.write("\n")
PY
    if (( trace_status == 0 )); then
        printf 'Trace saved to %s\n' "$trace_output"
    fi
fi

journal_status=0
if [[ -n "$journal_output" ]]; then
    uv run --no-project --no-env-file python examples/reference-agent/tools/export_journal.py \
        "$capture_file" "$scratch/output/trace.json" "$journal_output" --port "$port" || journal_status=$?
    if (( journal_status == 0 )); then
        printf 'Journal evidence saved to %s\n' "$journal_output"
    fi
fi

if (( target_status != 0 )); then
    exit "$target_status"
fi
if (( trace_status != 0 )); then
    exit "$trace_status"
fi
if (( journal_status != 0 )); then
    exit "$journal_status"
fi
if [[ -n "$check_output" ]]; then
    uv run --no-project --no-env-file python -m benchmarks.evaluators.planned_task \
        --memscope "$memscope_cli" register \
        "$scratch/check-plan.json" "$journal_output" "$scratch/responses.jsonl" "$check_output"
fi
if [[ -n "$review_output" ]]; then
    printf 'Check %s. If the check is pending, enter one JSON line of verified decisions.\n' "$check_output" >&2
    uv run --no-project --no-env-file python -m benchmarks.evaluators.planned_task \
        --memscope "$memscope_cli" review "$check_output" "$review_output"
    printf 'Private check disposition saved to %s\n' "$review_output"
fi
if [[ -n "$journal_output" && "$serve" != --serve ]]; then
    exit 0
fi

printf 'Open %s/workspace and enter this Journal read token.\n%s\n' "$journal_url" "$MEMSCOPE_READ_TOKEN"
printf 'Press Ctrl+C to stop the demo and discard its temporary data.\n'
wait "$server_pid"
