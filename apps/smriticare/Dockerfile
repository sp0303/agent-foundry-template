FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data BIND=0.0.0.0:8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gunicorn.conf.py .
COPY smriticare smriticare

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin smriticare \
    && install -d -m 0700 -o smriticare -g smriticare /data
USER smriticare
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import os,urllib.request,urllib.parse as u; p=u.urlsplit(os.environ.get('PUBLIC_URL','')).path.rstrip('/'); urllib.request.urlopen('http://127.0.0.1:'+os.environ['BIND'].rsplit(':',1)[1]+p+'/healthz')"]

CMD ["sh", "-c", "flask --app smriticare init && exec gunicorn -c gunicorn.conf.py 'smriticare:create_app()'"]
