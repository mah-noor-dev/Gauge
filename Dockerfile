FROM node:22-bookworm-slim AS frontend
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY examples/ /app/examples/
COPY --from=frontend /src/dist /app/frontend/dist
ENV PYTHONUNBUFFERED=1 GAUGE_DATA_DIR=/app/data
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]

FROM runtime AS generation
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libexpat1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements-generation.txt
CMD ["python","-m","app.generation_worker"]
