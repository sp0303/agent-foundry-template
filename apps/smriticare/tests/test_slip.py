"""Reading a prescription photo (PRD Stage 2). The made-up adapter and loopback sockets only."""
import http.client
import io
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time

import pytest
from PIL import Image

from conftest import Browser, picture
from smriticare import db
from smriticare.ai import SCHEMA, SlipError, anthropic, check, post_json
from smriticare.ai.photo import BadPhoto, prepare
from smriticare.store import FamilyStore

NOTICE = {"company": "A company", "country": "A country", "retention": "30 days", "version": "1"}


class Reopening(FamilyStore):
    """The browser's requests close the shared connection when they end, so open it again."""
    _conn = property(lambda self: db.open(self.family_id))

    def tx(self, write=True):
        db.open(self.family_id)
        return super().tx(write)


@pytest.fixture
def store(owner, app, now):
    fid = owner.value("SELECT id FROM families")
    with app.app_context():
        try:
            yield Reopening(fid, 2000)
        finally:
            db.close()


def a_report(owner):
    owner.upload(owner.add_person(), kind="prescription")
    return owner.value("SELECT MAX(id) FROM reports")


def test_migration_from_filled_version_1_and_2(tmp_path, monkeypatch, mongo_client):
    import sqlite3
    import uuid
    from conftest import TEST_MONGO_URL
    all_migrations = db.migrations()
    for upto in (1, 2, 3):
        folder = tmp_path / f"m{upto}"
        folder.mkdir()
        for _number, path in all_migrations[:upto]:
            shutil.copy(path, folder / path.name)
        db_name = f"sc_t_mig_{upto}_{uuid.uuid4().hex[:10]}"
        cfg = {"DATA_DIR": str(tmp_path / f"d{upto}"), "MONGO_URL": TEST_MONGO_URL, "MONGO_DB": db_name}
        try:
            with monkeypatch.context() as patch:
                patch.setattr(db, "MIGRATIONS", folder)
                db.migrate(cfg)
                mdb = db.mongo(cfg)
                assert db.version(mdb) == upto
            db.migrate(cfg)
            mdb = db.mongo(cfg)
            assert db.version(mdb) == db.latest_version()
            conn = sqlite3.connect(":memory:")
            try:
                for _num, path in db.migrations():
                    conn.executescript(path.read_text(encoding="utf-8"))
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                conn.close()
            assert "slip_reads" in tables
            assert not ({"sessions", "attempts", "ai_months"} & tables)
        finally:
            mongo_client.drop_database(db_name)


def test_consent_is_only_for_the_facts_it_named(owner, store):
    with store.tx():
        store.turn_ai_on(NOTICE, "Meera")
        store.turn_ai_on(NOTICE, "Meera")
    assert store.opted_in(NOTICE)
    for key in NOTICE:
        assert not store.opted_in({**NOTICE, key: "other"}), key
    report = a_report(owner)
    assert store.reserve_read(report, NOTICE, 5, 10)[0] == "run"
    with store.tx():
        store.turn_ai_on({**NOTICE, "company": "Another"}, "Meera")
    assert owner.value("SELECT COUNT(*) FROM slip_reads") == 0
    assert owner.value("SELECT COUNT(*) FROM ai_consents WHERE withdrawn_at IS NULL") == 1


def test_reserve_finish_release_and_limits(owner, store, now):
    report = a_report(owner)
    assert store.reserve_read(report, NOTICE, 5, 10) == ("off",)
    with store.tx():
        store.turn_ai_on(NOTICE, "Meera")
    _, read, day, month = store.reserve_read(report, NOTICE, 2, 10)
    assert store.reserve_read(report, NOTICE, 2, 10) == ("exists",)
    store.release_read(read, (day, month))  # nothing was sent
    assert owner.value("SELECT reads FROM ai_family_days") == 0
    assert owner.value("SELECT reads FROM ai_months") == 0

    _, first, _, _ = store.reserve_read(report, NOTICE, 2, 10)
    now.advance(seconds=91)  # that request died
    _, second, _, _ = store.reserve_read(report, NOTICE, 2, 10)
    assert second > first
    assert not store.finish_read(first, "{}")
    assert store.finish_read(second, "{}") and store.reserve_read(report, NOTICE, 9, 10) == ("exists",)
    store.discard_draft(report)
    assert store.reserve_read(report, NOTICE, 2, 10) == ("family_limit",)
    assert store.reserve_read(report, NOTICE, 9, 2) == ("month_limit",)
    now.advance(days=1)
    assert store.reserve_read(report, NOTICE, 2, 10)[0] == "run"


def test_a_draft_lasts_seven_days(owner, store, now):
    report = a_report(owner)
    with store.tx():
        store.turn_ai_on(NOTICE, "Meera")
    _, read, _, _ = store.reserve_read(report, NOTICE, 5, 10)
    store.finish_read(read, "{}")
    now.advance(days=7, seconds=-1)
    assert store.slip_read(report)
    now.advance(seconds=1)
    assert store.slip_read(report) is None
    with store.tx():
        assert not store.take_draft(report, read)
    assert store.reserve_read(report, NOTICE, 5, 10)[0] == "run"


# --- settings ---------------------------------------------------------------

REAL = {"AI_PROVIDER": "anthropic", "AI_MODEL": "a-model", "AI_API_KEY": "zz-secret-key",
        "AI_COMPANY": "A company", "AI_COUNTRY": "A country", "AI_RETENTION": "Kept 30 days."}


@pytest.mark.parametrize("broken", [
    {"PUBLIC_URL": "https://localhost:8000"}, {"PUBLIC_URL": "http://example.in"}, {"BIND": "0.0.0.0:8000"},
    {"PROXY_HOPS": "1"}, {"AI_MODEL": "m"}, {"AI_API_KEY": "k"}, {"AI_COMPANY": "c"}, {"AI_COUNTRY": "c"},
    {"AI_RETENTION": "r"}, {"WEB_THREADS": "3"}])
def test_the_fake_starts_only_on_your_own_computer(make_app, broken):
    with pytest.raises(SystemExit):
        make_app(AI_PROVIDER="fake", **broken)


@pytest.mark.parametrize("url,bind", [("http://127.0.0.1:8000", "127.0.0.1:8000"), ("http://[::1]:8000", "[::1]:8000")])
def test_the_fake_starts_on_loopback(make_app, url, bind):
    assert make_app(AI_PROVIDER="fake", PUBLIC_URL=url, BIND=bind).config["AI_NOTICE"]["company"] \
        == "Test mode, nobody"


@pytest.mark.parametrize("broken", [
    {"AI_PROVIDER": ""}, {"AI_MODEL": ""}, {"AI_API_KEY": ""}, {"AI_PROVIDER": "someone"},
    {"AI_MONTHLY_BUDGET_INR": "4"}, {"AI_TIMEOUT_S": "4"}, {"AI_TIMEOUT_S": "51"}, {"WEB_THREADS": "2"}])
def test_a_partial_or_impossible_setting_stops_start_up_without_the_key(make_app, broken):
    with pytest.raises(SystemExit) as stopped:
        make_app(**{**REAL, **broken})
    assert "zz-secret-key" not in str(stopped.value)


def test_a_missing_notice_fact_keeps_ai_off(make_app):
    for name in ("AI_COMPANY", "AI_COUNTRY", "AI_RETENTION"):
        assert make_app(**{**REAL, name: ""}).config["AI_NOTICE"] is None, name
    app = make_app(**REAL, AI_MONTHLY_BUDGET_INR="500", AI_MAX_COST_INR="7")
    assert app.config["AI_NOTICE"] and app.config["AI_MONTHLY_READS"] == 71
    assert make_app().config["AI_NOTICE"] is None


# --- preparing the photo ----------------------------------------------------

def opened(data: bytes):
    return Image.open(io.BytesIO(data))


def test_the_sent_copy_is_upright_small_and_says_nothing_of_where_it_was_taken(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6  # turn a quarter clockwise
    exif[0x010F] = "ZzMaker"
    exif.get_ifd(0x8825)[1] = "N"  # GPS
    path = tmp_path / "slip.jpg"
    path.write_bytes(picture("JPEG", (4000, 2400), exif=exif.tobytes(), comment=b"ZzComment"))
    original = path.read_bytes()
    sent = prepare(str(path))
    image = opened(sent)
    assert image.format == "JPEG" and image.mode == "RGB" and image.size == (1200, 2000)
    assert not image.getexif() and "comment" not in image.info
    assert b"ZzMaker" not in sent and b"ZzComment" not in sent
    assert path.read_bytes() == original


def test_a_see_through_png_is_flattened_onto_white(tmp_path):
    path = tmp_path / "slip.png"
    Image.new("RGBA", (40, 30), (0, 0, 0, 0)).save(path)
    assert opened(prepare(str(path))).getpixel((5, 5)) == (255, 255, 255)


@pytest.mark.parametrize("content", [b"\xff\xd8\xff\xe0 not really", picture("GIF"), picture("PNG", (8000, 6300))])
def test_a_photo_that_cannot_or_should_not_be_opened(tmp_path, content):
    path = tmp_path / "slip.jpg"
    path.write_bytes(content)
    with pytest.raises(BadPhoto):
        prepare(str(path))


# --- the provider call, against a socket on this machine --------------------

class Server:
    """Answers one request on 127.0.0.1 with `send(socket)`, and keeps what it was sent."""

    def __init__(self, send, tls=None):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.got = b""
        self.thread = threading.Thread(target=self._serve, args=(send, tls), daemon=True)
        self.thread.start()

    def _serve(self, send, tls):
        try:
            conn, _ = self.listener.accept()
            if tls:
                conn = tls.wrap_socket(conn, server_side=True)
            while b"\r\n\r\n" not in self.got:
                self.got += conn.recv(65536)
            head, _, body = self.got.partition(b"\r\n\r\n")
            length = int(re.search(rb"Content-Length: (\d+)", head)[1])
            while len(body) < length:
                chunk = conn.recv(65536)
                body += chunk
                self.got += chunk
            send(conn)
            conn.close()
        except OSError:
            pass
        finally:
            self.listener.close()


def reply(body: bytes, status="200 OK", headers=""):
    head = f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n{headers}\r\n"
    return lambda conn: conn.sendall(head.encode() + body)


def post(server, seconds=5, **options):
    options.setdefault("connection", http.client.HTTPConnection)
    return post_json("127.0.0.1", "/v1/messages", {"x-api-key": "k"}, {"a": 1},
                     deadline=time.monotonic() + seconds, port=server.port, **options)


def failed(server, **options) -> str:
    with pytest.raises(SlipError) as error:
        post(server, **options)
    return error.value.kind


def test_post_json_sends_and_reads_json():
    server = Server(reply(b'{"ok": true}'))
    assert post(server) == {"ok": True}
    assert server.got.startswith(b"POST /v1/messages HTTP/1.1") and server.got.endswith(b'{"a": 1}')


@pytest.mark.parametrize("send,kind", [
    (reply(b"{}", "500 Server Error"), "unavailable"),
    (reply(b"{}", "302 Found", "Location: http://127.0.0.1:1/\r\n"), "unavailable"),
    (reply(b"not json"), "bad_answer"),
    (reply(b'"' + b"x" * 70000 + b'"'), "bad_answer"),
    (lambda conn: None, "unavailable")])
def test_post_json_failures(send, kind):
    assert failed(Server(send)) == kind


def drip(start: bytes):
    def send(conn):
        conn.sendall(start)
        for _ in range(100):
            time.sleep(0.1)
            conn.sendall(b"x")
    return send


@pytest.mark.parametrize("start", [b"HTTP/1.1 200 OK\r\nX-Slow: ", b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n",
                                   b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"])
def test_a_server_that_drips_meets_the_deadline(start):
    began = time.monotonic()
    assert failed(Server(drip(start)), seconds=0.5) == "timeout"
    assert time.monotonic() - began < 2


def test_post_json_checks_the_certificate(tmp_path):
    cert, key = str(tmp_path / "c.pem"), str(tmp_path / "k.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
                    "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", cert],
                   check=True, capture_output=True)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    server = Server(reply(b"{}"), tls)
    assert failed(server, connection=http.client.HTTPSConnection) == "unavailable"
    assert server.got == b""


def test_a_drip_over_tls_meets_the_deadline(tmp_path, monkeypatch):
    cert, key = str(tmp_path / "c.pem"), str(tmp_path / "k.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
                    "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", cert],
                   check=True, capture_output=True)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    trusting = ssl.create_default_context(cafile=cert)
    monkeypatch.setattr(ssl, "create_default_context", lambda: trusting)
    server = Server(drip(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n"), tls)
    began = time.monotonic()
    assert failed(server, seconds=0.5, connection=http.client.HTTPSConnection) == "timeout"
    assert time.monotonic() - began < 2


def hanging_addresses(count):
    """Listeners whose backlog is full, so a connection to them hangs."""
    listeners, keep = [], []
    for n in range(count):
        listener = socket.socket()
        listener.bind((f"127.0.0.{n + 2}", listeners[0].getsockname()[1] if listeners else 0))
        listener.listen(0)
        listeners.append(listener)
        for _ in range(3):
            waiting = socket.socket()
            waiting.setblocking(False)
            waiting.connect_ex(listener.getsockname())
            keep.append(waiting)
    time.sleep(0.2)
    return listeners, keep


def test_one_deadline_covers_every_address(monkeypatch):
    listeners, keep = hanging_addresses(3)
    port = listeners[0].getsockname()[1]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (s.getsockname()[0], port)) for s in listeners])
    began = time.monotonic()
    with pytest.raises(SlipError) as error:
        post_json("x", "/", {}, {}, deadline=began + 1, port=port, connection=http.client.HTTPConnection)
    assert error.value.kind == "timeout" and time.monotonic() - began < 1.5
    for each in [*listeners, *keep]:
        each.close()


def test_a_later_address_is_still_tried(monkeypatch):
    listeners, keep = hanging_addresses(1)
    server = Server(reply(b'{"ok": 1}'))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", listeners[0].getsockname()),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", server.port))])
    assert post(server, seconds=1) == {"ok": 1}
    for each in [*listeners, *keep]:
        each.close()


def test_a_dripping_tls_handshake_meets_the_deadline():
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        conn, _ = listener.accept()
        try:
            drip(b"\x16\x03\x03\x40\x00")(conn)
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    began = time.monotonic()
    with pytest.raises(SlipError) as error:
        post_json("127.0.0.1", "/", {}, {}, deadline=began + 0.5, port=listener.getsockname()[1])
    assert error.value.kind == "timeout" and time.monotonic() - began < 2
    listener.close()


# --- the Claude adapter -----------------------------------------------------

def claude(monkeypatch, message, model="claude-opus-5-6"):
    sent = {}

    def answer(host, path, headers, payload, *, deadline):
        sent.update(host=host, path=path, headers=headers, payload=payload)
        return message

    monkeypatch.setattr(anthropic, "post_json", answer)
    result = anthropic.read(b"jpeg bytes", instructions="Copy.", schema=SCHEMA, model=model,
                            key="zz-key", deadline=time.monotonic() + 5)
    return sent, result


def text_answer(text, stop="end_turn"):
    return {"stop_reason": stop, "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}]}


def test_the_claude_request_holds_only_instructions_schema_and_image(monkeypatch):
    sent, result = claude(monkeypatch, text_answer('{"x": 1}'))
    assert result == {"x": 1}
    assert (sent["host"], sent["path"]) == ("api.anthropic.com", "/v1/messages")
    assert sent["headers"] == {"content-type": "application/json", "x-api-key": "zz-key",
                               "anthropic-version": "2026-10-21"}
    payload = sent["payload"]
    assert set(payload) == {"model", "max_tokens", "system", "messages", "output_config"}
    assert payload["max_tokens"] == 2000 and payload["system"] == "Copy."
    assert payload["messages"] == [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "anBlZyBieXRlcw=="}}]}]
    assert payload["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}}
    sent, _ = claude(monkeypatch, text_answer("{}"), model="claude-haiku-4-5")
    assert "effort" not in sent["payload"]["output_config"]


@pytest.mark.parametrize("message,kind", [
    (text_answer("", "refusal"), "refused"), (text_answer("{}", "max_tokens"), "bad_answer"),
    (text_answer("{}", "schema_enforcement_failed"), "bad_answer"), (text_answer("{half"), "bad_answer"),
    ({"stop_reason": "end_turn", "content": []}, "bad_answer"), ([], "bad_answer"), ({}, "bad_answer")])
def test_claude_answers_that_are_not_used(monkeypatch, message, kind):
    with pytest.raises(SlipError) as error:
        claude(monkeypatch, message)
    assert error.value.kind == kind


# --- checking the answer ----------------------------------------------------

def answer(medicines=(), text=None, date=None, tests=(), readable=True):
    rows = [{"name": None, "strength": None, "pattern": None, "duration": None, **row} for row in medicines]
    return {"readable": readable, "medicines": rows, "follow_up": {"text": text, "date": date},
            "tests": list(tests)}


def test_values_are_tidied_and_joiners_kept():
    checked = check(answer([{"name": " Met\u202efor\x00min\nXR ", "strength": "  ", "pattern": "क्\u200dष"}],
                           tests=["\u200b", "HbA1c"]))
    assert checked["medicines"] == [{"name": "Metformin XR", "strength": None, "pattern": "क्\u200dष",
                                     "duration": None}]
    assert checked["tests"] == ["HbA1c"]


@pytest.mark.parametrize("bad", [
    None, {}, {**answer(), "extra": 1}, {**answer(), "readable": "yes"}, answer([{"name": 5}]),
    answer([{"name": "x" * 121}]), answer([{"dose": "1"}]), answer([{}] * 21), answer(tests=["x"] * 11),
    answer(tests=[None, 3]), answer(date="next week"), answer(date="2027-02-30"),
    {**answer(), "medicines": "Metformin"}, {**answer(), "follow_up": None}])
def test_any_other_shape_is_a_bad_answer(bad):
    with pytest.raises(SlipError):
        check(bad)
