# LogPulse in one container: the JSON API (logpulse/api/web.py) + the built React site (web/), on the frozen
# per-system bundles. Data, models and raw archives are mounted read-only by docker-compose.yml; nothing is baked in.

# Stage 1: build the React site
FROM node:20-alpine AS site
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# Stage 2: the Python app
FROM python:3.12-slim
# lightgbm needs the OpenMP runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LOGPULSE_HOST=0.0.0.0 LOGPULSE_RAW=/raw
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY logpulse/ logpulse/
COPY knowledge/ knowledge/
COPY docs/demo_examples.json docs/demo_examples.json
COPY --from=site /web/dist web/dist
RUN useradd --create-home --uid 1000 app && mkdir -p runs data artifacts && chown app runs
USER app
EXPOSE 8010
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/api/health', timeout=4)"
CMD ["python", "-m", "logpulse.api.web"]
