# The account is delivered once over private stdin after Docker inspection.
# Keep it in the disposable state filesystem, outside the project.
set -eu
/bin/sh /usr/local/bin/memscope-analyst-verify provider
umask 077
IFS= read -r size
head -c "$size" > /state/auth.json
test "$(wc -c </state/auth.json)" -eq "$size"
sed '/^\[mcp_servers/,$d' /etc/memscope/codex.toml > /state/config.toml
# Network namespace contains loopback only. This tunnel can reach the
# host-owned HTTPS allowlist and has no route to the application.
busybox nc -lk -s 127.0.0.1 -p 9180 -e /usr/bin/nc -U /run/memscope/provider.sock &
export HTTPS_PROXY=http://127.0.0.1:9180
export https_proxy="$HTTPS_PROXY"
# The buffered login reader has exited. It cannot consume an RPC frame.
printf R
exec /opt/codex/bin/codex-app-server --strict-config --listen stdio:// \
    -c 'project_doc_max_bytes=0' -c 'skills.include_instructions=false' \
    -c 'features.image_generation=false' -c 'features.memories=false' \
    -c 'features.multi_agent=false' -c 'features.multi_agent_v2=false' \
    -c 'features.hooks=false' -c 'features.external_agent_memory_import=false'
