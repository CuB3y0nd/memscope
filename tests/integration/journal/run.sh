#!/usr/bin/env bash
# Run the Journal suite with disposable storage and a temporary loopback listener.
set -euo pipefail
umask 077

cd "$(dirname "$0")/../../.."
repository=$PWD
cargo_target=${CARGO_TARGET_DIR:-"$repository/target"}
if [[ "$cargo_target" != /* ]]; then
    cargo_target="$repository/$cargo_target"
fi
python_version=$(<.python-version)
usage() {
    printf 'Usage: %s [--analyst|--browser|--continued-delivery|--task-authentication|--restored-gateway LLAMA_PORT|--restored-verification LLAMA_PORT PLAN OUTPUT|--capture-history INPUT OUTPUT|--timed-history INPUT SCHEDULE OUTPUT|--prepare-repair PLAN OUTPUT|--repair-probe LLAMA_PORT PLAN PREPARED VARIANT OUTPUT|--snapshot-benchmark INPUT REFERENCE REPORT [--journal PATH] [--review PATH]]\n' "$0" >&2
    exit 2
}

case "${1-}" in
    "") (( $# == 0 )) || usage ;;
    --analyst|--browser|--continued-delivery|--task-authentication)
        (( $# == 1 )) || usage
        ;;
    --restored-gateway)
        [[ $# -eq 2 && $2 =~ ^[0-9]{1,5}$ ]] || usage
        ;;
    --restored-verification)
        [[ $# -eq 4 && $2 =~ ^[0-9]{1,5}$ && $3 == /* && $4 == /* ]] || usage
        ;;
    --repair-probe)
        [[ $# -eq 6 && $2 =~ ^[0-9]{1,5}$ && $3 == /* && $4 == /* && $5 =~ ^(original|variant)$ && $6 == /* ]] || usage
        ;;
    --timed-history)
        [[ $# -eq 4 && $2 == /* && $3 == /* && $4 == /* ]] || usage
        ;;
    --capture-history|--prepare-repair)
        [[ $# -eq 3 && $2 == /* && $3 == /* ]] || usage
        ;;
    --snapshot-benchmark)
        [[ $# -ge 4 && $2 == /* && $3 == /* && $4 == /* ]] || usage
        ;;
    *) usage ;;
esac
scratch=$(mktemp -d)
review_fixture="$scratch/browser-review.json"
project="memscope-check-$(openssl rand -hex 6)"
export MEMSCOPE_POSTGRES_PASSWORD_FILE="$scratch/postgres-password"
export MEMSCOPE_POSTGRES_PORT=0
password=$(openssl rand -hex 16)
printf '%s\n' "$password" >"$MEMSCOPE_POSTGRES_PASSWORD_FILE"
compose=(docker compose --env-file /dev/null --project-directory . --file deploy/compose.yaml --project-name "$project")
server_pid=
first_restore_server_pid=
comparison_servers=()
cli_dir=

stop_server() {
    if [[ -n "$server_pid" ]]; then
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
        server_pid=
    fi
}

cleanup() {
    stop_server
    stop_comparison_servers
    server_pid=$first_restore_server_pid
    stop_server
    "${compose[@]}" down --volumes
    rm -f -- "$MEMSCOPE_POSTGRES_PASSWORD_FILE" "$scratch/server.log" \
        "$scratch/memscope-capture.json" "$review_fixture" \
        "$scratch/memscope-native-write.json" "$scratch/recreated-registration.json" \
        "$scratch/check-id" "$scratch/run-check-event" "$scratch/compose.log" "$scratch/config.json" \
        "$scratch/analyst-host-canary" "$scratch/analyst-journal.sock" \
        "$scratch/restored-capture.json" "$scratch/restored-server.log" "$scratch/snapshot-event"
    rm -rf -- "$scratch/comparison"
    rmdir -- "$scratch"
    if [[ -n "$cli_dir" ]]; then
        rm -f -- "$cli_dir/memscope"
        rmdir -- "$cli_dir"
    fi
}

stop_comparison_servers() {
    local process
    for process in "${comparison_servers[@]}"; do
        kill "$process" 2>/dev/null || true
        wait "$process" 2>/dev/null || true
    done
    comparison_servers=()
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

export MEMSCOPE_READ_TOKEN="$(openssl rand -hex 18)"
capture_file="$scratch/memscope-capture.json"
write_capture_config() {
    uv run --no-project --no-env-file python - "$1" "$2" "$3" "${4:-both}" <<'PY'
import json
import secrets
import sys
from pathlib import Path

Path(sys.argv[1]).write_text(json.dumps({
    "sdk": {
        "token": secrets.token_urlsafe(24),
        "sources": sys.argv[4],
    },
    "execution_capture": dict.fromkeys(("input", "output", "request"), sys.argv[4] == "both"),
    "backend_profile": json.loads(Path("examples/benchmark-agent/memory-profile.json").read_text()),
    "complete_context_mapping": sys.argv[3] == "task-source",
    "backend": {
        "id": sys.argv[2],
        "ingest_token": secrets.token_urlsafe(24),
    },
    "execution": {
        "id": sys.argv[3],
        "ingest_token": secrets.token_urlsafe(24),
    },
}), encoding="utf-8")
PY
}
write_capture_config "$capture_file" contract-source task-source

set_authentication() {
    uv run --no-project --no-env-file python - "$capture_file" "$1" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
config = json.loads(path.read_text(encoding="utf-8"))
config["execution_authentication"] = {
    "issuer": sys.argv[2],
    "method": "unix_peer_credentials",
}
path.write_text(json.dumps(config), encoding="utf-8")
PY
}

start_store() {
    local service=$1 attempt output
    for attempt in 1 2 3; do
        if "${compose[@]}" up --force-recreate --detach --wait --wait-timeout 45 "$service" \
            >"$scratch/compose.log" 2>&1; then
            return
        fi
        output=$(<"$scratch/compose.log")
        printf '%s\n' "$output" >&2
        # Rootless Docker can choose a host port already occupied by another process.
        case "$output" in
            *"bind: address already in use"*|*"port is already allocated"*) ;;
            *) return 1 ;;
        esac
    done
    return 1
}

start_server() {
    local database=$1
    shift
    local attempt url
    local log=${server_log:-"$scratch/server.log"}
    : >"$log"
    DATABASE_URL="$database_base/$database" \
        "$memscope_cli" serve --listen 127.0.0.1:0 --capture-config "$capture_file" \
        "$@" >"$log" 2>&1 &
    server_pid=$!
    for ((attempt = 0; attempt < 100; attempt++)); do
        url=$(awk '/^MemScope listening on / { print $4; exit }' "$log")
        if [[ -n "$url" ]]; then
            export MEMSCOPE_URL="$url"
            return
        fi
        if ! kill -0 "$server_pid" 2>/dev/null; then
            break
        fi
        sleep 0.1
    done
    cat "$log" >&2
    return 1
}

run_smoke() (
    local module=$1
    shift
    cd "$scratch"
    PYTHONOPTIMIZE=0 \
    PYTHONPATH="$repository/tests/integration/journal:$repository${PYTHONPATH:+:$PYTHONPATH}" \
        uv run --no-project --no-env-file --python "$python_version" python -m "cases.$module" "$@"
)

verify_comparison() {
    local origin=$MEMSCOPE_URL origin_pid=$server_pid arm database capture config_dir
    local -a endpoints=()
    config_dir="$scratch/comparison"
    mkdir -- "$config_dir"
    # The primary Workbench stays running while each disposable arm has an
    # independent Journal and an unrelated pair of fixture credentials.
    comparison_servers+=("$origin_pid")
    for arm in control treatment; do
        database="comparison_${arm}"
        "${compose[@]}" exec -T postgres createdb --username memscope "$database"
        capture="$config_dir/${arm}.json"
        write_capture_config "$capture" contract-source task-source
        capture_file="$capture" server_log="$config_dir/${arm}.log" start_server "$database"
        comparison_servers+=("$server_pid")
        endpoints+=("$MEMSCOPE_URL" "$capture")
    done
    MEMSCOPE_URL="$origin" DATABASE_URL="$database_base/comparison_origin" \
        MEMSCOPE_CONTROL_DATABASE="$database_base/comparison_control" \
        MEMSCOPE_TREATMENT_DATABASE_URL="$database_base/comparison_treatment" \
        run_smoke queries.experiments "${endpoints[@]}"
    comparison_servers=("${comparison_servers[@]:1}")
    stop_comparison_servers
    server_pid=$origin_pid
    export MEMSCOPE_URL="$origin"
}

# Use the same workspace feature set for the server and the rebuild test.
cargo build --locked --workspace
# Keep the serving process and later owner commands on the same build.
cli_dir=$(mktemp -d "$cargo_target/journal-cli.XXXXXX")
memscope_cli="$cli_dir/memscope"
export MEMSCOPE_CLI="$memscope_cli"
cp --reflink=auto -- "$cargo_target/debug/memscope" "$memscope_cli"
start_store postgres
database_address=$("${compose[@]}" port postgres 5432)
database_base="postgresql://memscope:$password@$database_address"

if [[ "${1:-}" == --task-authentication ]]; then
    set_authentication local-entry
fi
start_server memscope
if [[ ${1:-} == --analyst ]]; then
    cargo test --locked -p memscope-core --test analyst_stdio
    cargo build --locked -p memscope-core --example app-server-preflight
    DATABASE_URL="$database_base/memscope" \
        run_smoke analyst.probe "$repository/deploy/analyst/compose.yaml" \
        "$cargo_target/debug/examples/app-server-preflight"
    exit
fi
if [[ "${1:-}" == --task-authentication ]]; then
    PYTHONPATH="$PWD/python/sdk/src" run_smoke ingest.authenticated_replay
    exit
fi
if [[ "${1:-}" == --restored-gateway || "${1:-}" == --restored-verification || "${1:-}" == --repair-probe ]]; then
    first_origin=$MEMSCOPE_URL
    first_restore_server_pid=$server_pid
    server_pid=
    capture_file="$scratch/restored-capture.json"
    write_capture_config "$capture_file" restored-backend restored-execution
    restored_read_token=$(openssl rand -hex 18)
    "${compose[@]}" exec -T postgres createdb --username memscope restored
    MEMSCOPE_READ_TOKEN="$restored_read_token" server_log="$scratch/restored-server.log" start_server restored
    module=runner.experiments.cold_copy
    args=(--live-answer "$2")
    if [[ $1 == --restored-verification ]]; then
        module=runner.experiments.experiment
        args=("$2" "$3" "$4")
    elif [[ $1 == --repair-probe ]]; then
        module=runner.probes.compare
        args=("${@:2}")
    fi
    (
        cd "$scratch"
        env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
            MEMSCOPE_EVALUATION_DATABASE="$database_base/memscope" \
            MEMSCOPE_RESTORED_DATABASE="$database_base/restored" \
            MEMSCOPE_CHECK_TARGET_DIR="$repository/target" \
            MEMSCOPE_URL="$first_origin" MEMSCOPE_RESTORED_URL="$MEMSCOPE_URL" \
            MEMSCOPE_RESTORED_READ_TOKEN="$restored_read_token" \
            MEM0_TELEMETRY=false MEM0_DIR="$scratch" PYTHONOPTIMIZE=0 \
            PYTHONPATH="$repository/tests/integration/journal:$repository/examples/benchmark-agent:$repository/examples/benchmark-agent/tools:$repository/tests/integration:$repository/python/runner/src:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m "$module" "${args[@]}"
    )
    exit
fi
if [[ "${1:-}" == --continued-delivery || "${1:-}" == --snapshot-benchmark || "${1:-}" == --capture-history || "${1:-}" == --timed-history || "${1:-}" == --prepare-repair ]]; then
    export MEMSCOPE_QDRANT_PORT=0
    start_store qdrant
    qdrant_address=$("${compose[@]}" port qdrant 6333)
    export QDRANT_PORT=${qdrant_address##*:}
    curl --noproxy '*' --fail --silent --output /dev/null \
        --retry-all-errors --retry 20 --retry-delay 1 --max-time 2 \
        "http://127.0.0.1:$QDRANT_PORT/readyz"
    if [[ $1 != --continued-delivery ]]; then
        module=cases.queries.snapshot_replay
        if [[ $1 == --capture-history ]]; then
            module=runner.probes.history
        elif [[ $1 == --timed-history ]]; then
            module=runner.discovery.live
        elif [[ $1 == --prepare-repair ]]; then
            module=runner.probes.intervention
        fi
        (
            cd "$scratch"
            env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
                DATABASE_URL="$database_base/memscope" \
                MEM0_TELEMETRY=false MEM0_DIR="$scratch" PYTHONOPTIMIZE=0 \
                PYTHONPATH="$repository/tests/integration/journal:$repository/examples/benchmark-agent:$repository/examples/benchmark-agent/tools:$repository/tests/integration:$repository" \
                uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
                python -m "$module" "${@:2}"
        )
        exit
    fi
    (
        cd "$scratch"
        env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
            MEM0_TELEMETRY=false PYTHONOPTIMIZE=0 \
            PYTHONPATH="$repository/tests/integration/journal:$repository/examples/benchmark-agent:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m cases.ingest.continued_delivery
    )
    exit
fi
run_smoke ingest.observations
run_smoke ingest.operations
run_smoke ingest.deletions
run_smoke ingest.task_starts
run_smoke queries.business_time
DATABASE_URL="$database_base/memscope" run_smoke ingest.snapshots
run_smoke queries.mcp
run_smoke queries.browser_session
DATABASE_URL="$database_base/memscope" MEMSCOPE_TEST_REVIEW="$review_fixture" run_smoke queries.reviews
run_smoke queries.non_interference
if [[ "${1:-}" == --browser ]]; then
    PYTHONPATH="$repository/python/sdk/src" run_smoke queries.setup connect
    DATABASE_URL="$database_base/memscope" MEMSCOPE_TEST_REVIEW="$review_fixture" pnpm --dir web test:e2e
fi
run_smoke queries.run_coverage
PYTHONPATH="$PWD/python/sdk/src" run_smoke ingest.content
run_smoke queries.version_uses
run_smoke queries.observed_head
run_smoke ingest.source_scopes
run_smoke ingest.transitions denied
PYTHONPATH="$PWD/python/sdk/src" run_smoke ingest.delivery
run_smoke ingest.producer_coverage
run_smoke queries.run_history
if [[ "${1:-}" == --browser ]]; then
    export MEMSCOPE_TEST_CHECK_FILE="$scratch/check-id"
    export MEMSCOPE_TEST_RUN_CHECK_FILE="$scratch/run-check-event"
    export MEMSCOPE_TEST_SNAPSHOT_EVENT="$scratch/snapshot-event"
fi
DATABASE_URL="$database_base/memscope" run_smoke queries.checks
DATABASE_URL="$database_base/memscope" run_smoke queries.findings
DATABASE_URL="$database_base/memscope" run_smoke queries.snapshot_checks
DATABASE_URL="$database_base/memscope" run_smoke queries.memory_context
DATABASE_URL="$database_base/memscope" run_smoke queries.continuous_checks
if [[ "${1:-}" == --browser ]]; then
    DATABASE_URL="$database_base/memscope" \
        MEMSCOPE_TEST_CHECK=$(<"$MEMSCOPE_TEST_CHECK_FILE") \
        MEMSCOPE_TEST_RUN_CHECK=$(<"$MEMSCOPE_TEST_RUN_CHECK_FILE") \
        pnpm --dir web test:e2e --grep 'persisted check|approved reference from an observed task|persisted finding'
    MEMSCOPE_TEST_SNAPSHOT=$(<"$MEMSCOPE_TEST_SNAPSHOT_EVENT") pnpm --dir web test:e2e --grep 'checks an approved state snapshot'
    rm -f -- "$MEMSCOPE_TEST_SNAPSHOT_EVENT"
    rm -f -- "$MEMSCOPE_TEST_CHECK_FILE"
fi
if [[ "${1:-}" == --browser ]]; then
    # Simulate offline removal only in this disposable Journal. Retain the
    # event and version for the ordinary write and imported snapshot.
    "${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U memscope -d memscope <<'SQL'
WITH released AS (
    DELETE FROM content_refs WHERE field = 'memory_body'
     AND event_id IN ('00000000-0000-4000-8000-000000000071', '446aed3d-606d-4e8b-a0df-c1e45765f901')
     RETURNING content_id
)
DELETE FROM content_objects USING released
WHERE content_objects.content_id = released.content_id;
SQL
    MEMSCOPE_TEST_RELEASED=1 pnpm --dir web test:e2e --grep 'unavailable body'
fi
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope search
start_server search
run_smoke queries.search
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope timeline
start_server timeline
run_smoke queries.timeline
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope transitions
registration="$scratch/memscope-native-write.json"
"$memscope_cli" native-write-scope prepare version-collection --output "$registration"
if "$memscope_cli" native-write-scope prepare version-collection --output "$registration" 2>/dev/null; then
    printf '%s\n' 'An existing native write registration was overwritten.' >&2
    exit 1
fi
start_server transitions --native-write-registration "$registration"
run_smoke ingest.transitions "$registration"
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_TRANSITION=1 pnpm --dir web test:e2e --grep 'verified previous version'
fi
stop_server

start_server transitions --native-write-registration "$registration"
stop_server

recreated="$scratch/recreated-registration.json"
"$memscope_cli" native-write-scope prepare version-collection --output "$recreated"
if start_server transitions --native-write-registration "$recreated" >/dev/null; then
    printf '%s\n' 'The Journal unexpectedly accepted a recreated native scope.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

if start_server memscope --native-write-registration "$registration" >/dev/null; then
    printf '%s\n' 'An existing ordinary Journal unexpectedly accepted a new write scope.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

DATABASE_URL="$database_base/memscope" \
    cargo test --locked -p memscope-core --lib --test rebuild --test capture_reconciliation --test experiment -- --ignored

set_authentication local-entry
if start_server memscope >/dev/null; then
    printf '%s\n' 'An existing Journal unexpectedly accepted a new authentication grant.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope authenticated
start_server authenticated
run_smoke ingest.task_authentication
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_AUTHENTICATION=1 pnpm --dir web test:e2e --grep 'authenticated caller'
fi
stop_server

start_server authenticated
stop_server
set_authentication different-entry
if start_server authenticated >/dev/null; then
    printf '%s\n' 'The Journal unexpectedly accepted a different authentication issuer.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

# The published comparison owns its own rule approvals and origin Journal.
"${compose[@]}" exec -T postgres createdb --username memscope comparison_origin
write_capture_config "$capture_file" contract-source task-source
start_server comparison_origin
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_COMPARISON_FILE="$scratch/comparison/finding" verify_comparison
    MEMSCOPE_TEST_COMPARISON=$(<"$scratch/comparison/finding") pnpm --dir web test:e2e --grep 'persisted comparison'
else
    verify_comparison
fi
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope rule_editor
start_server rule_editor
run_smoke queries.rule_management
[[ $("${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -At -U memscope -d rule_editor -c \
    "SELECT count(*) = 2 AND count(DISTINCT source_digest) = 1
     FROM rule_bindings WHERE rule_name = 'completes'") == t ]]
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_RULE_EDITOR=1 pnpm --dir web test:e2e --grep 'manages a public rule|opens the rule editor after signing in'
fi
stop_server

if [[ "${1:-}" == --browser ]]; then
    "${compose[@]}" exec -T postgres createdb --username memscope sdk_backend
    write_capture_config "$capture_file" contract-source task-source backend
    start_server sdk_backend
    PYTHONPATH="$repository/python/sdk/src" run_smoke queries.setup verify-backend
    stop_server

    "${compose[@]}" exec -T postgres createdb --username memscope sdk_setup
    write_capture_config "$capture_file" contract-source task-source execution
    start_server sdk_setup
    PYTHONPATH="$repository/python/sdk/src" DATABASE_URL="$database_base/sdk_setup" run_smoke queries.setup
    MEMSCOPE_TEST_SETUP_CAPTURE="$capture_file" pnpm --dir web test:e2e --grep 'opens Setup after the SDK connects'
    stop_server
fi
