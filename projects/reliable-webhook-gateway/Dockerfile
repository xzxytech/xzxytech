FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home gateway \
    && mkdir -p /app/data && chown -R gateway /app
USER gateway
ENV HOST=0.0.0.0 PORT=8080 DB_PATH=/app/data/gateway.db
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
CMD ["python", "-m", "reliable_webhook_gateway"]
