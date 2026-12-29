# One container runs both servers. Visitors reach only the web app, which passes /api on to the data service.
FROM node:24-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build && npm prune --omit=dev

FROM python:3.14-slim
WORKDIR /app
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=web /app/web ./web
# If a download fails the build fails, so the host keeps serving the last good version.
RUN python -m scripts.init_db && python -m scripts.ingest && rm -rf data/raw data/clean
ENV HCI_READ_ONLY=true
# Stops when either server stops, so the host restarts both.
CMD ["bash", "-c", "python scripts/run_api.py & node web/node_modules/next/dist/bin/next start web -H 0.0.0.0 -p ${PORT:-3000} & wait -n"]
