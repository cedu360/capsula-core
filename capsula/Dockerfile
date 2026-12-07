# Nó do Capsula para rodar num servidor (Railway, VPS, qualquer lugar com Docker).
# Pasta raiz do build: capsula/  (a que tem este arquivo e o requirements.txt)
FROM python:3.12-slim

# zfec compila na instalação
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "uvicorn[standard]==0.40.0"

COPY setup.py .
COPY capsula ./capsula

# Tudo que o nó grava (chain, chaves da rede de teste, índices) fica em /data.
# Monte um VOLUME em /data: sem ele, a chain e as chaves somem a cada deploy.
ENV CAPSULA_HOME=/data \
    PYTHONUNBUFFERED=1

CMD ["sh", "-c", "python -m uvicorn capsula.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --h11-max-incomplete-event-size 262144"]
