# M6 knowledge base and M6i ingestion: one image per module (Guide Section 4.4). Build from the repository root:
#   docker build -f services/kb/Dockerfile -t kb:<commit-sha> .
FROM python:3.12.8-slim-bookworm AS build
WORKDIR /app
COPY requirements.txt requirements-kb.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt \
    && pip install --no-cache-dir --prefix=/install -r requirements-kb.txt

FROM python:3.12.8-slim-bookworm
# Patch OS packages: the pinned base image lags behind Debian security fixes (Trivy gate).
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY schemas/ ./schemas/
COPY services/ ./services/
COPY config/ ./config/
COPY rubrics/ ./rubrics/
COPY alembic.ini ./
USER app
ENV PYTHONUNBUFFERED=1 LOG_JSON=true
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"
CMD ["uvicorn", "services.kb.main:app", "--host", "0.0.0.0", "--port", "8000"]
