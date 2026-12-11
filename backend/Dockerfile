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

# `--proxy-headers` viene activo por defecto. El peer real de la aplicación es
# el sidecar local de Render (127.0.0.1), así que sin `--forwarded-allow-ips`
# uvicorn no reescribe y `request.client.host` queda en loopback. Se confían el
# sidecar y los rangos privados del balanceador; nunca `*`, porque uvicorn
# tomaría el primer valor de X-Forwarded-For, que la infraestructura antepone
# desde el propio cliente. La IP real del cliente se resuelve de todas formas en
# `app/core/cliente_ip.py` a partir de `CF-Connecting-IP`, que Cloudflare firma
# y no se puede falsificar; este valor es solo el respaldo.
#
# Un único worker: los workers de email y MercadoPago son hilos del proceso.
# Render inyecta PORT; en local cae en 8000.
CMD fastapi run app/main.py --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --forwarded-allow-ips="127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
