FROM python:3.13.7-slim@sha256:5f55cdf0c5d9dc1a415637a5ccc4a9e18663ad203673173b8cda8f8dcacef689 AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY alembic.ini seed_demo.py ./
COPY migrations ./migrations
COPY src ./src
COPY tests ./tests
EXPOSE 8000
CMD ["sh", "-ec", "alembic upgrade head && exec uvicorn src.main:app --host 0.0.0.0 --port 8000 --workers 1"]

# The test runner: the app plus test-only packages (compose service `tests`).
FROM app AS tests
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt && pip check

# The default target is the app itself.
FROM app
