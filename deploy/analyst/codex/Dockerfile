# The upstream standalone package includes the helpers for its pinned protocol.
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf AS codex
RUN set -eu; \
    case "$(apk --print-arch)" in \
        x86_64) digest=eb6161821238c5ca8f70887c413956303a52f711fb2fb2751b4d6af684a25c88 ;; \
        aarch64) digest=c63a80d00ff7705cbda229c9859544c0b0635ab7c25f09c70c0161989f76c4d7 ;; \
        *) printf 'Unsupported Codex package architecture\n' >&2; exit 1 ;; \
    esac; \
    archive="codex-app-server-package-$(apk --print-arch)-unknown-linux-musl.tar.gz"; \
    wget -q "https://github.com/openai/codex/releases/download/rust-v0.179.0/$archive" -O "/tmp/$archive"; \
    printf '%s  %s\n' "$digest" "/tmp/$archive" | sha256sum -c -; \
    mkdir /opt/codex; \
    tar -xzf "/tmp/$archive" -C /opt/codex; \
    rm "/tmp/$archive"

FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
RUN apk add --no-cache netcat-openbsd=1.234.1-r0 && mkdir /run/memscope
COPY --from=codex /opt/codex /opt/codex
RUN ln -s /opt/codex/codex-resources/bwrap /usr/local/bin/bwrap
COPY codex/codex.toml /etc/memscope/codex.toml
COPY verify-isolation.sh /usr/local/bin/memscope-analyst-verify
COPY codex/entrypoint.sh /usr/local/bin/memscope-analyst-entrypoint
ENV CODEX_HOME=/state HOME=/state
USER 65532:65532
WORKDIR /work
ENTRYPOINT ["/usr/local/bin/memscope-analyst-entrypoint"]
