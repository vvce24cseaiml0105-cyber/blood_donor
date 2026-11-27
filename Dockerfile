# Container for Google Cloud Run (served through Firebase Hosting).
# Build:  docker build -t blood-donor-finder .
# Local:  docker run -p 8080:8080 --env-file .env -e DB_HOST=host.docker.internal blood-donor-finder
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    APP_ENV=production

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0

COPY . .

# Train the federated model once at build time, so every container starts
# with a ready forecast (Cloud Run's disk is temporary).
RUN python -c "from federated.server import run_federated_training; run_federated_training(log=lambda m: None)"

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

# Cloud Run sends traffic to $PORT. 1 worker x 8 threads suits Cloud Run's per-request scaling.
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 60 "app:create_app()"
