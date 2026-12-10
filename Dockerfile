# Stage 1: Build frontend
FROM node:20-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --silent
COPY frontend/ ./
RUN npm run build

# Stage 2: Python runtime
FROM python:3.11-slim
WORKDIR /app
# libatomic1 is required by Playwright's bundled Node driver on slim images
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates libatomic1 \
    && rm -rf /var/lib/apt/lists/*
# Install dependencies before copying the code so code changes don't redo this slow layer.
# The stub package lets the editable install resolve; the real code is copied in below.
COPY pyproject.toml README.md ./
RUN mkdir aicmo && touch aicmo/__init__.py \
    && pip install --no-cache-dir -e ".[all]"
# Chromium + its system libraries: used by the crawler and the LinkedIn carousel PDF.
# Fail the build if this breaks instead of shipping an image without a browser.
RUN playwright install --with-deps chromium \
    && (crawl4ai-setup || true)
COPY aicmo aicmo
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist
VOLUME ["/data"]
ENV AICMO_DB_PATH=/data/data.db
ENV AICMO_WEB_HOST=0.0.0.0
EXPOSE 8080
CMD ["aicmo-web"]
