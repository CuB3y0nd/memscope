#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."
compose_project="memscope-demo-$(openssl rand -hex 6)"
compose() {
    MEMSCOPE_POSTGRES_PASSWORD_FILE="$password_file" \
        docker compose --file compose.yaml --project-name "$compose_project" "$@"
}

# Use Compose's dotenv interpolation for both the containers and the launcher.
password_file=/dev/null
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
        and ollama.scheme in {"http", "https"}
        and ollama.hostname in {"127.0.0.1", "localhost", "::1"}
        and ollama.username is None
        and ollama.port != 0
        and ollama.path in {"", "/"}
        and not (ollama.query or ollama.fragment)
    )
except ValueError:
    valid = False
if not valid:
    sys.exit("Set MEMSCOPE_PORT to a valid port and OLLAMA_URL to a loopback origin.")
print(port)
print(ollama.geturl().rstrip("/"))
')
{
    IFS= read -r port
    IFS= read -r ollama_url
} <<< "$settings"
export OLLAMA_URL="$ollama_url"
curl --noproxy '*' --fail --silent --show-error "$OLLAMA_URL/api/tags" >/dev/null

pnpm --dir web install --frozen-lockfile
pnpm --dir web build
cargo build --locked -p memscope-server
uv sync --project examples/customer-support --locked

database_password=$(openssl rand -hex 16)
scratch=$(mktemp -d)
password_file="$scratch/postgres-password"
(umask 077 && printf '%s\n' "$database_password" > "$password_file")
server_pid=
cleanup() {
    if [[ -n "$server_pid" ]]; then kill "$server_pid" 2>/dev/null || true; fi
    compose down --volumes
    rm -rf -- "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

compose up --detach --wait --wait-timeout 45
database_address=$(compose port postgres 5432)
qdrant_address=$(compose port qdrant 6333)
export DATABASE_URL="postgresql://memscope:$database_password@$database_address/memscope"
export QDRANT_PORT="${qdrant_address##*:}"
export MEMSCOPE_INGEST_TOKEN="$(openssl rand -hex 18)"
export MEMSCOPE_READ_TOKEN="$(openssl rand -hex 18)"
export MEMSCOPE_LISTEN="127.0.0.1:$port"
export MEMSCOPE_URL="http://$MEMSCOPE_LISTEN"
export MEMSCOPE_WEB_DIR=web/dist
export MEM0_TELEMETRY=false
export MEM0_DIR="$scratch/mem0"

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
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
    -u DATABASE_URL -u MEMSCOPE_READ_TOKEN \
    uv run --project examples/customer-support --locked --no-sync examples/customer-support/main.py "$@"

printf 'Open %s and enter this read token.\n%s\n' "$MEMSCOPE_URL" "$MEMSCOPE_READ_TOKEN"
printf 'Press Ctrl+C to stop the demo and discard its temporary data.\n'
wait "$server_pid"
