FROM ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff AS uv
FROM python:3.14.10-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/target
ENV UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/target UV_PROJECT_ENVIRONMENT=/opt/target/.venv
COPY python/sdk/ ./python/sdk/
COPY examples/conversation-agent/pyproject.toml examples/conversation-agent/uv.lock ./examples/conversation-agent/
RUN uv sync --project examples/conversation-agent --locked --no-dev --no-install-project --no-editable --no-cache
COPY benchmarks/__init__.py benchmarks/inputs.py ./benchmarks/
COPY examples/conversation-agent/run.py ./run.py
COPY examples/conversation-agent/model-profile.json ./model-profile.json
COPY examples/conversation-agent/replay/ ./replay/
ENTRYPOINT ["/opt/target/.venv/bin/python", "run.py"]
