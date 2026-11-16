# One image for the stack's Python services (KAN-51): the model router, the dashboard and the knowledge
# MCP endpoint. docker-compose.yml picks the command per service. Build context: the repo root, filtered by
# the root .dockerignore (an allowlist: no .env, no runs/, no weights, no tests).
#
#   docker compose build            # from the repo root
#
# The base image is pinned to an exact version; bump PYTHON_IMAGE deliberately, not by pulling a moving tag.
ARG PYTHON_IMAGE=python:3.12.12-slim-bookworm
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app:/app/runtime

WORKDIR /app

# Requirements first, so a code change doesn't reinstall them. The dashboard also imports understanding/
# (Session review) and artifacts/ (post-mortems, generated scripts), which need nothing beyond contracts.
COPY capture/requirements.txt capture/requirements.txt
COPY runtime/requirements.txt runtime/requirements.txt
COPY knowledge/requirements.txt knowledge/requirements.txt
RUN pip install -r capture/requirements.txt -r runtime/requirements.txt -r knowledge/requirements.txt

# A fixed non-root user. Named volumes take the ownership of these folders on first use.
RUN groupadd --gid 1000 autodocs \
 && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin autodocs \
 && mkdir -p /data/router /data/knowledge /data/cache /data/settings /data/sessions /data/documents \
 && chown -R autodocs:autodocs /data

COPY contracts/ contracts/
COPY capture/ capture/
COPY runtime/ runtime/
COPY knowledge/ knowledge/
COPY web/ web/
COPY understanding/ understanding/
COPY artifacts/ artifacts/
COPY data/samples/ data/samples/
COPY deploy/healthcheck.py /usr/local/bin/autodocs-healthcheck.py

USER autodocs
