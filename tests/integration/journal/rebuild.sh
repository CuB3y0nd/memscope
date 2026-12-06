#!/usr/bin/env bash
# Verify a rebuild using a disposable PostgreSQL project with no web server.
set -euo pipefail
umask 077

cd "$(dirname "$0")/../../.."
scratch=$(mktemp -d)
project="memscope-rebuild-$(openssl rand -hex 6)"
export MEMSCOPE_POSTGRES_PASSWORD_FILE="$scratch/postgres-password"
export MEMSCOPE_POSTGRES_PORT=0
password=$(openssl rand -hex 16)
printf '%s\n' "$password" > "$MEMSCOPE_POSTGRES_PASSWORD_FILE"
compose=(docker compose --file compose.yaml --project-name "$project")

cleanup() {
    "${compose[@]}" down --volumes
    unlink "$MEMSCOPE_POSTGRES_PASSWORD_FILE"
    rmdir "$scratch"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

"${compose[@]}" up --detach --wait --wait-timeout 45 postgres
address=$("${compose[@]}" port postgres 5432)
DATABASE_URL="postgresql://memscope:$password@$address/memscope" \
    cargo test --locked -p memscope-core --test rebuild -- --ignored
