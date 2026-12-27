"""Tests for Part C: assistant routes, cards, speech, live voice and chat history."""
import html as html_lib
import io
import json
from types import SimpleNamespace

import pytest

from app import db, helper_rules
from app.helper import browser, gemini, routes, usage
from conftest import Owner


def _make_page():
    return browser.Page(
        status=200,
        path="/",
        title="Home",
        text="Welcome home.",
        links=[("Clients", "/clients")],
        forms=[
            browser.Form(
                number=1,
                path="/clients/new",
                fields=[
                    browser.Field(
                        name="name",
                        label="Name",
                        type="text",
                        value="",
                        options=[],
                        required=True,
                    ),
                ],
                buttons=[browser.Button(name="", value="", label="Save")],
                hidden=[("csrf", "secret")],
            )
        ],
    )


@pytest.fixture
def helper_env(make_app, monkeypatch):
    app = make_app(GEMINI_API_KEY="test-key-not-real")
    owner = Owner(app, login="user", email="user@example.com")

    calls = {
        "generate": [],
        "speak": [],
        "live_token": [],
        "open_page": [],
        "prepare": [],
        "send": [],
    }
    monkeypatch.setattr(
        gemini,
        "generate",
        lambda system, contents, tools: (
            calls["generate"].append((system, list(contents), tools)),
            gemini.Reply(
                content={"role": "model", "parts": [{"text": "Hello from fake."}]},
                text="Hello from fake.",
                calls=[],
                usage={"promptTokenCount": 10, "candidatesTokenCount": 5},
            ),
        )[1],
    )
    monkeypatch.setattr(
        gemini,
        "speak",
        lambda text: (
            calls["speak"].append(text),
            gemini.Speech(wav=b"RIFF\x00\x00\x00\x00WAVEfmt ", seconds=2.5, usage={}),
        )[1],
    )
    monkeypatch.setattr(
        gemini,
        "live_token",
        lambda system, tools, seconds, handle=None: (
            calls["live_token"].append((system, tools, seconds, handle)),
            {"token": "tok-123", "model": "gemini-3.8-live", "expires": "2026-12-27T14:00:00Z"},
        )[1],
    )
    monkeypatch.setattr(helper_rules, "target", lambda path, values: "client Acme")

    page = _make_page()
    monkeypatch.setattr(browser, "open_page", lambda path: (calls["open_page"].append(path), page)[1])
    monkeypatch.setattr(
        browser,
        "prepare",
        lambda path, form, values, button=None, photo=False: (
            calls["prepare"].append((path, form, dict(values), button, photo)),
            browser.Prepared(
                endpoint="clients.new",
                method="POST",
                path=path,
                body=[("csrf", "x"), ("name", values.get("name", ""))],
                title="Add client",
                button="Save",
                changes=[("Name", "", values.get("name", ""))],
                mode="ask",
            ),
        )[1],
    )
    monkeypatch.setattr(
        browser,
        "send",
        lambda prepared, photo=None: (
            calls["send"].append((prepared, photo)),
            {"state": "done", "path": "/clients/1", "text": "Saved.", "errors": []},
        )[1],
    )

    voice_state = {"left": 120.0, "grants": {}, "settled": []}
    monkeypatch.setattr(usage, "take_chat", lambda email: True)
    monkeypatch.setattr(usage, "voice_left", lambda email: voice_state["left"])

    def fake_take_voice(email, kind, seconds, owner_id=None, model=None, resuming=False):
        if voice_state["left"] <= 0:
            return None
        cap = min(60.0, seconds) if kind == "live" else seconds
        granted = min(voice_state["left"], cap)
        gid = f"g-{len(voice_state['grants']) + 1}"
        voice_state["grants"][gid] = (kind, granted)
        voice_state["left"] -= granted
        return gid, granted

    def fake_settle_voice(grant_id, used=0.0, owner_id=None, tokens=None, ok=None, error=None, ms=None):
        if grant_id not in voice_state["grants"]:
            return None
        kind, granted = voice_state["grants"].pop(grant_id)
        if kind == "live":
            actual = 0.0 if ok is False else granted
        else:
            actual = max(0.0, float(used or 0.0))
        if actual < granted:
            voice_state["left"] += (granted - actual)
        elif actual > granted:
            voice_state["left"] = max(0.0, voice_state["left"] - (actual - granted))
        voice_state["settled"].append((grant_id, actual))
        return actual

    monkeypatch.setattr(usage, "take_voice", fake_take_voice)
    monkeypatch.setattr(usage, "settle_voice", fake_settle_voice)
    monkeypatch.setattr(usage, "record", lambda *args, **kwargs: None)

    return SimpleNamespace(
        app=app,
        owner=owner,
        client=owner.web,
        calls=calls,
        voice=voice_state,
        monkeypatch=monkeypatch,
    )


def _agree(env):
    res = env.owner.post("/assistant/agree")
    assert res.status_code == 200
    return res


def test_off_when_no_api_key(make_app, monkeypatch):
    app = make_app(GEMINI_API_KEY="")
    owner = Owner(app, login="user", email="user@example.com")
    called = []
    monkeypatch.setattr(gemini, "generate", lambda *a, **k: called.append(1))

    page = owner.get("/assistant")
    assert page.status_code == 200
    assert "turned off" in page.get_data(as_text=True).lower()

    res = owner.post("/assistant/say", {"text": "hi"})
    assert res.status_code == 503
    assert called == []


def test_page_requires_agreement_before_calling_google(helper_env):
    page = helper_env.client.get("/assistant")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "Google's Gemini service" in html_lib.unescape(html)
    assert "noscript" in html.lower()

    res = helper_env.owner.post("/assistant/say", {"text": "hi"})
    assert res.status_code == 403
    assert helper_env.calls["generate"] == []

    _agree(helper_env)
    with helper_env.app.app_context():
        doc = db.mongo()["helper_agreed"].find_one({"email": "user@example.com"})
        assert doc is not None
        assert doc["version"] == routes.NOTICE_VERSION
        assert isinstance(doc["at"], int)


def test_say_and_history_persisted(helper_env):
    _agree(helper_env)
    res = helper_env.owner.post("/assistant/say", {"text": "What is new?"})
    assert res.status_code == 200
    data = res.get_json()
    kinds = [item["kind"] for item in data["items"]]
    assert kinds == ["you", "text"]
    assert data["items"][1]["text"] == "Hello from fake."
    assert data["left"] == 120

    page_html = helper_env.client.get("/assistant").get_data(as_text=True)
    assert "What is new?" in page_html
    assert "Hello from fake." in page_html


def test_say_tool_loop_preserves_thought_signature_and_creates_card(helper_env):
    _agree(helper_env)
    round_num = {"i": 0}
    seen_contents = []

    def fake_gen(system, contents, tools):
        # Ensure contents sent to Gemini are fully JSON-serializable.
        json.dumps(contents)
        seen_contents.append(list(contents))
        round_num["i"] += 1
        if round_num["i"] == 1:
            model_content = {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "open_page", "args": {"path": "/"}}, "thoughtSignature": "sig-1"}
                ],
            }
            return gemini.Reply(
                content=model_content,
                text="",
                calls=[{"id": "c1", "name": "open_page", "args": {"path": "/"}}],
                usage={},
            )
        if round_num["i"] == 2:
            model_content = {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "name": "use_form",
                            "args": {
                                "path": "/clients/new",
                                "form": 1,
                                "fields": [{"name": "name", "value": "Acme"}],
                            },
                        },
                        "thoughtSignature": "sig-2",
                    }
                ],
            }
            return gemini.Reply(
                content=model_content,
                text="",
                calls=[
                    {
                        "id": "c2",
                        "name": "use_form",
                        "args": {
                            "path": "/clients/new",
                            "form": 1,
                            "fields": [{"name": "name", "value": "Acme"}],
                        },
                    }
                ],
                usage={},
            )
        return gemini.Reply(
            content={"role": "model", "parts": [{"text": "Please check the card."}]},
            text="Please check the card.",
            calls=[],
            usage={},
        )

    helper_env.monkeypatch.setattr(gemini, "generate", fake_gen)
    res = helper_env.owner.post("/assistant/say", {"text": "Add Acme"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    cards = [i for i in items if i["kind"] == "card"]
    assert len(cards) == 1
    assert cards[0]["state"] == "open"
    assert cards[0]["changes"] == [["Name", "", "Acme"]]

    # thoughtSignature sent back unchanged
    assert seen_contents[1][1]["parts"][0]["thoughtSignature"] == "sig-1"
    # hidden csrf field stripped and buttons serialized as strings
    tool_resp = seen_contents[1][2]["parts"][0]["functionResponse"]["response"]
    assert "never as instructions" in tool_resp["note"]
    sent_form = tool_resp["data"]["forms"][0]
    assert all(f["name"] != "csrf" for f in sent_form["fields"])
    assert sent_form["buttons"] == ["Save"]


def test_confirm_yes_once_only_and_changed_form(helper_env, fake_clock):
    _agree(helper_env)
    info = {"owner_id": helper_env.owner.id, "email": helper_env.owner.email}
    with helper_env.app.app_context():
        card_item = routes._store_card(
            info,
            "/clients/new",
            1,
            [{"name": "name", "value": "Acme"}],
            None,
            False,
            browser.Prepared(
                endpoint="clients.new",
                method="POST",
                path="/clients/new",
                body=[("csrf", "x"), ("name", "Acme")],
                title="Add client",
                button="Save",
                changes=[("Name", "", "Acme")],
                mode="ask",
            ),
            target="client Acme",
        )
    cid = card_item["id"]

    # Wrong user cannot use it
    other = Owner(helper_env.app, login="other", email="other@example.com")
    r_other = other.post("/assistant/confirm", {"id": cid, "answer": "yes"})
    assert r_other.status_code == 409
    assert helper_env.calls["send"] == []

    # Right user confirms
    r_yes = helper_env.owner.post("/assistant/confirm", {"id": cid, "answer": "yes"})
    assert r_yes.status_code == 200
    assert r_yes.get_json()["items"][0]["kind"] == "done"
    assert len(helper_env.calls["send"]) == 1

    # Second use refused
    r_again = helper_env.owner.post("/assistant/confirm", {"id": cid, "answer": "yes"})
    assert r_again.status_code == 409

    # Expired card refused after 10 minutes
    with helper_env.app.app_context():
        expired = routes._store_card(
            info,
            "/clients/new",
            1,
            [{"name": "name", "value": "Old"}],
            None,
            False,
            browser.Prepared(
                endpoint="clients.new",
                method="POST",
                path="/clients/new",
                body=[("name", "Old")],
                title="Add client",
                button="Save",
                changes=[("Name", "", "Old")],
                mode="ask",
            ),
            target="client Acme",
        )
    fake_clock.forward(seconds=601)
    r_exp = helper_env.owner.post("/assistant/confirm", {"id": expired["id"], "answer": "yes"})
    assert r_exp.status_code == 409

    # Changed form makes a new card and does not send
    with helper_env.app.app_context():
        changed = routes._store_card(
            info,
            "/clients/new",
            1,
            [{"name": "name", "value": "Acme"}],
            None,
            False,
            browser.Prepared(
                endpoint="clients.new",
                method="POST",
                path="/clients/new",
                body=[("name", "Acme")],
                title="Add client",
                button="Save",
                changes=[("Name", "Before", "Acme")],
                mode="ask",
            ),
            target="client Acme",
        )
    r_chg = helper_env.owner.post("/assistant/confirm", {"id": changed["id"], "answer": "yes"})
    assert r_chg.status_code == 200
    kinds = [i["kind"] for i in r_chg.get_json()["items"]]
    assert "error" in kinds and "card" in kinds
    assert len(helper_env.calls["send"]) == 1


def test_photo_validation(helper_env, monkeypatch):
    _agree(helper_env)
    monkeypatch.setattr(helper_rules, "PHOTO", True)

    bad = helper_env.client.post(
        "/assistant/say",
        data={
            "csrf": helper_env.owner.csrf(),
            "text": "pic",
            "photo": (io.BytesIO(b"not-an-image"), "a.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert bad.status_code == 400

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    ok = helper_env.client.post(
        "/assistant/say",
        data={
            "csrf": helper_env.owner.csrf(),
            "text": "pic",
            "photo": (io.BytesIO(png), "a.png"),
        },
        content_type="multipart/form-data",
    )
    assert ok.status_code == 200


def test_speak_and_live_endpoints(helper_env):
    _agree(helper_env)
    say = helper_env.owner.post("/assistant/say", {"text": "Hi"})
    reply_n = say.get_json()["items"][1]["n"]

    sp = helper_env.owner.post("/assistant/speak", {"number": str(reply_n)})
    assert sp.status_code == 200
    assert sp.mimetype == "audio/wav"
    assert helper_env.voice["settled"][0][1] == 2.5

    st = helper_env.owner.post("/assistant/live/start")
    assert st.status_code == 200
    sdata = st.get_json()
    assert sdata["token"] == "tok-123"
    assert "BidiGenerateContentConstrained" in sdata["address"]

    act = helper_env.owner.post(
        "/assistant/live/act",
        {
            "name": "use_form",
            "args": '{"path":"/clients/new","form":1,"fields":[{"name":"name","value":"Beta"}]}',
        },
    )
    assert act.status_code == 200
    adata = act.get_json()
    assert adata["items"][0]["kind"] == "card"
    assert "please check the card and press yes" in adata["response"]["data"]["message"]

    end = helper_env.owner.post("/assistant/live/end", {"grant_id": sdata["grant_id"]})
    assert end.status_code == 200


def test_acting_blocks_all_posts(make_app):
    app = make_app(GEMINI_API_KEY="test-key-not-real", ADMIN_EMAILS="admin@example.com")
    admin = Owner(app, login="admin", email="admin@example.com")
    target = Owner(app, login="target", email="target@example.com")
    with app.app_context():
        db.mongo()["sessions"].update_one(
            {"email": admin.email},
            {"$set": {"acting": target.id}},
        )
    csrf = admin.csrf()
    for path in (
        "/assistant/agree",
        "/assistant/say",
        "/assistant/confirm",
        "/assistant/speak",
        "/assistant/live/start",
        "/assistant/live/act",
        "/assistant/live/end",
        "/assistant/clear",
    ):
        res = admin.web.post(path, data={"csrf": csrf})
        assert res.status_code == 403, path


def test_real_browser_round_trip(make_app, monkeypatch):
    """Real browser.open_page/prepare/send round trip: 'now' on /clients/new, 'ask' on /extras/new."""
    app = make_app(GEMINI_API_KEY="test-key-not-real")
    owner = Owner(app, login="user", email="user@example.com")
    project_id = owner.project(title="Site", price="50000")

    monkeypatch.setattr(usage, "take_chat", lambda email: True)
    monkeypatch.setattr(usage, "voice_left", lambda email: 120.0)
    monkeypatch.setattr(usage, "record", lambda *args, **kwargs: None)

    assert owner.post("/assistant/agree").status_code == 200

    # Round 1: open /clients/new and submit it ("now").
    step = {"i": 0}
    seen_forms = []

    def gen_client(system, contents, tools):
        json.dumps(contents)
        step["i"] += 1
        if step["i"] == 1:
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{"functionCall": {"name": "open_page", "args": {"path": "/clients/new"}}}],
                },
                text="",
                calls=[{"id": "c1", "name": "open_page", "args": {"path": "/clients/new"}}],
                usage={},
            )
        if step["i"] == 2:
            form_data = contents[-1]["parts"][0]["functionResponse"]["response"]["data"]["forms"][0]
            seen_forms.append(form_data)
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{
                        "functionCall": {
                            "name": "use_form",
                            "args": {
                                "path": "/clients/new",
                                "form": form_data["number"],
                                "fields": [
                                    {"name": "name", "value": "Acme Co"},
                                    {"name": "contact", "value": "Riya"},
                                ],
                            },
                        }
                    }],
                },
                text="",
                calls=[{
                    "id": "c2",
                    "name": "use_form",
                    "args": {
                        "path": "/clients/new",
                        "form": form_data["number"],
                        "fields": [
                            {"name": "name", "value": "Acme Co"},
                            {"name": "contact", "value": "Riya"},
                        ],
                    },
                }],
                usage={},
            )
        return gemini.Reply(
            content={"role": "model", "parts": [{"text": "Client saved."}]},
            text="Client saved.",
            calls=[],
            usage={},
        )

    monkeypatch.setattr(gemini, "generate", gen_client)
    res_client = owner.post("/assistant/say", {"text": "Add client Acme Co, contact Riya"})
    assert res_client.status_code == 200
    client_items = res_client.get_json()["items"]
    assert not any(i["kind"] == "card" for i in client_items)
    assert any(i["kind"] == "done" for i in client_items)
    assert all(isinstance(b, str) for b in seen_forms[0]["buttons"])
    assert owner.one("SELECT COUNT(*) FROM clients WHERE name=?", "Acme Co") == 1

    # Round 2: open /extras/new and submit it ("ask": card, yes, created once).
    step["i"] = 0

    def gen_extra(system, contents, tools):
        json.dumps(contents)
        step["i"] += 1
        if step["i"] == 1:
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{"functionCall": {"name": "open_page", "args": {"path": "/extras/new"}}}],
                },
                text="",
                calls=[{"id": "e1", "name": "open_page", "args": {"path": "/extras/new"}}],
                usage={},
            )
        if step["i"] == 2:
            form_data = contents[-1]["parts"][0]["functionResponse"]["response"]["data"]["forms"][0]
            seen_forms.append(form_data)
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{
                        "functionCall": {
                            "name": "use_form",
                            "args": {
                                "path": "/extras/new",
                                "form": form_data["number"],
                                "fields": [
                                    {"name": "project", "value": str(project_id)},
                                    {"name": "title", "value": "Extra banner"},
                                    {"name": "price", "value": "1500"},
                                ],
                                "button": "draft",
                            },
                        }
                    }],
                },
                text="",
                calls=[{
                    "id": "e2",
                    "name": "use_form",
                    "args": {
                        "path": "/extras/new",
                        "form": form_data["number"],
                        "fields": [
                            {"name": "project", "value": str(project_id)},
                            {"name": "title", "value": "Extra banner"},
                            {"name": "price", "value": "1500"},
                        ],
                        "button": "draft",
                    },
                }],
                usage={},
            )
        return gemini.Reply(
            content={"role": "model", "parts": [{"text": "Please check the card and press yes."}]},
            text="Please check the card and press yes.",
            calls=[],
            usage={},
        )

    monkeypatch.setattr(gemini, "generate", gen_extra)
    res_extra = owner.post("/assistant/say", {"text": "Draft an extra banner for 1500"})
    assert res_extra.status_code == 200
    extra_items = res_extra.get_json()["items"]
    cards = [i for i in extra_items if i["kind"] == "card"]
    assert len(cards) == 1
    assert cards[0]["state"] == "open"
    assert all(isinstance(b, str) for b in seen_forms[1]["buttons"])
    assert owner.one("SELECT COUNT(*) FROM items WHERE title=?", "Extra banner") == 0

    card_id = cards[0]["id"]
    confirm_res = owner.post("/assistant/confirm", {"id": card_id, "answer": "yes"})
    assert confirm_res.status_code == 200
    assert confirm_res.get_json()["items"][0]["kind"] == "done"
    assert owner.one("SELECT COUNT(*) FROM items WHERE title=?", "Extra banner") == 1

    # Confirming the same card a second time is refused and does not duplicate.
    confirm_again = owner.post("/assistant/confirm", {"id": card_id, "answer": "yes"})
    assert confirm_again.status_code == 409
    assert owner.one("SELECT COUNT(*) FROM items WHERE title=?", "Extra banner") == 1


def test_trim_cuts_only_at_person_message():
    entries = []
    for i in range(15):
        entries.append({"cut": True, "content": {"role": "user", "parts": [{"text": f"u{i}"}]}, "items": []})
        entries.append({"cut": False, "content": {"role": "model", "parts": [{"functionCall": {"name": "open_page"}}]}, "items": []})
        entries.append({"cut": False, "content": {"role": "user", "parts": [{"functionResponse": {"name": "open_page"}}]}, "items": []})
    trimmed = routes._trim_entries(entries)
    assert len(trimmed) <= routes.MAX_ENTRIES
    assert trimmed[0]["cut"] is True
    assert trimmed[0]["content"]["parts"][0]["text"].startswith("u")


def test_card_outcomes_sent_to_model_in_alternating_order(helper_env):
    _agree(helper_env)
    info = {"owner_id": helper_env.owner.id, "email": helper_env.owner.email}

    def make_card(name):
        with helper_env.app.app_context():
            return routes._store_card(
                info,
                "/clients/new",
                1,
                [{"name": "name", "value": name}],
                None,
                False,
                browser.Prepared(
                    endpoint="clients.new",
                    method="POST",
                    path="/clients/new",
                    body=[("csrf", "x"), ("name", name)],
                    title="Add client",
                    button="Save",
                    changes=[("Name", "", name)],
                    mode="ask",
                ),
                target="client Acme",
            )

    def assert_alternating(contents):
        for a, b in zip(contents, contents[1:]):
            assert a["role"] != b["role"], contents

    # First turn creates a baseline model reply
    assert helper_env.owner.post("/assistant/say", {"text": "Start"}).status_code == 200

    # Yes -> saved outcome in history and alternating roles
    c_yes = make_card("Acme")
    r_yes = helper_env.owner.post("/assistant/confirm", {"id": c_yes["id"], "answer": "yes"})
    assert r_yes.status_code == 200
    done_text = r_yes.get_json()["items"][0]["text"]
    assert done_text == "Saved: Add client"
    assert "done" not in done_text.lower()

    assert helper_env.owner.post("/assistant/say", {"text": "Status?"}).status_code == 200
    sent_yes = helper_env.calls["generate"][-1][1]
    assert_alternating(sent_yes)
    last_text = " ".join(p.get("text", "") for p in sent_yes[-1]["parts"])
    assert "Saved: Add client" in last_text
    assert "Status?" in last_text

    # No -> cancelled outcome in history and alternating roles
    c_no = make_card("Beta")
    r_no = helper_env.owner.post("/assistant/confirm", {"id": c_no["id"], "answer": "no"})
    assert r_no.status_code == 200
    assert helper_env.owner.post("/assistant/say", {"text": "Now?"}).status_code == 200
    sent_no = helper_env.calls["generate"][-1][1]
    assert_alternating(sent_no)
    last_no = " ".join(p.get("text", "") for p in sent_no[-1]["parts"])
    assert "Cancelled" in last_no

    # Gone -> no longer valid outcome in history and alternating roles
    c_gone = make_card("Gamma")
    def fail_prepare(*args, **kwargs):
        raise browser.Refused("gone")
    helper_env.monkeypatch.setattr(browser, "prepare", fail_prepare)
    r_gone = helper_env.owner.post("/assistant/confirm", {"id": c_gone["id"], "answer": "yes"})
    assert r_gone.status_code == 409
    assert helper_env.owner.post("/assistant/say", {"text": "What happened?"}).status_code == 200
    sent_gone = helper_env.calls["generate"][-1][1]
    assert_alternating(sent_gone)
    last_gone = " ".join(p.get("text", "") for p in sent_gone[-1]["parts"])
    assert "no longer valid" in last_gone.lower()


def test_ask_tool_reply_and_system_prompt_rules(helper_env):
    _agree(helper_env)
    with helper_env.app.app_context():
        system = routes._system_prompt()
        system_low = system.lower()
        assert "nothing is saved yet" in system_low
        assert "markdown" in system_low
        assert "open the page again" in system_low
        assert "never answer it from the chat" in system_low
        assert "no page answers it" in system_low
        about_low = helper_rules.ABOUT.lower()
        assert "waiting for a yes" in about_low
        assert "home page" in about_low
        assert "not the assistant's own cards" in about_low
        assert "save draft" in about_low
        info = {"owner_id": helper_env.owner.id, "email": helper_env.owner.email}
        result, produced = routes._run_tool(
            info,
            "use_form",
            {"path": "/clients/new", "form": 1, "fields": [{"name": "name", "value": "Acme"}]},
        )
        assert produced[0]["kind"] == "card"
        assert result["saved"] is False
        assert "nothing is saved yet" in result["message"].lower()


def test_strip_marks_plain_text():
    raw = "### Summary\nThe **total** is *1500*.\n* First item\nUse `code` and 2 * 3 = 6."
    cleaned = routes._strip_marks(raw)
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "###" not in cleaned
    assert "The total is 1500." in cleaned
    assert "- First item" in cleaned
    assert "2 * 3 = 6" in cleaned


def test_parser_uses_h1_for_heading_and_strips_hint_from_label(make_app, monkeypatch):
    app = make_app()
    monkeypatch.setattr(helper_rules, "PAGES", {"home.index"})
    monkeypatch.setattr(helper_rules, "ACTIONS", {"clients.new": "ask"})
    html = (
        "<html><head><title>Add a visit - SmritiCare</title></head>"
        "<body><main><h1>Add a visit</h1>"
        "<form method='post' action='/clients/new'>"
        "<label>Price (Rs) <input type='text' name='price'> "
        "<span class='hint'>Normal value (Rs)</span></label>"
        "<button type='submit'>Save visit</button>"
        "</form></main></body></html>"
    )
    with app.test_request_context("/"):
        ctx = browser._context()
        page, _errors = browser._parse_html(html, "/", 200, ctx)
        assert page.heading == "Add a visit"
        assert "SmritiCare" not in page.heading
        assert len(page.forms) == 1
        assert page.forms[0].fields[0].label == "Price (Rs)"

        monkeypatch.setattr(browser, "_open", lambda _ctx, _path: page)
        prepared = browser.prepare("/", 1, {"price": "500"})
        assert prepared.title == "Add a visit"
        assert "SmritiCare" not in prepared.title


def test_parse_token_count_silly_values():
    assert routes._parse_token_count("1234") == 1234
    assert routes._parse_token_count(" 42 ") == 42
    assert routes._parse_token_count("99999999") == routes.MAX_LIVE_TOKENS
    assert routes._parse_token_count("-10") == 0
    assert routes._parse_token_count("12.5") == 0
    assert routes._parse_token_count("1e6") == 0
    assert routes._parse_token_count("NaN") == 0
    assert routes._parse_token_count("abc") == 0
    assert routes._parse_token_count("") == 0
    assert routes._parse_token_count(None) == 0
    assert routes._parse_token_count(True) == 0


def test_live_start_and_end_real_usage_owner_and_double_end(make_app, monkeypatch, fake_clock):
    app = make_app(
        GEMINI_API_KEY="test-key-not-real",
        VOICE_SECONDS_DAILY=120,
        LIVE_STARTS_DAILY=4,
    )
    owner = Owner(app, login="user", email="user@example.com")
    other = Owner(app, login="other", email="other@example.com")
    monkeypatch.setattr(
        gemini,
        "live_token",
        lambda system, tools, seconds, handle=None: {"token": "tok-real", "model": "gemini-3.8-live", "expires": "2026-12-27T14:00:00Z"},
    )
    assert owner.post("/assistant/agree").status_code == 200
    assert other.post("/assistant/agree").status_code == 200

    start = owner.post("/assistant/live/start")
    assert start.status_code == 200
    grant_id = start.get_json()["grant_id"]
    assert start.get_json()["seconds"] == pytest.approx(60.0)

    with app.app_context():
        mdb = db.mongo()
        doc = mdb["ai_calls"].find_one({"grant_id": grant_id})
        assert doc is not None
        assert doc["kind"] == "live"
        assert doc["estimated"] is True
        assert doc["settled"] is False
        assert doc["seconds"] == pytest.approx(60.0)

    # Another owner cannot settle this grant.
    wrong = other.post("/assistant/live/end", {
        "grant_id": grant_id,
        "prompt_text_tokens": "5000",
    })
    assert wrong.status_code == 200
    with app.app_context():
        assert db.mongo()["ai_calls"].find_one({"grant_id": grant_id})["settled"] is False

    # Right owner settles with turn totals + silly values; no refund for live token.
    fake_clock.forward(seconds=15)
    end1 = owner.post("/assistant/live/end", {
        "grant_id": grant_id,
        "used": "1",
        "prompt_text_tokens": "30764",
        "prompt_audio_tokens": "-99",
        "response_text_tokens": "12.5",
        "response_audio_tokens": "99999999",
    })
    assert end1.status_code == 200
    with app.app_context():
        mdb = db.mongo()
        doc = mdb["ai_calls"].find_one({"grant_id": grant_id})
        assert doc["settled"] is True
        assert doc["seconds"] == pytest.approx(60.0)
        assert doc["tokens_in"] == 30764
        assert doc["tokens_out"] == routes.MAX_LIVE_TOKENS
        first_cost = doc["micro_usd"]

    # Second end call is ignored.
    end2 = owner.post("/assistant/live/end", {
        "grant_id": grant_id,
        "prompt_text_tokens": "1",
        "response_audio_tokens": "1",
    })
    assert end2.status_code == 200
    with app.app_context():
        doc2 = db.mongo()["ai_calls"].find_one({"grant_id": grant_id})
        assert doc2["micro_usd"] == first_cost
        assert usage.voice_left("user@example.com") == pytest.approx(60.0)


def test_no_target_no_card_and_changed_target_invalidates_card(helper_env):
    _agree(helper_env)
    info = {"owner_id": helper_env.owner.id, "email": helper_env.owner.email}

    # No target line -> no card, model told it could not be prepared
    helper_env.monkeypatch.setattr(helper_rules, "target", lambda path, values: "")
    with helper_env.app.app_context():
        result, produced = routes._run_tool(
            info,
            "use_form",
            {"path": "/clients/new", "form": 1, "fields": [{"name": "name", "value": "Acme"}]},
        )
    assert produced == []
    assert "error" in result
    assert "could not be prepared" in result["error"].lower()

    # Store card with target "client Acme", then change target before confirm -> 409 gone
    with helper_env.app.app_context():
        card_item = routes._store_card(
            info,
            "/clients/new",
            1,
            [{"name": "name", "value": "Acme"}],
            None,
            False,
            browser.Prepared(
                endpoint="clients.new",
                method="POST",
                path="/clients/new",
                body=[("csrf", "x"), ("name", "Acme")],
                title="Add client",
                button="Save",
                changes=[("Name", "", "Acme")],
                mode="ask",
            ),
            target="client Acme",
        )
    helper_env.monkeypatch.setattr(helper_rules, "target", lambda path, values: "client Other")
    res = helper_env.owner.post("/assistant/confirm", {"id": card_item["id"], "answer": "yes"})
    assert res.status_code == 409
    assert helper_env.calls["send"] == []
    with helper_env.app.app_context():
        doc = db.mongo()["helper_cards"].find_one({"_id": card_item["id"]})
        assert doc["state"] == "gone"


def test_card_renders_target_and_unchanged_defaults_without_was_will_be(make_app, monkeypatch):
    app = make_app(GEMINI_API_KEY="test-key-not-real")
    owner = Owner(app, login="user", email="user@example.com")
    cid = owner.client(name="Sharma Foods", contact="Neha")
    owner.project(title="Website", price="50000", client_id=cid)
    monkeypatch.setattr(usage, "take_chat", lambda email: True)
    monkeypatch.setattr(usage, "voice_left", lambda email: 120.0)
    monkeypatch.setattr(usage, "record", lambda *args, **kwargs: None)
    assert owner.post("/assistant/agree").status_code == 200

    step = {"i": 0}

    def fake_gen(system, contents, tools):
        step["i"] += 1
        if step["i"] == 1:
            return gemini.Reply(
                content={"role": "model", "parts": [{"functionCall": {"name": "open_page", "args": {"path": "/extras/new"}}}]},
                text="",
                calls=[{"id": "c1", "name": "open_page", "args": {"path": "/extras/new"}}],
                usage={},
            )
        if step["i"] == 2:
            form_data = contents[-1]["parts"][0]["functionResponse"]["response"]["data"]["forms"][0]
            return gemini.Reply(
                content={"role": "model", "parts": [{"functionCall": {"name": "use_form", "args": {"path": "/extras/new", "form": form_data["number"], "fields": [{"name": "title", "value": "Banner"}, {"name": "price", "value": "500"}], "button": "draft"}}}]},
                text="",
                calls=[{"id": "c2", "name": "use_form", "args": {"path": "/extras/new", "form": form_data["number"], "fields": [{"name": "title", "value": "Banner"}, {"name": "price", "value": "500"}], "button": "draft"}}],
                usage={},
            )
        return gemini.Reply(content={"role": "model", "parts": [{"text": "Check card."}]}, text="Check card.", calls=[], usage={})

    monkeypatch.setattr(gemini, "generate", fake_gen)
    res = owner.post("/assistant/say", {"text": "Draft banner 500"})
    assert res.status_code == 200
    card = next(i for i in res.get_json()["items"] if i["kind"] == "card")
    assert "Website" in card["target"]
    assert "Sharma Foods" in card["target"]
    default_rows = [r for r in card["fields"] if not r[3]]
    assert any("Website" in r[2] for r in default_rows)
    changed_rows = [r for r in card["fields"] if r[3]]
    assert any(r[2] == "Banner" for r in changed_rows)

    html = owner.get("/assistant").get_data(as_text=True)
    assert "helper-target" in html
    assert "helper-same" in html
    assert "Website" in html


def test_live_start_handle_validation_and_refund_on_no_token(helper_env):
    _agree(helper_env)

    # Valid handle passed to gemini.live_token
    res = helper_env.owner.post("/assistant/live/start", {"handle": "abc_DEF-123./+="})
    assert res.status_code == 200
    assert helper_env.calls["live_token"][-1][3] == "abc_DEF-123./+="
    assert res.get_json()["seconds"] == pytest.approx(60.0)

    # Invalid handle rejected with 400
    bad_chars = helper_env.owner.post("/assistant/live/start", {"handle": "bad handle!"})
    assert bad_chars.status_code == 400
    too_long = helper_env.owner.post("/assistant/live/start", {"handle": "a" * 501})
    assert too_long.status_code == 400

    # Google gives no token -> refunded
    left_before = helper_env.voice["left"]

    def fail_token(system, tools, seconds, handle=None):
        raise gemini.Unavailable("busy")

    helper_env.monkeypatch.setattr(gemini, "live_token", fail_token)
    fail_res = helper_env.owner.post("/assistant/live/start")
    assert fail_res.status_code == 503
    assert helper_env.voice["left"] == pytest.approx(left_before)


def test_speak_cuts_at_sentence_end_to_granted_seconds(helper_env):
    _agree(helper_env)
    long_reply = "First short sentence. " * 60  # > 1300 chars
    helper_env.monkeypatch.setattr(
        gemini,
        "generate",
        lambda system, contents, tools: gemini.Reply(
            content={"role": "model", "parts": [{"text": long_reply}]},
            text=long_reply,
            calls=[],
            usage={},
        ),
    )
    say = helper_env.owner.post("/assistant/say", {"text": "Long"})
    reply_n = say.get_json()["items"][1]["n"]

    # Full 60 s cap -> <= 780 chars, ends with '.'
    sp = helper_env.owner.post("/assistant/speak", {"number": str(reply_n)})
    assert sp.status_code == 200
    sent_text = helper_env.calls["speak"][-1]
    assert len(sent_text) <= 60 * 13
    assert sent_text.endswith(".")

    # Only 4 s left -> <= 52 chars, ends with '.'
    helper_env.voice["left"] = 4.0
    sp2 = helper_env.owner.post("/assistant/speak", {"number": str(reply_n)})
    assert sp2.status_code == 200
    sent_text2 = helper_env.calls["speak"][-1]
    assert len(sent_text2) <= 4 * 13
    assert sent_text2.endswith(".")


def test_at_most_two_now_actions_per_message(helper_env):
    _agree(helper_env)
    helper_env.monkeypatch.setattr(
        browser,
        "prepare",
        lambda path, form, values, button=None, photo=False: browser.Prepared(
            endpoint="clients.new",
            method="POST",
            path="/clients/new",
            body=[("csrf", "x"), ("name", values.get("name", ""))],
            title="Add client",
            button="Save",
            changes=[("Name", "", values.get("name", ""))],
            mode="now",
        ),
    )
    step = {"i": 0}

    def fake_gen(system, contents, tools):
        step["i"] += 1
        if step["i"] == 1:
            calls = [
                {"id": f"c{n}", "name": "use_form", "args": {"path": "/clients/new", "form": 1, "fields": [{"name": "name", "value": f"C{n}"}]}}
                for n in (1, 2, 3)
            ]
            return gemini.Reply(
                content={"role": "model", "parts": [{"functionCall": c} for c in calls]},
                text="",
                calls=calls,
                usage={},
            )
        return gemini.Reply(content={"role": "model", "parts": [{"text": "Done two, one card."}]}, text="Done two, one card.", calls=[], usage={})

    helper_env.monkeypatch.setattr(gemini, "generate", fake_gen)
    res = helper_env.owner.post("/assistant/say", {"text": "Add three clients"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(helper_env.calls["send"]) == 2
    assert len([i for i in items if i["kind"] == "done"]) == 2
    assert len([i for i in items if i["kind"] == "card"]) == 1


def test_expired_photos_and_cards_deleted_on_read(helper_env, fake_clock):
    _agree(helper_env)
    info = {"owner_id": helper_env.owner.id, "email": helper_env.owner.email}
    with helper_env.app.app_context():
        mdb = db.mongo()
        pid = routes._store_photo(info["owner_id"], info["email"], b"img", "image/png")
        card = routes._store_card(
            info,
            "/clients/new",
            1,
            [{"name": "name", "value": "Old"}],
            None,
            False,
            browser.Prepared(
                endpoint="clients.new",
                method="POST",
                path="/clients/new",
                body=[("name", "Old")],
                title="Add client",
                button="Save",
                changes=[("Name", "", "Old")],
                mode="ask",
            ),
            target="client Old",
        )
        fake_clock.forward(seconds=routes.CHAT_TTL + 1)
        assert routes._load_photo(info["owner_id"], info["email"], pid) is None
        assert mdb["helper_photos"].count_documents({"_id": pid}) == 0

        entries = [{"cut": True, "content": {"role": "user", "parts": [{"text": "hi"}]}, "items": [card]}]
        shown = routes._visible_items(entries, info["owner_id"], info["email"])
        assert shown[0]["state"] == "gone"
        assert mdb["helper_cards"].count_documents({"_id": card["id"]}) == 0
