# Cloud Run Job: stuendlicher inkrementeller Vorlagen-Check ueber alle 9 Kommunen.
# Ersetzt die fruehere AWS-Lambda. Laeuft via Cloud Scheduler -> Run Jobs API.
FROM python:3.12-slim

WORKDIR /app

COPY pipeline/requirements.txt .
# tzdata: stellt die IANA-Zonen (Europe/Berlin) fuer zoneinfo bereit.
RUN pip install --no-cache-dir -r requirements.txt tzdata

# Nur die Python-Module aus pipeline/ (kein frontend/, keine DB, keine PDFs - s. .dockerignore).
COPY pipeline/*.py ./
# Die Ladezeit-Budgets des Kalttests (kalttest.py). Einzige Datei aus frontend/,
# die .dockerignore durchlässt; sie liegt im Image neben den .py.
COPY frontend/perf-budgets.json ./

ENV PYTHONUNBUFFERED=1

# Cloud Run Job laeuft das Kommando bis zum Ende und beendet sich dann.
CMD ["python", "scrape_incremental.py"]
