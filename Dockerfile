# Image for the framework API, the sample app and the demo flow (one image, three commands).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/bits
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app ./app
COPY sample_app ./sample_app
COPY scripts ./scripts
COPY tests ./tests
COPY pytest.ini pyproject.toml change.json ./
COPY docs/API.md docs/DATABASE.md ./docs/
COPY results/full-n30-s42/ ./results/full-n30-s42/

RUN useradd --create-home --uid 10001 bits && mkdir -p /data && chown bits /data
USER bits

ENV DB_PATH=/data/framework.db \
    VERSION_FILE=/data/current_version.txt \
    BACKUP_FILE=/data/previous_version.txt \
    VERSION_HISTORY_FILE=/data/version_history.txt

EXPOSE 8000 9000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
