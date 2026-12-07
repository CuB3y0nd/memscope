#!/usr/bin/env bash
# Run one prepared input in a container. The trusted launcher owns the services.
set -euo pipefail
umask 077

input=$1
provenance=$2
budget=$3
trace_output=${4:-}
cd "$(dirname "$0")/../.."
project="memscope-benchmark-$(openssl rand -hex 6)"
scratch=$(mktemp -d)
password_file="$scratch/postgres-password"
database_password=$(openssl rand -hex 16)
printf '%s\n' "$database_password" >"$password_file"
server_pid=
compose() {
    MEMSCOPE_POSTGRES_PASSWORD_FILE="$password_file" \
        docker compose --project-directory . --file deploy/compose.yaml --project-name "$project" "$@"
}
cleanup() {
    local replay_status=$? compose_status=0 scratch_status=0
    docker rm --force "$project-target" >/dev/null 2>&1 || true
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
curl --noproxy '*' --fail --silent --show-error "$ollama_url/api/tags" >"$scratch/model-tags.json"
uv run --no-project --no-env-file python -c '
import json
import sys

with open("examples/conversation-agent/model-profile.json", encoding="utf-8") as source:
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

pnpm --dir web install --frozen-lockfile
pnpm --dir web build
cargo build --locked -p memscope-server

# Supply the image builder with repository code and lock files only.
tar -cf - deploy/containers/conversation-agent.Dockerfile \
    examples/conversation-agent/pyproject.toml examples/conversation-agent/uv.lock \
    examples/conversation-agent/run.py examples/conversation-agent/model-profile.json \
    examples/conversation-agent/replay/*.py \
    python/sdk/pyproject.toml python/sdk/src/memscope/*.py python/sdk/src/memscope/py.typed \
    benchmarks/__init__.py benchmarks/inputs.py \
    | docker build --iidfile "$scratch/image" --file deploy/containers/conversation-agent.Dockerfile -

compose up --detach --wait --wait-timeout 45
database_address=$(compose port postgres 5432)
qdrant_address=$(compose port qdrant 6333)
export DATABASE_URL="postgresql://memscope:$database_password@$database_address/memscope"
export MEMSCOPE_INGEST_TOKEN="$(openssl rand -hex 18)"
export MEMSCOPE_EXECUTION_TOKEN="$(openssl rand -hex 18)"
export MEMSCOPE_READ_TOKEN="${MEMSCOPE_READ_TOKEN:-$(openssl rand -hex 18)}"
export MEMSCOPE_LISTEN="127.0.0.1:$port"
export MEMSCOPE_URL="http://$MEMSCOPE_LISTEN"
export MEMSCOPE_SOURCE_ID="$project-backend"
export MEMSCOPE_EXECUTION_SOURCE_ID="$project-execution"
export MEMSCOPE_WEB_DIR=web/dist
export OLLAMA_URL="$ollama_url"
export QDRANT_PORT="${qdrant_address##*:}"

wait_http() {
    curl --noproxy '*' --fail --silent --show-error --retry 15 \
        --retry-connrefused --retry-delay 1 --max-time 2 "$1" >/dev/null
}

wait_http "http://$qdrant_address/readyz"
target/debug/memscope-server serve >"$scratch/server.log" 2>&1 &
server_pid=$!
if ! wait_http "$MEMSCOPE_URL/v1/health" || ! kill -0 "$server_pid" 2>/dev/null; then
    cat "$scratch/server.log" >&2
    exit 1
fi

mkdir "$scratch/output"
runtime_user="$(id -u):$(id -g)"
if [[ $(docker info --format '{{json .SecurityOptions}}') == *name=rootless* ]]; then
    runtime_user=0:0
fi
target_status=0
timeout "$budget" docker run --rm --name "$project-target" --network host --read-only \
    --user "$runtime_user" --cap-drop ALL --security-opt=no-new-privileges \
    --tmpfs /tmp:rw,nodev,nosuid,size=512m \
    --env HOME=/tmp --env MEM0_DIR=/tmp/mem0 --env MEM0_TELEMETRY=false \
    --env MEMSCOPE_URL --env MEMSCOPE_SOURCE_ID --env MEMSCOPE_INGEST_TOKEN \
    --env MEMSCOPE_EXECUTION_SOURCE_ID --env MEMSCOPE_EXECUTION_TOKEN \
    --env OLLAMA_URL --env QDRANT_PORT \
    --mount "type=bind,source=$input,target=/input.json,readonly" \
    --mount "type=bind,source=$scratch/output,target=/output" \
    "$(<"$scratch/image")" /input.json --trace-output /output/trace.json || target_status=$?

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

if (( target_status != 0 )); then
    exit "$target_status"
fi
if (( trace_status != 0 )); then
    exit "$trace_status"
fi

printf 'Open %s and enter this read token.\n%s\n' "$MEMSCOPE_URL" "$MEMSCOPE_READ_TOKEN"
printf 'Press Ctrl+C to stop the demo and discard its temporary data.\n'
wait "$server_pid"
