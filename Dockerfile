FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev


FROM python:3.13-slim AS runtime

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv

COPY app/ .

ENV PATH="/app/.venv/bin:$PATH"

RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput -v0

CMD ["python", "-m", "forwarding.interface.listener"]


# Claude Code on its own stage: it depends only on the base image, so the cache keeps it across app changes.
FROM python:3.13-slim AS claude

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -fsSL https://claude.ai/install.sh | bash \
    && cp -L /root/.local/bin/claude /usr/local/bin/claude


# The summary worker also needs Claude Code (`claude -p`), about 300 MB, so only its image carries it.
FROM runtime AS worker

ENV DISABLE_AUTOUPDATER=1

COPY --from=claude /usr/local/bin/claude /usr/local/bin/claude


# Default target: the forwarder and web image, without Claude Code.
FROM runtime
