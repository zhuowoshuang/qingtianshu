FROM python:3.11.9-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    QINGSHU_DATA_DIR=/data \
    HERMES_ENABLED=false \
    PATH=/app/.venv/bin:$PATH

WORKDIR /app

RUN groupadd --system qingshu \
    && useradd --system --gid qingshu --home-dir /app qingshu \
    && mkdir -p /data \
    && chown -R qingshu:qingshu /app /data

COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv==0.8.24 \
    && uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY scripts ./scripts
COPY ["lao-li-trader-perspective(1)", "./lao-li-trader-perspective(1)"]
COPY ["tacily-ai搜索", "./tacily-ai搜索"]
RUN uv sync --frozen --no-dev \
    && chown -R qingshu:qingshu /app

USER qingshu

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
