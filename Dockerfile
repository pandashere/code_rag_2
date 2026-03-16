FROM node:22-alpine AS dashboard-build
WORKDIR /app/dashboard
COPY dashboard/package.json dashboard/package-lock.json* ./
RUN npm install --no-fund --no-audit
COPY dashboard .
RUN npm run build

FROM python:3.10-slim AS api-runtime
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir .
COPY . .
COPY --from=dashboard-build /app/dashboard/dist ./dashboard/dist
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
