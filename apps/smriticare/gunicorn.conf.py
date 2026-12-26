"""Settings come from the same environment variables as the app. No access log: paths
can hold invite tokens; the app writes its own line per request."""
import os

bind = os.environ.get("BIND", "127.0.0.1:8000")
workers = int(os.environ.get("WEB_WORKERS", "2"))
threads = int(os.environ.get("WEB_THREADS", "4"))
worker_class = "gthread"
timeout = 120
accesslog = None
errorlog = "-"
umask = 0o077
control_socket_disable = True
