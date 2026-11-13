# The room's image: app code and its dependencies. Data (data/: worlds, logs, state, debug) is mounted.
# Pinned by digest so two builds a week apart are the same; bump it on purpose.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

FROM ${PYTHON_IMAGE} AS deps
COPY requirements.txt /tmp/requirements.txt
# locked with hashes (requirements.in -> requirements.txt, see docs/plans/containers-refactor.md)
RUN pip install --no-cache-dir --require-hashes --prefix=/install -r /tmp/requirements.txt

FROM ${PYTHON_IMAGE}
# cairo and a comic font: the renderer draws the lettering layer over the art (app/render.py)
RUN apt-get update && apt-get install -y --no-install-recommends libcairo2 fonts-comic-neue \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 1000 app && useradd -u 1000 -g app -m -s /usr/sbin/nologin app
COPY --from=deps /install /usr/local
WORKDIR /app
COPY --chown=app:app . .
RUN mkdir -p data/worlds data/logs data/state data/debug && chown -R app:app /app
ARG GIT_SHA=
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 GIT_SHA=${GIT_SHA}
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=6 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
