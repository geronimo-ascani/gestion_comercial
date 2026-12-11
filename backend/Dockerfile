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

# `--proxy-headers` viene activo por defecto, pero sin `--forwarded-allow-ips`
# uvicorn solo confía en 127.0.0.1/::1 y `request.client.host` queda como la IP
# privada del balanceador de Render (10.x). Eso hacía que el límite de intentos
# de login/registro/recuperación fuera compartido entre todos los usuarios y que
# la auditoría guardara la IP del proxy. Se confían solo los rangos privados del
# balanceador: `*` es inseguro porque uvicorn tomaría el primer valor de
# X-Forwarded-For, que lo controla el cliente.
#
# Un único worker: los workers de email y MercadoPago son hilos del proceso.
# Render inyecta PORT; en local cae en 8000.
CMD fastapi run app/main.py --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --forwarded-allow-ips="10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
