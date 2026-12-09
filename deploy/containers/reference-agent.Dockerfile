FROM ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff AS uv
FROM python:3.14.10-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/target
ENV UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/target UV_PROJECT_ENVIRONMENT=/opt/target/.venv
COPY python/sdk/ ./python/sdk/
COPY examples/reference-agent/pyproject.toml examples/reference-agent/uv.lock ./examples/reference-agent/
RUN uv sync --project examples/reference-agent --locked --no-dev --no-install-project --no-editable --no-cache
COPY benchmarks/__init__.py ./benchmarks/
COPY benchmarks/inputs/ ./benchmarks/inputs/
COPY examples/reference-agent/run.py ./run.py
COPY examples/reference-agent/model-profile.json ./model-profile.json
COPY examples/reference-agent/replay/ ./replay/
ENTRYPOINT ["/opt/target/.venv/bin/python", "run.py"]
