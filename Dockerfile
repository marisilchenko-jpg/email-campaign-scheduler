FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=ca,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt && useradd --create-home mailplan && mkdir /data && chown mailplan /data
COPY *.py 001.sql ./
COPY static static
COPY templates templates
ENV DB=/data/mail.db BIND=0.0.0.0 PYTHONDONTWRITEBYTECODE=1
USER mailplan
CMD ["python","app.py"]
