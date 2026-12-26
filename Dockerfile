# Tableraid as one container: builds the web page, then runs the server that serves both the
# page and the game's API. See docs/HOSTING.md.

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    TABLERAID_SAVE_DIR=/data/saves \
    TABLERAID_LOG_DIR=/data/logs \
    TABLERAID_LOGS_PER_PLAYER=30
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY api/ api/
COPY encounters/ encounters/
COPY heroes/ heroes/
COPY items/ items/
COPY --from=frontend /frontend/dist frontend/dist

# Games in progress, and fights to replay. Mount a persistent disk at /data to keep them across deploys.
RUN mkdir -p /data/saves

EXPOSE 8000
# One process only: live games are in its memory. Hosts that pick the port set PORT.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
