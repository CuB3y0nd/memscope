#!/bin/sh
set -eu
/bin/sh /usr/local/bin/memscope-analyst-verify provider
umask 077
mkdir /state/credentials /state/skills
cp /etc/memscope/config.toml /state/config.toml
cp /etc/memscope/tui.toml /state/tui.toml
export KIMI_CODE_NO_AUTO_UPDATE=1 KIMI_CODE_REGION_MARKER=off
for name in config tui; do
    diagnostics=$(kimi doctor "$name" "/state/$name.toml" 2>&1)
    printf '%s\n' "$diagnostics" >&2
    printf '%s\n' "$diagnostics" | grep -q 'All checked config files are valid.'
done

IFS= read -r model
IFS= read -r effort
IFS= read -r size
case "$model" in kimi-code/k3.1-pro|kimi-code/kimi-for-coding) ;; *) exit 1 ;; esac
case "$effort" in low|high|max) ;; *) exit 1 ;; esac
head -c "$size" > /state/credentials/kimi-code.json
test "$(wc -c </state/credentials/kimi-code.json)" -eq "$size"
export KIMI_MODEL_THINKING_EFFORT="$effort"
agent=reviewer
if [ -S /run/memscope/journal.sock ]; then
    agent=investigator
    cp /etc/memscope/mcp.json /state/mcp.json
fi
socat TCP4-LISTEN:9180,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/run/memscope/provider.sock &
export HTTPS_PROXY=http://127.0.0.1:9180
export https_proxy="$HTTPS_PROXY"
kimi --model "$model" --agent-file "/etc/memscope/$agent.md" \
    --skills-dir /state/skills --output-format stream-json --prompt --stdin \
    > /state/events.jsonl

# Frame only this session's events and usage. The host rechecks both caps.
limit=2097152
set -- /state/sessions/*/*/agents/main/wire.jsonl
test "$#" -eq 1
test -f "$1"
events_size=$(wc -c </state/events.jsonl)
wire_size=$(wc -c <"$1")
test "$events_size" -le "$limit"
test "$wire_size" -le "$limit"
printf '%s\n' "$events_size"
cat /state/events.jsonl "$1"
