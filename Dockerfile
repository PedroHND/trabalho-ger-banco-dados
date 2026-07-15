# =============================================================================
# Dockerfile - Data Mart Dengue (Trabalho de Integração de Dados - COM11014)
# =============================================================================

# ---- Stage 1: build das dependências (algumas libs do pysus compilam código C) ----
FROM python:3.11-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        g++ \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# ---- Stage 2: imagem final, enxuta ----
FROM python:3.11-slim

WORKDIR /app

# copia só as dependências já instaladas (sem gcc/build-essential)
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH \
    PYTHONUNBUFFERED=1

# copia o código do projeto
COPY src/ ./src/
COPY sql/ ./sql/
COPY docs/ ./docs/
COPY entrypoint.sh .

RUN chmod +x entrypoint.sh && mkdir -p data/bronze data/silver data/gold

ENTRYPOINT ["./entrypoint.sh"]
