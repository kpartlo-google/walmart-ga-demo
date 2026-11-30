FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_SYSTEM_PYTHON=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    MCP_TRANSPORT=sse

WORKDIR /app

RUN groupadd --system --gid 10001 appuser && \
    useradd --system --uid 10001 --gid appuser --create-home --shell /usr/sbin/nologin appuser && \
    pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
COPY walmart_ops_mcp ./walmart_ops_mcp

RUN uv pip install --system --no-cache ".[bigquery]" && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["python", "-m", "walmart_ops_mcp.server", "--transport", "sse", "--port", "8080", "--host", "0.0.0.0"]
