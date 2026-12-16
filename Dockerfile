# syntax=docker/dockerfile:1
FROM python:3.14-slim AS builder

WORKDIR /app
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --prefix=/install -r requirements.txt


FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local
COPY relay relay
COPY migrations migrations

VOLUME /app/data
EXPOSE 8000

HEALTHCHECK --interval=30s CMD curl -fs http://localhost:8000/health || exit 1

CMD ["uvicorn", "relay.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
