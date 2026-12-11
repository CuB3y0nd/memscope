#!/usr/bin/env bash
# Run one prepared input in a container. The trusted launcher owns the services.
set -euo pipefail
umask 077

input=$1
provenance=$2
budget=$3
mode=$4
trace_output=${5:-}
journal_output=${6:-}
cd "$(dirname "$0")/../.."
repository=$PWD
project="memscope-benchmark-$(openssl rand -hex 6)"
scratch=$(mktemp -d)
password_file="$scratch/postgres-password"
database_password=$(openssl rand -hex 16)
printf '%s\n' "$database_password" >"$password_file"
server_pid=
worker_pid=
compose() {
    MEMSCOPE_POSTGRES_PASSWORD_FILE="$password_file" \
        docker compose --project-directory . --file deploy/compose.yaml --project-name "$project" "$@"
}
stop_worker() {
    local sandbox
    if [[ -n "$worker_pid" ]]; then
        kill "$worker_pid" 2>/dev/null || true
        wait "$worker_pid" 2>/dev/null || true
        worker_pid=
    fi
    sandbox=$(docker container ls --all --quiet --filter "name=^/$project-shell$") || return
    if [[ -n "$sandbox" ]]; then
        docker container rm --force "$sandbox" >/dev/null || return
    fi
}
cleanup() {
    local replay_status=$? compose_status=0 scratch_status=0 worker_status=0
    docker rm --force "$project-target" >/dev/null 2>&1 || true
    if [[ "$mode" == tools ]]; then
        stop_worker || worker_status=$?
    fi
    if [[ -n "$server_pid" ]]; then
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
    fi
    compose down --volumes || compose_status=$?
    rm -rf -- "$scratch" || scratch_status=$?

    if (( compose_status != 0 )); then
        printf 'Compose cleanup failed (exit %s).\n' "$compose_status" >&2
    fi
    if (( scratch_status != 0 )); then
        printf 'Scratch cleanup failed (exit %s).\n' "$scratch_status" >&2
    fi
    if (( worker_status != 0 )); then
        printf 'Sandbox cleanup was not confirmed for %s-shell.\n' "$project" >&2
    fi
    if (( replay_status != 0 )); then
        exit "$replay_status"
    fi
    if (( compose_status != 0 )); then
        exit "$compose_status"
    fi
    if (( worker_status != 0 )); then
        exit "$worker_status"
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
curl --noproxy '*' --fail --silent --show-error "$ollama_url/api/tags" >"$scratch/model-tags.json"
uv run --no-project --no-env-file python -c '
import json
import sys

with open("examples/reference-agent/model-profile.json", encoding="utf-8") as source:
    required = {entry["tag"]: entry["digest"] for entry in json.load(source).values()}
with open(sys.argv[1], encoding="utf-8") as source:
    models = {
        model["name"]: model["digest"] for model in json.load(source)["models"]
        if model["name"] in required
    }
unmatched = sorted(tag for tag, digest in required.items() if models.get(tag) != digest)
if unmatched:
    sys.exit("Local model missing or digest differs from model-profile.json: " + ", ".join(unmatched))
print(json.dumps(models))
' "$scratch/model-tags.json" >"$scratch/models.json"

web_dir="$repository/web/dist"
if [[ -n "$journal_output" ]]; then
    web_dir="$scratch/empty-web"
    mkdir "$web_dir"
else
    pnpm --dir web install --frozen-lockfile
    pnpm --dir web build
fi
cargo build --locked -p memscope-cli --bin memscope

# Supply the image builder with repository code and lock files only.
tar -cf - deploy/containers/reference-agent.Dockerfile \
    examples/reference-agent/pyproject.toml examples/reference-agent/uv.lock \
    examples/reference-agent/run.py examples/reference-agent/model-profile.json \
    examples/reference-agent/replay/*.py examples/reference-agent/replay/{memory,model,tools}/*.py \
    python/sdk/pyproject.toml python/sdk/src/memscope/py.typed \
    python/sdk/src/memscope/*.py python/sdk/src/memscope/capture/*.py \
    python/sdk/src/memscope/capture/evidence/*.py \
    benchmarks/__init__.py benchmarks/inputs/*.py \
    | docker build --iidfile "$scratch/image" --force-rm \
        --file deploy/containers/reference-agent.Dockerfile -

compose up --detach --wait --wait-timeout 45
database_address=$(compose port postgres 5432)
qdrant_address=$(compose port qdrant 6333)
export DATABASE_URL="postgresql://memscope:$database_password@$database_address/memscope"
export MEMSCOPE_READ_TOKEN="${MEMSCOPE_READ_TOKEN:-$(openssl rand -hex 18)}"
listen="127.0.0.1:$port"
journal_url="http://$listen"
capture_file="$scratch/memscope-capture.json"
uv run --no-project --no-env-file python examples/reference-agent/tools/provision_capture.py \
    "$capture_file" "$journal_url" "$project"
export OLLAMA_URL="$ollama_url"
export QDRANT_PORT="${qdrant_address##*:}"

wait_http() {
    curl --noproxy '*' --fail --silent --show-error --retry 15 \
        --retry-connrefused --retry-delay 1 --max-time 2 "$1" >/dev/null
}

wait_http "http://$qdrant_address/readyz"
(
    cd "$scratch"
    exec "$repository/target/debug/memscope" serve \
        --listen "$listen" --web-dir "$web_dir"
) >"$scratch/server.log" 2>&1 &
server_pid=$!
if ! wait_http "$journal_url/v1/health" || ! kill -0 "$server_pid" 2>/dev/null; then
    cat "$scratch/server.log" >&2
    exit 1
fi

mkdir "$scratch/output"
worker_mount=()
worker_args=()
if [[ "$mode" == tools ]]; then
    mkdir "$scratch/worker"
    docker run --detach --rm --name "$project-shell" --init --network none --read-only \
        --user 65534:65534 --cap-drop ALL --security-opt=no-new-privileges \
        --ipc none --cgroupns private --ulimit core=0:0 --log-driver none \
        --cpus=1 --memory=256m --memory-swap=256m --pids-limit=64 \
        --tmpfs /work:rw,nodev,nosuid,size=32m,mode=1777 --workdir /work \
        --env HOME=/work --env TMPDIR=/work \
        python:3.14.10-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 \
        sleep infinity >/dev/null
    PYTHONPATH="$PWD/examples/reference-agent" \
        uv run --no-project --no-env-file python examples/reference-agent/tools/serve_worker.py \
        "$scratch/worker/bash.sock" "$project-shell" &
    worker_pid=$!
    for (( attempt=0; attempt<30; attempt++ )); do
        [[ ! -S "$scratch/worker/bash.sock" ]] || break
        sleep 0.1
    done
    [[ -S "$scratch/worker/bash.sock" ]]
    worker_mount=(--mount "type=bind,source=$scratch/worker,target=/worker,readonly")
    worker_args=(--worker /worker/bash.sock)
fi
runtime_user="$(id -u):$(id -g)"
if [[ $(docker info --format '{{json .SecurityOptions}}') == *name=rootless* ]]; then
    runtime_user=0:0
fi
target_status=0
target_container="$project-target"
docker run --detach --init --name "$target_container" --network host --read-only \
    --user "$runtime_user" --cap-drop ALL --security-opt=no-new-privileges \
    --tmpfs /tmp:rw,nodev,nosuid,size=512m \
    --env HOME=/tmp --env MEM0_DIR=/tmp/mem0 --env MEM0_TELEMETRY=false \
    --mount "type=bind,source=$capture_file,target=/opt/target/memscope-capture.json,readonly" \
    --env OLLAMA_URL --env QDRANT_PORT \
    --mount "type=bind,source=$input,target=/input.json,readonly" \
    --mount "type=bind,source=$scratch/output,target=/output" \
    "${worker_mount[@]}" \
    "$(<"$scratch/image")" /input.json --trace-output /output/trace.json "${worker_args[@]}" >/dev/null || target_status=$?
if (( target_status == 0 )); then
    if outcome=$(timeout --foreground --kill-after=5s "$budget" docker wait "$target_container"); then
        if [[ "$outcome" =~ ^(0|[1-9][0-9]{0,2})$ ]] && (( outcome <= 255 )); then
            target_status=$outcome
        else
            printf 'Docker did not report a valid Target exit status.\n' >&2
            target_status=1
        fi
    else
        target_status=$?
        # Waiting for the Docker client does not stop the container itself.
        if ! docker stop --timeout 3 "$target_container" >/dev/null; then
            printf 'Graceful Target stop was not confirmed.\n' >&2
        fi
    fi
    docker logs "$target_container" || true
    if ! docker rm --force "$target_container" >/dev/null; then
        printf 'Target cleanup was not confirmed.\n' >&2
        if (( target_status == 0 )); then
            target_status=1
        fi
    fi
fi

# The sandbox belongs to the task. End it before keeping the Workbench open.
worker_status=0
if [[ -n "$worker_pid" ]]; then
    stop_worker || worker_status=$?
    if (( worker_status != 0 )); then
        printf 'Sandbox cleanup after replay failed for %s-shell (exit %s).\n' \
            "$project" "$worker_status" >&2
    fi
fi

trace_status=0
if [[ -n "$trace_output" && ( "$target_status" -eq 0 || -f "$scratch/output/trace.json" ) ]]; then
    uv run --no-project --no-env-file python - \
        "$scratch/output/trace.json" "$provenance" "$scratch/models.json" "$scratch/image" "$trace_output" <<'PY' || trace_status=$?
import json
import os
import sys
from pathlib import Path

trace_path, provenance_path, models_path, image_path, output = map(Path, sys.argv[1:])
trace = json.loads(trace_path.read_text(encoding="utf-8"))
trace["workload"] = json.loads(provenance_path.read_text(encoding="utf-8"))
trace["runtime"]["model_digests"] = json.loads(models_path.read_text(encoding="utf-8"))
trace["runtime"]["image"] = image_path.read_text(encoding="utf-8").strip()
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
if (( worker_status != 0 )); then
    exit "$worker_status"
fi
if [[ -n "$journal_output" ]]; then
    exit 0
fi

printf 'Open %s/workspace and enter this Journal read token.\n%s\n' "$journal_url" "$MEMSCOPE_READ_TOKEN"
printf 'Press Ctrl+C to stop the demo and discard its temporary data.\n'
wait "$server_pid"
