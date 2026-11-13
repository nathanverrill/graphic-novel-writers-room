# Built from tools/ (tools/compose.yml): the Art Department borrows Sheets' image calls.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
FROM ${PYTHON_IMAGE}
RUN groupadd -g 1000 app && useradd -u 1000 -g app -m -s /usr/sbin/nologin app \
    && pip install --no-cache-dir boto3==1.43.126      # filesync.py: the folder kept in a bucket
WORKDIR /app
COPY filesync.py /app/
COPY sheets/sheets.py sheets/steps.txt sheets/steps-place.txt /app/sheets/
COPY art/server.py art/art.html /app/art/
RUN mkdir -p /app/art/data && chown -R app:app /app
# no key here: images are made through the app (ROOM_URL, set in tools/compose.yml)
ENV SHEETS_CODE=/app/sheets ART_DIR=/app/art/data PORT=8002 \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8002
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8002), 4)"
CMD ["python3", "art/server.py"]
