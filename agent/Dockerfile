FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY agent/ /app/agent/

RUN mkdir -p /var/log/infrawatch

EXPOSE 9101

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:9101/healthz', timeout=3).status == 200 else 1)"

ENTRYPOINT ["python3", "-m", "agent.infrawatch_agent"]
CMD ["--config", "/app/agent/config.json"]
