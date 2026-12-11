ARG REFERENCE_IMAGE
FROM ${REFERENCE_IMAGE}

COPY __init__.py entry.py gateway_entry.py /opt/target/qualification/
ENV HOME=/work
ENTRYPOINT ["/opt/target/.venv/bin/python", "-B", "-u", "-m", "qualification.gateway_entry"]
