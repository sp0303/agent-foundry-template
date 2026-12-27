"""Anthropic's Messages API with the standard library: one request, no retries.

Address, headers, body, structured output and stop reasons are from Anthropic's API reference,
read 27 December 2026. When the vendor changes its API, this file is what to update."""
import http.client
import json
import socket
import ssl
import threading
import time

from . import AiError
from .checks import MAX_ANSWER

HOST, PORT, PATH = "api.anthropic.com", 443, "/v1/messages"
VERSION = "2026-10-21"
CONNECTION = http.client.HTTPSConnection  # tests put a local plain server here
# These refuse the effort setting. Others are asked to think little, to fit inside the cap.
NO_EFFORT = ("claude-haiku-4-5", "claude-sonnet-4-5")


def _connect(timeout):
    # http.client follows no redirects and uses no proxy from the environment.
    options = {}
    if CONNECTION is http.client.HTTPSConnection:
        options["context"] = ssl.create_default_context()  # checks the certificate and name
    return CONNECTION(HOST, PORT, timeout=timeout, **options)


def _post(headers, body, deadline):
    """(status, at most 64 KB and one byte of the answer), by `deadline` whatever the other end
    does. A socket timeout alone allows a server that drips its answer for ever, and name lookup
    has none, so the request runs on its own thread and is cut off from here."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AiError("timeout")
    result = {}

    def run():
        connection = None
        try:
            connection = _connect(remaining)
            connection.connect()
            result["socket"] = connection.sock  # http.client lets go of it once the answer starts
            if time.monotonic() < deadline:
                connection.request("POST", PATH, body=body, headers=headers)
                response = connection.getresponse()
                result["answer"] = response.status, response.read(MAX_ANSWER + 1)
        except TimeoutError:
            result["late"] = True
        except Exception:  # its words could hold what was sent, so they are dropped here
            pass
        finally:
            if connection:
                connection.close()

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(remaining)
    if worker.is_alive() or result.get("late") or time.monotonic() >= deadline:
        if "socket" in result:
            try:  # the plain socket's shutdown: safe while another thread is reading over TLS
                socket.socket.shutdown(result["socket"], socket.SHUT_RDWR)
            except OSError:
                pass
        raise AiError("timeout")
    if "answer" not in result:
        raise AiError("unavailable")
    return result["answer"]


def ask(instructions, data, schema, max_tokens, deadline, cfg):
    output = {"format": {"type": "json_schema", "schema": schema}}
    if not cfg["AI_MODEL"].startswith(NO_EFFORT):
        output["effort"] = "low"
    body = json.dumps({
        "model": cfg["AI_MODEL"], "max_tokens": max_tokens, "system": instructions,
        "messages": [{"role": "user", "content": data}], "output_config": output,
    }).encode("utf-8")
    status, answer = _post({"content-type": "application/json", "x-api-key": cfg["AI_API_KEY"],
                            "anthropic-version": VERSION}, body, deadline)
    if status != 200:  # every documented error, and a redirect
        raise AiError("unavailable")
    if len(answer) > MAX_ANSWER:
        raise AiError("bad_answer")
    try:
        message = json.loads(answer)
        stop = message["stop_reason"]
        if stop == "refusal":
            raise AiError("refused")
        if stop != "end_turn":  # max_tokens, schema_enforcement_failed and the rest
            raise AiError("bad_answer")
        return [block["text"] for block in message["content"] if block["type"] == "text"][-1]
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise AiError("bad_answer") from None
