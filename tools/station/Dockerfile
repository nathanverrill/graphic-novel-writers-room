# Built from tools/ (tools/compose.yml), with the tools' shared store.py and room.py.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
FROM ${PYTHON_IMAGE}
RUN groupadd -g 1000 app && useradd -u 1000 -g app -m -s /usr/sbin/nologin app \
    && pip install --no-cache-dir fastapi==0.115.6 uvicorn==0.34.0 boto3==1.43.126
WORKDIR /app
COPY store.py room.py station/app.py station/index.html ./
ENV PORT=8080 PYTHONUNBUFFERED=1
USER app
CMD exec uvicorn app:app --host 0.0.0.0 --port $PORT
