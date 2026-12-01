FROM python:3.14.10-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ORDERLINE_DATA_DIR=/data \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock ./
# The image runs the board (demo by default), the API and the text evaluation. The voice pipeline needs a GPU-capable
# host with Ollama and the speech models; run it from a checkout with `uv sync --extra voice` (see the README).
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project \
 && useradd --uid 10001 --create-home orderline && mkdir /data && chown orderline:orderline /data
COPY orderline ./orderline
COPY menus ./menus
COPY fixtures ./fixtures
USER orderline
EXPOSE 8170
# The app only answers hosts listed in ORDERLINE_ALLOWED_HOSTS (default 127.0.0.1,localhost), so probe 127.0.0.1.
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8170/health', timeout=2)"
CMD ["uvicorn", "orderline.app:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8170", "--no-proxy-headers", "--no-access-log"]
