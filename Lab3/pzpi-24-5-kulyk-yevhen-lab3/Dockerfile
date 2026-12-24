FROM python:3.13-slim AS base
WORKDIR /srv
# Версія утиліт pg_dump і pg_restore збігається з версією сервера PostgreSQL 17.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini .
COPY migrations migrations
COPY app app

FROM base AS test
COPY requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests tests
CMD ["pytest", "-v"]

FROM base AS production
RUN useradd --system reservewatch \
    && mkdir -p data/backups data/certificates \
    && chown -R reservewatch data
USER reservewatch
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli ensure-certificate localhost && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
