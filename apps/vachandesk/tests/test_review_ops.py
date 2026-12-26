"""Review findings: the server settings and the container health check."""
import os
import re
import shlex
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gunicorn_opens_no_control_socket():
    text = (ROOT / "gunicorn.conf.py").read_text(encoding="utf-8")
    assert re.search(r"^control_socket_disable = True\b", text, flags=re.M)


def test_health_check_follows_the_port_in_bind():
    line = re.search(r"^HEALTHCHECK CMD (.+)$", (ROOT / "Dockerfile").read_text(), flags=re.M)[1]
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        command = [sys.executable, *shlex.split(line)[1:]]
        env = {**os.environ, "BIND": f"0.0.0.0:{server.server_port}", "NO_PROXY": "127.0.0.1",
               "no_proxy": "127.0.0.1"}
        assert subprocess.run(command, env=env, timeout=30).returncode == 0
    finally:
        server.shutdown()
        server.server_close()
    assert asked == ["/healthz"]
