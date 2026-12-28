FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf AS download
RUN set -eu; \
    case "$(apk --print-arch)" in \
        x86_64) architecture=x64; digest=6c2beb8e2c9aa8f5e98e5d0aca1be6e760a489943ad859946ae5bb61939210f6 ;; \
        aarch64) architecture=arm64; digest=1a404e7b5918590c03454d99b323cdffb8334752fef20bee955000f7dbf557e3 ;; \
        *) printf 'Unsupported Kimi Code architecture\n' >&2; exit 1 ;; \
    esac; \
    wget -q "https://code.kimi.com/kimi-code/binaries/2.11.0/kimi-code-linux-$architecture" -O /kimi; \
    printf '%s  %s\n' "$digest" /kimi | sha256sum -c -; \
    chmod 755 /kimi

FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libstdc++6 netcat-openbsd socat \
    && rm -rf /var/lib/apt/lists/* && mkdir -p /run/memscope
COPY --from=download /kimi /usr/local/bin/kimi
COPY verify-isolation.sh /usr/local/bin/memscope-analyst-verify
COPY kimi/policy.toml /etc/kimi/code/policy.toml
RUN chmod 0644 /etc/kimi/code/policy.toml
COPY kimi/config.toml kimi/tui.toml kimi/mcp.json kimi/investigator.md kimi/reviewer.md /etc/memscope/
COPY kimi/entrypoint.sh /usr/local/bin/memscope-kimi-entrypoint
ENV KIMI_CODE_HOME=/state HOME=/state
USER 65532:65532
WORKDIR /work
ENTRYPOINT ["/bin/sh", "/usr/local/bin/memscope-kimi-entrypoint"]
