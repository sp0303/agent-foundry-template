"""gunicorn settings. Start with: flask --app app init && gunicorn -c gunicorn.conf.py 'app:create_app()'"""
from app import db
from app.config import load

_cfg = load()

bind = _cfg["BIND"]
workers = _cfg["WEB_WORKERS"]
threads = _cfg["WEB_THREADS"]
worker_class = "gthread"
umask = 0o077
accesslog = None  # it would hold client link paths; the app logs route patterns itself
# gunicorn keeps a thread on a connection for as long as it lasts, so it must sit behind a proxy
# that buffers both requests and responses (deploy/nginx.conf). Never expose it directly.
errorlog = "-"
control_socket_disable = True  # it needs a home directory, and nothing here uses it


def on_starting(server):
    """Refuse to start on a database this code does not match."""
    from pymongo import MongoClient

    client = None
    try:
        client = MongoClient(_cfg["MONGO_URL"], serverSelectionTimeoutMS=5000)
        found = db.version(client[_cfg["MONGO_DB"]])
    except Exception:
        found = 0
    finally:
        if client is not None:
            client.close()
    if found != db.latest_version():
        raise SystemExit("database version does not match; run `flask --app app init` first")
