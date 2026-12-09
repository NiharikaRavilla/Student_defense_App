FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt requirements-voice.txt ./
RUN pip install --no-cache-dir -r requirements-voice.txt
COPY backend backend
COPY migrations migrations
COPY scripts scripts
COPY alembic.ini .
RUN mkdir -p runtime && chmod 700 runtime
EXPOSE 8010
CMD ["sh","-c","python -m alembic upgrade head && python -m uvicorn backend.main:create_app --factory --host 0.0.0.0 --port 8010 --proxy-headers --forwarded-allow-ips=*"]
