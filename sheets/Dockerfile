# Built from the repo root (docker-compose.yml), so the root .dockerignore allow-list applies.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
FROM ${PYTHON_IMAGE}
RUN groupadd -g 1000 app && useradd -u 1000 -g app -m -s /usr/sbin/nologin app
WORKDIR /app
COPY sheets/sheets.py sheets/server.py sheets/steps.txt sheets/steps-place.txt sheets/README.md /app/sheets/
RUN mkdir -p /app/sheets/characters /app/data/worlds /app/secrets && chown -R app:app /app
ENV SHEETS_DIR=/app/sheets/characters MD_DIRS=/app/data/worlds SECRETS_FILE=/app/secrets/keys.json PORT=8001 \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8001
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8001), 4)"
CMD ["python3", "sheets/server.py"]
