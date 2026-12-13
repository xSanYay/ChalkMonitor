FROM node:22-bookworm-slim AS frontend-build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund
COPY frontend/ ./frontend/
COPY static/app.js ./static/app.js
RUN npm run build && test -s static/build/app.js

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py lesson_ui.py voice_quota.py ./
COPY static/ ./static/
COPY --from=frontend-build /app/static/build/ ./static/build/
USER 10001:10001
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080}"]
