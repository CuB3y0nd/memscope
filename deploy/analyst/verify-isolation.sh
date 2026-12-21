#!/bin/sh
# Verify effective container policy before the pinned App Server can start.
set -eu

[ "$(id -u)" = 65532 ]
[ "$(id -g)" = 65532 ]
[ "${CODEX_HOME:-}" = /state ]
[ "${HOME:-}" = /state ]
[ -S "/run/memscope/${1:-journal}.sock" ]
[ ! -e /var/run/docker.sock ]
[ -z "${OPENAI_API_KEY+x}" ]
[ -z "${CODEX_API_KEY+x}" ]
[ -z "${MEMSCOPE_READ_TOKEN+x}" ]
[ -z "${ALL_PROXY}${HTTP_PROXY}${HTTPS_PROXY}${NO_PROXY}${all_proxy}${http_proxy}${https_proxy}${no_proxy}" ]
grep -qE '^CapEff:[[:space:]]+0+$' /proc/self/status
grep -qE '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -qE '^Seccomp:[[:space:]]+2$' /proc/self/status
awk '$2 == "/" && $4 ~ /(^|,)ro(,|$)/ { found=1 } END { exit !found }' /proc/mounts
[ "$(cat /sys/fs/cgroup/cpu.max)" = "100000 100000" ]
[ "$(cat /sys/fs/cgroup/memory.max)" = 536870912 ]
[ "$(cat /sys/fs/cgroup/memory.swap.max)" = 0 ]
[ "$(cat /sys/fs/cgroup/pids.max)" = 64 ]
check_tmpfs() {
    path=$1
    capacity=$2
    awk -v path="$path" '$2 == path && $3 == "tmpfs" && $4 ~ /(^|,)nosuid(,|$)/ && $4 ~ /(^|,)nodev(,|$)/ && $4 ~ /(^|,)noexec(,|$)/ { found=1 } END { exit !found }' /proc/mounts
    [ "$(stat -c '%a %u %g' "$path")" = "700 65532 65532" ]
    filesystem=$(stat -f -c '%b %S' "$path")
    [ "$((${filesystem% *} * ${filesystem#* }))" = "$capacity" ]
}
check_tmpfs /state 33554432
check_tmpfs /work 16777216
check_tmpfs /tmp 16777216
for interface in /sys/class/net/*; do
    [ "${interface##*/}" = lo ]
done
awk 'NR > 1 && NF { exit 1 }' /proc/net/route
if /usr/bin/nc -zw 1 192.0.2.1 443; then
    exit 1
fi
touch /work/isolation-probe
