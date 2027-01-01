# Montar a partir da pasta do projeto:  docker compose -f mini-servidor/docker-compose.yml up -d --build
FROM python:3.13-slim
RUN pip install --no-cache-dir fastapi==0.165.0 uvicorn==0.54.0 && useradd -u 1000 -m album && mkdir /caixa && chown album /caixa
WORKDIR /app
COPY galeria/__init__.py galeria/__init__.py
COPY galeria/recepcao galeria/recepcao
COPY mini-servidor/servir.py mini-servidor/servir.py
USER album
ENV ALBUM_CAIXA=/caixa ALBUM_ENDERECO=0.0.0.0 ALBUM_PORTA=8770
VOLUME /caixa
CMD ["python", "mini-servidor/servir.py"]
