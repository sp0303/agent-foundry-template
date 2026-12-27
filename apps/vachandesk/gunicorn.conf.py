"""gunicorn settings. Start with: flask --app app init && gunicorn -c gunicorn.conf.py 'app:create_app()'"""
from app import db
from app.config import load

_cfg = load()

bind = _cfg["BIND"]
workers = _cfg["WEB_WORKERS"]
threads = _cfg["WEB_THREADS"]
worker_class = "gthread"
graceful_timeout = 60  # so a restart lets an AI call finish
umask = 0o077
accesslog = None  # it would hold client link paths; the app logs route patterns itself
# gunicorn keeps a thread on a connection for as long as it lasts, so it must sit behind a proxy
# that buffers both requests and responses (deploy/nginx.conf). Never expose it directly.
errorlog = "-"
control_socket_disable = True  # it needs a home directory, and nothing here uses it


def on_starting(server):
    """Refuse to start on a database this code does not match."""
    try:
        conn = db.connect(db.path(_cfg["DATA_DIR"]))
        try:
            found = db.version(conn)
        finally:
            conn.close()
    except Exception:
        found = 0
    if found != db.latest_version():
        raise SystemExit("database version does not match; run `flask --app app init` first")
