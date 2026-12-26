FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data BIND=0.0.0.0:8000
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY gunicorn.conf.py .
RUN useradd --system --uid 10001 appuser && mkdir /data && chown appuser /data && chmod 700 /data
USER appuser
VOLUME /data
EXPOSE 8000
HEALTHCHECK CMD python -c "import os,urllib.request; port=os.environ['BIND'].rsplit(':',1)[1]; urllib.request.urlopen('http://127.0.0.1:'+port+'/healthz')"
CMD ["sh", "-c", "flask --app app init && exec gunicorn -c gunicorn.conf.py 'app:create_app()'"]
