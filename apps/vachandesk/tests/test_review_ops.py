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


def shipped(name):
    text = (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")
    return "\n".join(line.split(" #")[0] for line in text.splitlines()
                     if not line.lstrip().startswith("#"))


def test_nginx_buffers_bodies_times_them_out_and_limits_each_address():
    nginx = shipped("deploy/nginx.conf")
    for directive in ("limit_conn_zone $binary_remote_addr", "limit_conn vachandesk_conn",
                      "client_header_timeout", "client_body_timeout", "proxy_request_buffering on",
                      "client_body_buffer_size 256k"):
        assert directive in nginx, directive


def test_nginx_keeps_client_links_out_of_its_error_log():
    nginx = shipped("deploy/nginx.conf")
    link_block = nginx.split("location ~ /c/ {", 1)[1].split("}", 1)[0]
    assert "error_log /dev/null" in link_block


INSTALL = "sudo install -d -o www-data -g www-data -m 700 /var/lib/vachandesk-proxy"


def test_nginx_takes_whole_responses_off_the_app_into_a_private_folder():
    nginx = shipped("deploy/nginx.conf")
    # With no temporary file, a slow reader of a large page holds an app thread.
    assert "proxy_max_temp_file_size" not in nginx and "proxy_buffering off" not in nginx
    for directive in ("client_body_temp_path /var/lib/vachandesk-proxy/body;",
                      "proxy_temp_path /var/lib/vachandesk-proxy/temp;"):
        assert directive in " ".join(nginx.split()), directive
    for name in ("deploy/nginx.conf", "README.md"):
        assert INSTALL in (ROOT / name).read_text(encoding="utf-8"), name


def test_nginx_is_the_only_proxy_offered():
    assert not (ROOT / "deploy/Caddyfile").exists()
    for name in ("README.md", "docs/architecture.md", "docs/task.md", "gunicorn.conf.py"):
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        for word in ("caddy", "http/3", "connlimit", "iptables"):
            assert word not in text, (name, word)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "buffers both requests and responses" in " ".join(readme.split())


def test_the_readme_says_never_to_expose_gunicorn():
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert "Never expose gunicorn directly" in readme
