# Single-container multi-stage Dockerfile for Hugging Face Docker Spaces (port 7860)

FROM node:22-alpine AS frontend-builder
WORKDIR /frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci

COPY frontend/tsconfig.json frontend/vite.config.ts frontend/index.html ./
COPY frontend/src ./src
RUN npm run build

FROM python:3.12.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    DEMO_TENANT_SLUG=nile-dental \
    DATABASE_URL=sqlite+aiosqlite:////tmp/omniclinic.db \
    REDIS_URL= \
    LLM_PROVIDER=auto \
    CORS_ORIGINS=https://anastamer-omniclinic-ai.static.hf.space,https://huggingface.co,https://omniclinic-app-production.up.railway.app,http://localhost:5173 \
    OUTBOUND_DELIVERY_ENABLED=false \
    TELEGRAM_POLLING_ENABLED=false

WORKDIR /app

COPY backend/pyproject.toml ./
RUN pip install --upgrade pip && pip install . "aiosqlite>=0.20.0,<1.0.0"

COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/app ./app
COPY infrastructure/hf_space/hf_init_db.py ./hf_init_db.py
COPY infrastructure/hf_space/hf_server.py ./hf_server.py
COPY --from=frontend-builder /frontend/dist /app/static_frontend

RUN useradd -m -u 1000 user && chown -R user:user /app
USER user

EXPOSE 7860

CMD ["sh", "-c", "python /app/hf_init_db.py && uvicorn hf_server:app --host 0.0.0.0 --port ${PORT:-7860}"]
