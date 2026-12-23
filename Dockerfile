FROM node:24-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit --fetch-retries=5
COPY frontend/ ./
RUN npm run build

FROM python:3.14-alpine AS backend
RUN pip install --no-cache-dir uv==0.14.0
WORKDIR /srv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.14-alpine
# age y pg_dump se usan en los respaldos (research.md R14)
RUN apk add --no-cache age postgresql18-client && adduser -D -H -u 10001 app \
  && install -d -o app -g app -m 700 /srv/evidence
WORKDIR /srv
COPY --from=backend /srv/.venv ./.venv
COPY backend/ ./
COPY --from=frontend /src/dist ./static
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 STATIC_DIR=/srv/static
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header", \
     "--timeout-graceful-shutdown", "3"]
