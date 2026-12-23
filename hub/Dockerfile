FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client openssl \
 && pip install --no-cache-dir aiohttp==3.13.3 tzdata && useradd -u 1000 -m casa
COPY deckd/*.py /app/deckd/
COPY hub/ /app/hub/
ENV CASA_DATI=/data CASA_CODICE=/app/deckd PYTHONUNBUFFERED=1 TZ=Europe/Rome
USER casa
EXPOSE 8770 8771
CMD ["python3", "/app/hub/hub.py"]
