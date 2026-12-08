# One container: the API also serves the built web app.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY deploy/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app backend/app
COPY ml/reports ml/reports
COPY --from=web /web/dist frontend/dist
RUN useradd --system app && mkdir -p data/processed && chown app data/processed
USER app
# Self-service signup lets a visitor pick any role, approver included: off when deployed.
ENV PYTHONUNBUFFERED=1 COOKIE_SECURE=1 PORT=8000 SIGNUP=0
EXPOSE 8000
HEALTHCHECK CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health')"
CMD ["sh", "-c", "exec uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port $PORT"]
