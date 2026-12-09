# Verify the offline Analyst runtime

Run the preflight from a Linux host with a local Docker Engine, the Compose plugin, and the repository's pinned Rust and uv tooling. The Engine must be local so it can mount the preflight's Unix socket. On Ubuntu, install Docker Engine and Compose using the official instructions. The container supplies Codex App Server and its bundled `bwrap`. The build downloads the official standalone package for the image architecture and validates its SHA-256 checksum. [Install Docker on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Codex 0.174.0 release](https://github.com/openai/codex/releases/tag/rust-v0.174.0) · [Development tools](../CONTRIBUTING.md)

```sh
./scripts/check journal --analyst
```

The command starts a disposable Journal on a temporary loopback port. The offline Analyst container uses standard input and output for App Server control. It has a read-only root filesystem, a dedicated non-root identity, bounded temporary storage and process resources, and no network interfaces besides loopback. Its only host mount during the App Server check is a private Unix socket. The host connector holds the Journal read credential and forwards only MCP discovery and the argument-free `list_sources` call.

The preflight verifies that the container cannot see a host canary file, a Docker control socket, or the Journal read credential. It checks the effective network, capability, privilege, and seccomp settings and compares authorized `list_sources` output with the same Journal's HTTP response. It also checks an unauthorized HTTP MCP request, a rejected tool, an extra argument, and an oversized socket frame. The command removes the container and disposable database when it finishes. [Preflight implementation](../tests/integration/journal/cases/analyst/probe.py)

The image uses pinned Alpine 3.24 and keeps the complete upstream standalone package. The x86-64 package download is 143,851,459 bytes. Docker's local x86-64 image history reports about 379 MB of uncompressed layers, with about 369 MB from upstream Codex. The build also pins the upstream arm64 checksum. The local check passed on x86-64 Linux with rootless Docker Engine 29.9 and Compose 5.6. CI checks a GitHub-hosted Ubuntu 24.04 runner with Docker already installed. Installing and running from a clean Ubuntu VM and testing arm64 require separate runs. [Ubuntu-hosted preflight workflow](../.github/workflows/analyst.yml)

## Interpret the nested sandbox result

App Server initialization and a host-authorized MCP call work in the offline container independently of the command sandbox. The preflight separately asks bundled `bwrap` to create namespaces for `/bin/true`. On the tested rootless Engine, this probe reported a namespace denial even though a user namespace could be created directly on the host. Docker's default seccomp policy can deny namespace setup. Ubuntu's host-side user namespace policy can also affect it. The probe reports the outcome and keeps the host and container policies in force. [Docker seccomp](https://docs.docker.com/engine/security/seccomp/) · [Ubuntu user namespace policy](https://docs.docker.com/engine/security/rootless/troubleshoot/) · [Codex Linux sandbox](https://github.com/openai/codex/blob/main/codex-rs/linux-sandbox/README.md)

The offline profile exercises source discovery with a temporary, read-only Thread and keeps shell tools, provider access, and automatic memory disabled. Enabling model Turns requires separate acceptance for credentials, provider egress, evidence authorization, and resource controls. [Analyst integration issue](https://github.com/CuB3y0nd/memscope/issues/9)
