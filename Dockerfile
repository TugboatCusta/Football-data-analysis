FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY docker/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api/*.py api/
COPY --from=ui /ui/dist dist/
USER 10001
CMD ["uvicorn", "api.website:app", "--host", "0.0.0.0", "--port", "8080"]
