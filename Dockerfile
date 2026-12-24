# 1) Compila o frontend
FROM node:24-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

# 2) API que também serve o frontend, na mesma origem
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY backend/requirements.txt .
# O pip sai da imagem: não é usado em execução e traz bibliotecas próprias.
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip
COPY backend/app ./app
COPY backend/data ./data
COPY --from=frontend /src/dist ./static
# Usuário sem privilégios; os arquivos pertencem ao root e são somente leitura para ele.
RUN useradd --system --no-create-home app
USER app
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips '*' --no-server-header"]
