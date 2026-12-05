FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# uv solo se usa para instalar/ejecutar; no queda como dependencia de la app.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app

EXPOSE 8000

# Un único worker: los workers de email y MercadoPago son hilos del proceso.
# Render inyecta PORT; en local cae en 8000.
CMD fastapi run app/main.py --host 0.0.0.0 --port ${PORT:-8000} --workers 1
