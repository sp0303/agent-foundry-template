"""Reading a prescription photo (PRD Stage 2). The made-up adapter and loopback sockets only."""
import io
import shutil

import pytest
from PIL import Image

from conftest import Browser, picture
from smriticare import db
from smriticare.ai.photo import BadPhoto, prepare
from smriticare.store import FamilyStore

NOTICE = {"company": "A company", "country": "A country", "retention": "30 days", "version": "1"}


@pytest.fixture
def store(owner, app, now):
    conn = db.connect(app.config["DATA_DIR"])
    yield FamilyStore(conn, owner.value("SELECT id FROM families"), 2000)
    conn.close()


def a_report(owner):
    owner.upload(owner.add_person(), kind="prescription")
    return owner.value("SELECT MAX(id) FROM reports")


def test_migration_from_filled_version_1_and_2(tmp_path, monkeypatch):
    for upto in (1, 2):
        folder = tmp_path / f"m{upto}"
        folder.mkdir()
        for number, path in db.migration_files()[:upto]:
            shutil.copy(path, folder / path.name)
        data = str(tmp_path / f"d{upto}")
        with monkeypatch.context() as patch:
            patch.setattr(db, "MIGRATIONS", folder)
            db.migrate(data)
        conn = db.connect(data)
        conn.execute("INSERT INTO families (name, channel, created_at) VALUES ('F', 'none', 1)")
        conn.close()
        db.migrate(data)
        assert db.schema_version(data) == 3
        conn = db.connect(data)
        assert conn.execute("SELECT name FROM families").fetchone()[0] == "F"
        conn.execute("SELECT * FROM slip_reads")
        conn.close()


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
