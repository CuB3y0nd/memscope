#!/bin/sh
set -eu

/bin/sh /usr/local/bin/memscope-analyst-verify
cp /etc/memscope/codex.toml /state/config.toml
exec /opt/codex/bin/codex-app-server --strict-config --listen stdio://
