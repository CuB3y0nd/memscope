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
    printf 'Usage: %s [--analyst|--browser WEB_DIR|--continued-delivery|--observation|--profile-uses|--task-authentication|--protected-recall|--restored-gateway LLAMA_PORT]\n' "$0" >&2
    exit 2
}

web_dir="$repository/web/dist"
case "${1-}" in
    "") (( $# == 0 )) || usage ;;
    --browser)
        [[ $# == 2 && -f "$2/index.html" ]] || usage
        web_dir=$2
        ;;
    --analyst|--continued-delivery|--observation|--profile-uses|--task-authentication|--protected-recall)
        (( $# == 1 )) || usage
        ;;
    --restored-gateway)
        [[ $# -eq 2 && $2 =~ ^[0-9]{1,5}$ ]] || usage
        ;;
    *) usage ;;
esac
scratch=$(mktemp -d)
project="memscope-check-$(openssl rand -hex 6)"
export MEMSCOPE_POSTGRES_PASSWORD_FILE="$scratch/postgres-password"
export MEMSCOPE_POSTGRES_PORT=0
password=$(openssl rand -hex 16)
printf '%s\n' "$password" >"$MEMSCOPE_POSTGRES_PASSWORD_FILE"
compose=(docker compose --env-file /dev/null --project-directory . --file deploy/compose.yaml --project-name "$project")
server_pid=
first_restore_server_pid=
comparison_servers=()
bin_dir=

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
        "$scratch/memscope-capture.json" \
        "$scratch/memscope-native-write.json" "$scratch/recreated-registration.json" \
        "$scratch/check-id" "$scratch/run-check-event" "$scratch/compose.log" "$scratch/config.json" \
        "$scratch/analyst-host-canary" "$scratch/analyst-journal.sock" \
        "$scratch/restored-capture.json" "$scratch/restored-server.log" "$scratch/snapshot-event" \
        "$scratch/memory-diff-through"
    rm -rf -- "$scratch/comparison" "$scratch/check-mem0"
    rmdir -- "$scratch"
    if [[ -n "$bin_dir" ]]; then
        rm -f -- "$bin_dir"/memscope-{server,worker,investigation}
        rmdir -- "$bin_dir"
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
    uv run --no-project --no-env-file python - "$1" "$2" "$3" "${4:-both}" "${5:-partial}" <<'PY'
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
    "complete_context_mapping": sys.argv[5] == "complete",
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
write_capture_config "$capture_file" contract-source task-source both complete

# Only controlled native histories qualify for a comparison between a
# returned revision and a completed write. Reuse the same credentials.
revision_scope="$repository/tests/contracts/registration/revision-scope.json"
set_revision_profile() {
    uv run --no-project --no-env-file python - "$capture_file" "$1" "${2-}" <<'PY'
import json
import sys
from pathlib import Path

file = Path(sys.argv[1])
capture = json.loads(file.read_text(encoding="utf-8"))
observations = capture["backend_profile"]["observations"]
if sys.argv[2] == "qualified":
    observations.append("recall_revision")
else:
    observations.remove("recall_revision")
file.write_text(json.dumps(capture), encoding="utf-8")
PY
}

set_authentication() {
    uv run --no-project --no-env-file python - "$capture_file" "$1" "${2-}" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
config = json.loads(path.read_text(encoding="utf-8"))
config["execution_authentication"] = {
    "issuer": sys.argv[2],
    "method": "unix_peer_credentials",
}
if sys.argv[3]:
    config["execution_authentication"]["trusted_change_subject"] = sys.argv[3]
path.write_text(json.dumps(config), encoding="utf-8")
PY
}

start_postgres() {
    local attempt output
    for attempt in 1 2 3; do
        if "${compose[@]}" up --force-recreate --detach --wait --wait-timeout 45 postgres \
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
        "$bin_dir/memscope-server" --listen 127.0.0.1:0 --web-dir "$web_dir" --capture-config "$capture_file" \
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

seed_model_catalog() {
    "${compose[@]}" exec -T postgres psql -X -q -v ON_ERROR_STOP=1 -U memscope -d "$1" <<'SQL'
INSERT INTO codex_models (singleton, models) VALUES (true, '[
   {"model":"gpt-6.1-terra","label":"GPT-6.1 Terra","efforts":["low","medium","high"],"default_effort":"medium"},
   {"model":"account-test-model","label":"Account test model","efforts":["max","persistent"],"default_effort":"max"},
   {"model":"kimi-code/kimi-for-coding","label":"Kimi K2.8 Preview","efforts":["low","high","max"],"default_effort":"high"},
   {"model":"kimi-code/k3.1-pro","label":"Kimi K3.1 Pro","efforts":["low","high","max"],"default_effort":"high"}
]');
SQL
}

run_smoke() (
    local module=$1
    shift
    cd "$scratch"
    PYTHONOPTIMIZE=0 \
    PYTHONPATH="$repository/python/runner/src:$repository/tests/integration/journal:$repository${PYTHONPATH:+:$PYTHONPATH}" \
        uv run --no-project --no-env-file --python "$python_version" python -m "cases.$module" "$@"
)

verify_write_review() {
    "${compose[@]}" exec -T postgres createdb --username memscope check_settings
    start_server check_settings
    DATABASE_URL="$database_base/check_settings" run_smoke checks.management
    stop_server
    start_server check_settings --allow-write-review
    seed_model_catalog check_settings
    (
        cd "$scratch"
        MEM0_TELEMETRY=false MEM0_DIR="$scratch/check-mem0" DATABASE_URL="$database_base/check_settings" \
        PYTHONOPTIMIZE=0 PYTHONPATH="$repository/python/runner/src:$repository/tests/integration/journal:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m cases.checks.source_fidelity
    )
    [[ $("${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -At -U memscope -d check_settings -c \
        "SELECT count(*) = 2 AND count(DISTINCT definition_digest) = 1
         FROM check_bindings WHERE check_name = 'completes'") == t ]]
}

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
        write_capture_config "$capture" contract-source task-source both complete
        capture_file="$capture" server_log="$config_dir/${arm}.log" start_server "$database"
        comparison_servers+=("$server_pid")
        endpoints+=("$MEMSCOPE_URL" "$capture")
    done
    MEMSCOPE_URL="$origin" DATABASE_URL="$database_base/comparison_origin" \
        MEMSCOPE_CONTROL_DATABASE="$database_base/comparison_control" \
        MEMSCOPE_TREATMENT_DATABASE_URL="$database_base/comparison_treatment" \
        run_smoke experiments.comparison "${endpoints[@]}"
    comparison_servers=("${comparison_servers[@]:1}")
    stop_comparison_servers
    server_pid=$origin_pid
    export MEMSCOPE_URL="$origin"
}

if [[ "${1:-}" == --profile-uses ]]; then
    start_postgres
    # Profile the exact Core query in disposable storage without starting a
    # Target. Roll back the schema and data between the two distributions.
    for distribution in popular sparse; do
        {
            printf 'BEGIN;\n'
            cat crates/memscope-core/migrations/*.sql
            cat tests/integration/journal/scale/uses.sql
            printf '\nPREPARE page(text, text, bigint, bigint, bigint) AS\n'
            cat crates/memscope-core/src/evidence/uses/page.sql
            printf ';\n'
            cat <<'PLAN'
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) EXECUTE page('store', 'version-1', NULL, NULL, 21);
SET LOCAL plan_cache_mode = force_generic_plan;
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) EXECUTE page('store', 'version-1', NULL, NULL, 21);
ROLLBACK;
PLAN
        } | "${compose[@]}" exec -T postgres psql -X -q -v ON_ERROR_STOP=1 \
                -U memscope -d memscope -v distribution="$distribution" -v size=10000
    done
    exit 0
fi

# Use the same workspace feature set for the server and the rebuild test.
cargo build --locked --workspace
# Keep the serving process and later owner commands on the same build.
bin_dir=$(mktemp -d "$cargo_target/journal-bin.XXXXXX")
export MEMSCOPE_WORKER="$bin_dir/memscope-worker"
cp --reflink=auto -- "$cargo_target"/debug/memscope-{server,worker,investigation} "$bin_dir/"

# Only disposable stores under this test's exclusive control get a lifecycle.
register_store() {
    uv run --no-project --no-env-file python - "$1" "$2" <<'PY'
import json
import sys
import uuid

with open(sys.argv[2], "x", encoding="utf-8") as registration:
    json.dump({"native_scope": sys.argv[1], "scope_lifecycle": str(uuid.uuid4())}, registration)
PY
}

start_postgres
database_address=$("${compose[@]}" port postgres 5432)
database_base="postgresql://memscope:$password@$database_address"

if [[ "${1:-}" == --task-authentication ]]; then
    set_authentication local-entry
fi
if [[ "${1:-}" == --protected-recall ]]; then
    # One fresh lifetime per isolated restore. Only the guest writes to this
    # collection, and its scoped native credential cannot recreate it.
    revision_scope="$scratch/memscope-native-write.json"
    register_store cold_copy_control "$revision_scope"
    set_revision_profile qualified
    start_server memscope --native-write-registration "$revision_scope"
    (
        cd "$scratch"
        env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
            MEMSCOPE_CHECK_TARGET_DIR="$repository/target" \
            MEM0_TELEMETRY=false MEM0_DIR="$scratch" PYTHONOPTIMIZE=0 \
            PYTHONPATH="$repository/tests/integration/journal:$repository/examples/benchmark-agent:$repository/tests/integration:$repository/python/runner/src:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m runner.experiments.cold_copy --protected-recall
    )
    exit
fi
if [[ $# == 0 || "${1:-}" == --browser ]]; then
    set_revision_profile qualified
    start_server memscope --native-write-registration "$revision_scope"
else
    start_server memscope
fi
if [[ ${1:-} == --observation ]]; then
    (
        cd "$scratch"
        env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
            MEMSCOPE_CHECK_TARGET_DIR="$repository/target" \
            MEM0_TELEMETRY=false MEM0_DIR="$scratch" PYTHONOPTIMIZE=0 \
            DATABASE_URL="$database_base/memscope" \
            PYTHONPATH="$repository/examples/benchmark-agent:$repository/tests/integration:$repository/python/runner/src:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m runner.experiments.observation
    )
    # Continuous admission starts after arm two, leaving two sets of eligible results.
    for ((attempt = 0; attempt < 30; attempt++)); do
        counts=$("${compose[@]}" exec -T postgres psql -X -qAt -v ON_ERROR_STOP=1 -U memscope -d memscope -c \
            "SELECT (SELECT count(*) FROM journal_events),
                    (SELECT count(*) FROM check_attempts WHERE result IS NOT NULL),
                    (SELECT count(*) FROM journal_capture_gaps)")
        if [[ $counts == '900|200|0' ]]; then
            printf 'Verified 900 events, 200 checked task results and no gaps.\n'
            exit 0
        fi
        sleep 0.1
    done
    printf 'Unexpected observations, checked tasks or capture gaps: %s\n' "$counts" >&2
    exit 1
fi
if [[ ${1:-} == --analyst ]]; then
    cargo test --locked -p memscope-core --test analyst_stdio
    cargo build --locked -p memscope-server --example app-server-preflight
    DATABASE_URL="$database_base/memscope" \
        run_smoke analyst.probe "$repository/deploy/analyst/codex/compose.yaml" \
        "$cargo_target/debug/examples/app-server-preflight"
    stop_server
    write_capture_config "$capture_file" contract-source task-source both complete
    MEMSCOPE_TEST_APP_SERVER="$cargo_target/debug/examples/app-server-preflight" verify_write_review
    exit
fi
if [[ "${1:-}" == --task-authentication ]]; then
    PYTHONPATH="$PWD/python/sdk/src" run_smoke tasks.authenticated_replay
    exit
fi
if [[ "${1:-}" == --restored-gateway ]]; then
    first_origin=$MEMSCOPE_URL
    first_restore_server_pid=$server_pid
    server_pid=
    capture_file="$scratch/restored-capture.json"
    # The restored Benchmark Agent runs the same verified assembler as the control.
    write_capture_config "$capture_file" restored-backend restored-execution both complete
    restored_read_token=$(openssl rand -hex 18)
    "${compose[@]}" exec -T postgres createdb --username memscope restored
    MEMSCOPE_READ_TOKEN="$restored_read_token" server_log="$scratch/restored-server.log" start_server restored
    (
        cd "$scratch"
        env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
            MEMSCOPE_EVALUATION_DATABASE="$database_base/memscope" \
            MEMSCOPE_RESTORED_DATABASE="$database_base/restored" \
            MEMSCOPE_CHECK_TARGET_DIR="$repository/target" \
            MEMSCOPE_URL="$first_origin" MEMSCOPE_RESTORED_URL="$MEMSCOPE_URL" \
            MEMSCOPE_RESTORED_READ_TOKEN="$restored_read_token" \
            MEM0_TELEMETRY=false MEM0_DIR="$scratch" PYTHONOPTIMIZE=0 \
            PYTHONPATH="$repository/tests/integration/journal:$repository/examples/benchmark-agent:$repository/tests/integration:$repository/python/runner/src:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m runner.experiments.cold_copy --live-answer "$2"
    )
    exit
fi
if [[ "${1:-}" == --continued-delivery ]]; then
    export MEMSCOPE_QDRANT_PORT=0
    "${compose[@]}" up --detach qdrant
    qdrant_address=$("${compose[@]}" port qdrant 6333)
    export QDRANT_PORT=${qdrant_address##*:}
    curl --noproxy '*' --fail --silent --output /dev/null \
        --retry-all-errors --retry 20 --retry-delay 1 --max-time 2 \
        "http://127.0.0.1:$QDRANT_PORT/readyz"
    (
        cd "$scratch"
        env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
            MEM0_TELEMETRY=false PYTHONOPTIMIZE=0 \
            PYTHONPATH="$repository/python/runner/src:$repository/tests/integration/journal:$repository/examples/benchmark-agent:$repository" \
            uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
            python -m cases.capture.continued_delivery
    )
    exit
fi
run_smoke capture.observations
run_smoke capture.write_links
run_smoke memory.deletions
run_smoke tasks.start
run_smoke tasks.business_time
DATABASE_URL="$database_base/memscope" run_smoke memory.snapshots
run_smoke workbench.mcp
run_smoke workbench.browser_session
run_smoke experiments.non_interference
if [[ "${1:-}" == --browser ]]; then
    seed_model_catalog memscope
    PYTHONPATH="$repository/python/sdk/src" run_smoke workbench.setup connect
    MEMSCOPE_TEST_TRACE_CAPTURE="$capture_file" pnpm --dir web test:e2e
fi
run_smoke tasks.coverage
PYTHONPATH="$PWD/python/sdk/src" run_smoke capture.content
run_smoke memory.version_uses
run_smoke memory.diff
if [[ "${1:-}" == --browser ]]; then
    run_smoke memory.session_lineage "$revision_scope"
    MEMSCOPE_TEST_SESSION_LINEAGE=1 pnpm --dir web test:e2e --grep 'follows a cross-session memory fault'
fi
run_smoke memory.observed_head
run_smoke capture.source_scopes
PYTHONPATH="$PWD/python/sdk/src" run_smoke capture.delivery
run_smoke capture.producer_coverage
run_smoke tasks.history
if [[ "${1:-}" == --browser ]]; then
    export MEMSCOPE_TEST_CHECK_FILE="$scratch/check-id"
    export MEMSCOPE_TEST_RUN_CHECK_FILE="$scratch/run-check-event"
    export MEMSCOPE_TEST_SNAPSHOT_EVENT="$scratch/snapshot-event"
fi
DATABASE_URL="$database_base/memscope" run_smoke checks.selection
DATABASE_URL="$database_base/memscope" run_smoke workbench.findings
DATABASE_URL="$database_base/memscope" run_smoke checks.state
DATABASE_URL="$database_base/memscope" run_smoke checks.memory_context
DATABASE_URL="$database_base/memscope" run_smoke checks.continuous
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
"${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U memscope -d memscope <<'SQL'
WITH released AS (
    DELETE FROM content_refs WHERE field = 'memory_body'
     AND event_id = '00000000-0000-4000-8000-0000000000d1'
     RETURNING content_id
)
DELETE FROM content_objects USING released
WHERE content_objects.content_id = released.content_id;
SQL
run_smoke memory.diff released
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope search
set_revision_profile ordinary
start_server search
run_smoke memory.transitions denied
run_smoke memory.search
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope timeline
set_revision_profile qualified
start_server timeline --native-write-registration "$revision_scope"
run_smoke workbench.timeline
set_revision_profile ordinary
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope transitions
registration="$scratch/memscope-native-write.json"
register_store version-collection "$registration"
if register_store version-collection "$registration" 2>/dev/null; then
    printf '%s\n' 'An existing native write registration was overwritten.' >&2
    exit 1
fi
set_authentication local-entry billing-maintainer
start_server transitions --native-write-registration "$registration"
run_smoke memory.transitions "$registration"
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_TRANSITION=1 pnpm --dir web test:e2e --grep 'verified previous version'
fi
stop_server

# Protection requires the qualified recall profile as well as the writer lifecycle.
"${compose[@]}" exec -T postgres createdb --username memscope protected_transitions
set_revision_profile qualified
start_server protected_transitions --native-write-registration "$registration"
(
    cd "$scratch"
    DATABASE_URL="$database_base/protected_transitions" MEMSCOPE_NATIVE_REGISTRATION="$registration" \
    PYTHONOPTIMIZE=0 PYTHONPATH="$repository/python/runner/src:$repository/tests/integration/journal:$repository" \
        uv run --project "$repository/examples/benchmark-agent" --locked --no-env-file \
        python -m cases.checks.state_transition "$registration"
)
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_STATE_TRANSITION=1 pnpm --dir web test:e2e --grep 'uses the shared trigger editor'
fi
stop_server
set_revision_profile ordinary

start_server transitions --native-write-registration "$registration"
stop_server

recreated="$scratch/recreated-registration.json"
register_store version-collection "$recreated"
if start_server transitions --native-write-registration "$recreated" >/dev/null; then
    printf '%s\n' 'The Journal unexpectedly accepted a recreated native scope.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

if start_server search --native-write-registration "$registration" >/dev/null; then
    printf '%s\n' 'An existing ordinary Journal unexpectedly accepted a new write scope.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

DATABASE_URL="$database_base/memscope" \
    cargo test --locked -p memscope-core --lib --test journal --test experiment -- --ignored

set_authentication local-entry
if start_server search >/dev/null; then
    printf '%s\n' 'An existing Journal unexpectedly accepted a new authentication grant.' >&2
    exit 1
fi
grep -Fq 'observation sources do not match the local Journal' "$scratch/server.log"
stop_server

"${compose[@]}" exec -T postgres createdb --username memscope authenticated
start_server authenticated
run_smoke tasks.identity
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

# The published comparison owns its own check approvals and origin Journal.
"${compose[@]}" exec -T postgres createdb --username memscope comparison_origin
write_capture_config "$capture_file" contract-source task-source both complete
start_server comparison_origin
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_COMPARISON_FILE="$scratch/comparison/finding" verify_comparison
    MEMSCOPE_TEST_COMPARISON=$(<"$scratch/comparison/finding") pnpm --dir web test:e2e --grep 'persisted comparison'
else
    verify_comparison
fi
stop_server

verify_write_review
if [[ "${1:-}" == --browser ]]; then
    MEMSCOPE_TEST_CHECKS=1 MEMSCOPE_TEST_USAGE_CAPTURE="$capture_file" pnpm --dir web test:e2e --grep 'manages a completion check|opens Checks after signing in|authors a registered check|attributable Codex cost'
fi
stop_server

if [[ "${1:-}" == --browser ]]; then
    "${compose[@]}" exec -T postgres createdb --username memscope sdk_backend
    write_capture_config "$capture_file" contract-source task-source backend complete
    start_server sdk_backend
    PYTHONPATH="$repository/python/sdk/src" run_smoke workbench.setup verify-backend
    stop_server

    "${compose[@]}" exec -T postgres createdb --username memscope sdk_setup
    write_capture_config "$capture_file" contract-source task-source execution complete
    start_server sdk_setup
    PYTHONPATH="$repository/python/sdk/src" DATABASE_URL="$database_base/sdk_setup" run_smoke workbench.setup
    MEMSCOPE_TEST_SETUP_CAPTURE="$capture_file" pnpm --dir web test:e2e --grep 'opens Settings after the SDK connects'
    stop_server
fi
