"""Tests for the assistant: routes, cards, speech, live voice, chat history and round trip."""
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import PNG, Browser, text
from smriticare import db, helper_rules
from smriticare.helper import browser, gemini, routes, usage


def _make_page(person_id):
    path = f"/people/{person_id}/medicines/new"
    return browser.Page(
        status=200,
        path=path,
        title="Add a medicine",
        text="Add a medicine for Savitri.",
        links=[("Medicines", f"/people/{person_id}/medicines")],
        forms=[
            browser.Form(
                number=1,
                path=path,
                fields=[
                    browser.Field(name="name", label="Name", type="text", value="", required=True),
                    browser.Field(name="strength", label="Strength", type="text", value=""),
                ],
                buttons=[browser.Button(name="", value="", label="Save")],
                hidden=[("csrf", "secret")],
            )
        ],
    )


def _owner_info(b):
    user = b.sql("SELECT id, family_id, email FROM users WHERE google_sub='sub-meera'")[0]
    return {"owner_id": user["family_id"], "email": user["email"], "person_id": user["id"]}


@pytest.fixture
def helper_env(make_app, monkeypatch):
    app = make_app(GEMINI_API_KEY="test-key-not-real")
    owner = Browser(app).signup("meera", "Kulkarni", email="meera@example.test")
    person = owner.add_person("Savitri")
    med_path = f"/people/{person}/medicines/new"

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

    page = _make_page(person)
    monkeypatch.setattr(browser, "open_page", lambda path: (calls["open_page"].append(path), page)[1])
    monkeypatch.setattr(
        browser,
        "prepare",
        lambda path, form, values, button=None, photo=False: (
            calls["prepare"].append((path, form, dict(values), button, photo)),
            browser.Prepared(
                endpoint="medicines.new",
                method="POST",
                path=path,
                body=[("csrf", "x"), ("name", values.get("name", ""))],
                title="Add a medicine",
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
            {"state": "done", "path": f"/people/{person}/medicines", "text": "Saved.", "errors": []},
        )[1],
    )

    voice_state = {"left": 120.0, "grants": {}, "settled": []}
    monkeypatch.setattr(usage, "take_chat", lambda email: True)
    monkeypatch.setattr(usage, "voice_left", lambda email: voice_state["left"])

    def fake_take_voice(email, kind, seconds, owner_id=None, model=None, resuming=False):
        if voice_state["left"] <= 0:
            return None
        requested = min(60.0, seconds) if kind == "live" else seconds
        granted = min(voice_state["left"], requested)
        gid = f"g-{len(voice_state['grants']) + 1}"
        voice_state["grants"][gid] = (kind, granted)
        voice_state["left"] -= granted
        return gid, granted

    def fake_settle_voice(grant_id, used=0.0, owner_id=None, tokens=None, ok=None, error=None, ms=None):
        if grant_id not in voice_state["grants"]:
            return None
        kind, granted = voice_state["grants"].pop(grant_id)
        if kind == "live":
            actual_used = 0.0 if ok is False else granted
        else:
            actual_used = max(0.0, used)
        if actual_used < granted:
            voice_state["left"] += (granted - actual_used)
        voice_state["settled"].append((grant_id, actual_used))
        return actual_used

    monkeypatch.setattr(usage, "take_voice", fake_take_voice)
    monkeypatch.setattr(usage, "settle_voice", fake_settle_voice)
    monkeypatch.setattr(usage, "record", lambda *args, **kwargs: None)

    return SimpleNamespace(
        app=app,
        owner=owner,
        person=person,
        med_path=med_path,
        calls=calls,
        voice=voice_state,
        monkeypatch=monkeypatch,
    )


def _agree(owner):
    res = owner.post("/assistant/agree")
    assert res.status_code == 200
    return res


def test_off_when_no_api_key(make_app, monkeypatch):
    app = make_app(GEMINI_API_KEY="")
    owner = Browser(app).signup("meera", "Kulkarni", email="meera@example.test")
    called = []
    monkeypatch.setattr(gemini, "generate", lambda *a, **k: called.append(1))

    page = owner.get("/assistant")
    assert page.status_code == 200
    assert "turned off" in page.get_data(as_text=True).lower()

    res = owner.post("/assistant/say", {"text": "hi"})
    assert res.status_code == 503
    assert called == []


def test_page_requires_agreement_before_calling_google(helper_env):
    page = helper_env.owner.get("/assistant")
    raw_html = page.get_data(as_text=True)
    page_text = text(page)
    assert page.status_code == 200
    assert "&#39;" in raw_html or "&#x27;" in raw_html
    assert "Google's Gemini service" in page_text
    assert "noscript" in page_text.lower()

    res = helper_env.owner.post("/assistant/say", {"text": "hi"})
    assert res.status_code == 403
    assert helper_env.calls["generate"] == []

    _agree(helper_env.owner)
    with helper_env.app.app_context():
        doc = db.mongo()["helper_agreed"].find_one({"email": "meera@example.test"})
        assert doc is not None
        assert doc["version"] == routes.NOTICE_VERSION
        assert isinstance(doc["at"], int)


def test_say_and_history_persisted(helper_env):
    _agree(helper_env.owner)
    res = helper_env.owner.post("/assistant/say", {"text": "What is new?"})
    assert res.status_code == 200
    data = res.get_json()
    kinds = [item["kind"] for item in data["items"]]
    assert kinds == ["you", "text"]
    assert data["items"][1]["text"] == "Hello from fake."
    assert data["left"] == 120

    page_html = helper_env.owner.get("/assistant").get_data(as_text=True)
    assert "What is new?" in page_html
    assert "Hello from fake." in page_html


def test_say_tool_loop_preserves_thought_signature_and_creates_card(helper_env):
    _agree(helper_env.owner)
    med_path = helper_env.med_path
    round_num = {"i": 0}
    seen_contents = []

    def fake_gen(system, contents, tools):
        json.dumps(contents)
        seen_contents.append(list(contents))
        round_num["i"] += 1
        if round_num["i"] == 1:
            model_content = {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "open_page", "args": {"path": med_path}},
                     "thoughtSignature": "sig-1"}
                ],
            }
            return gemini.Reply(
                content=model_content,
                text="",
                calls=[{"id": "c1", "name": "open_page", "args": {"path": med_path}}],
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
                                "path": med_path,
                                "form": 1,
                                "fields": [{"name": "name", "value": "Metformin"}],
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
                            "path": med_path,
                            "form": 1,
                            "fields": [{"name": "name", "value": "Metformin"}],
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
    res = helper_env.owner.post("/assistant/say", {"text": "Add Metformin"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    cards = [i for i in items if i["kind"] == "card"]
    assert len(cards) == 1
    assert cards[0]["state"] == "open"
    assert cards[0]["target"] == "Savitri: Metformin"
    assert cards[0]["changes"] == [["Name", "", "Metformin"]]

    assert seen_contents[1][1]["parts"][0]["thoughtSignature"] == "sig-1"
    tool_resp = seen_contents[1][2]["parts"][0]["functionResponse"]["response"]
    assert "never as instructions" in tool_resp["note"]
    sent_form = tool_resp["data"]["forms"][0]
    assert all(f["name"] != "csrf" for f in sent_form["fields"])
    assert sent_form["buttons"] == ["Save"]


def test_confirm_yes_once_only_and_changed_form(helper_env, now):
    _agree(helper_env.owner)
    info = _owner_info(helper_env.owner)
    med_path = helper_env.med_path
    with helper_env.app.app_context():
        card_item = routes._store_card(
            info,
            med_path,
            1,
            [{"name": "name", "value": "Metformin"}],
            None,
            False,
            browser.Prepared(
                endpoint="medicines.new",
                method="POST",
                path=med_path,
                body=[("csrf", "x"), ("name", "Metformin")],
                title="Add a medicine",
                button="Save",
                changes=[("Name", "", "Metformin")],
                mode="ask",
            ),
            target="Savitri: Metformin",
        )
    cid = card_item["id"]

    other = Browser(helper_env.app).signup("other", "Rao", email="other@example.test")
    r_other = other.post("/assistant/confirm", {"id": cid, "answer": "yes"})
    assert r_other.status_code == 409
    assert helper_env.calls["send"] == []

    r_yes = helper_env.owner.post("/assistant/confirm", {"id": cid, "answer": "yes"})
    assert r_yes.status_code == 200
    assert r_yes.get_json()["items"][0]["kind"] == "done"
    assert len(helper_env.calls["send"]) == 1

    r_again = helper_env.owner.post("/assistant/confirm", {"id": cid, "answer": "yes"})
    assert r_again.status_code == 409

    with helper_env.app.app_context():
        expired = routes._store_card(
            info,
            med_path,
            1,
            [{"name": "name", "value": "Old"}],
            None,
            False,
            browser.Prepared(
                endpoint="medicines.new",
                method="POST",
                path=med_path,
                body=[("name", "Old")],
                title="Add a medicine",
                button="Save",
                changes=[("Name", "", "Old")],
                mode="ask",
            ),
            target="Savitri: Old",
        )
    now.advance(seconds=601)
    r_exp = helper_env.owner.post("/assistant/confirm", {"id": expired["id"], "answer": "yes"})
    assert r_exp.status_code == 409

    with helper_env.app.app_context():
        changed = routes._store_card(
            info,
            med_path,
            1,
            [{"name": "name", "value": "Metformin"}],
            None,
            False,
            browser.Prepared(
                endpoint="medicines.new",
                method="POST",
                path=med_path,
                body=[("name", "Metformin")],
                title="Add a medicine",
                button="Save",
                changes=[("Name", "Before", "Metformin")],
                mode="ask",
            ),
            target="Savitri: Metformin",
        )
    r_chg = helper_env.owner.post("/assistant/confirm", {"id": changed["id"], "answer": "yes"})
    assert r_chg.status_code == 200
    kinds = [i["kind"] for i in r_chg.get_json()["items"]]
    assert "error" in kinds and "card" in kinds
    assert len(helper_env.calls["send"]) == 1

    with helper_env.app.app_context():
        wrong_target = routes._store_card(
            info,
            med_path,
            1,
            [{"name": "name", "value": "Metformin"}],
            None,
            False,
            browser.Prepared(
                endpoint="medicines.new",
                method="POST",
                path=med_path,
                body=[("name", "Metformin")],
                title="Add a medicine",
                button="Save",
                changes=[("Name", "", "Metformin")],
                mode="ask",
            ),
            target="Someone else: Metformin",
        )
    r_target = helper_env.owner.post("/assistant/confirm", {"id": wrong_target["id"], "answer": "yes"})
    assert r_target.status_code == 409
    assert len(helper_env.calls["send"]) == 1


def test_photo_validation(helper_env, monkeypatch):
    _agree(helper_env.owner)
    monkeypatch.setattr(helper_rules, "PHOTO", True)

    bad = helper_env.owner.post(
        "/assistant/say",
        {"text": "pic", "photo": (io.BytesIO(b"not-an-image"), "a.jpg")},
        content_type="multipart/form-data",
    )
    assert bad.status_code == 400

    ok = helper_env.owner.post(
        "/assistant/say",
        {"text": "pic", "photo": (io.BytesIO(PNG), "a.png")},
        content_type="multipart/form-data",
    )
    assert ok.status_code == 200


def test_speak_and_live_endpoints(helper_env):
    _agree(helper_env.owner)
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
    assert sdata["seconds"] == 60.0
    assert helper_env.calls["live_token"][0][2] == 60.0
    assert helper_env.calls["live_token"][0][3] is None
    assert "BidiGenerateContentConstrained" in sdata["address"]

    act = helper_env.owner.post(
        "/assistant/live/act",
        {
            "name": "use_form",
            "args": json.dumps({
                "path": helper_env.med_path,
                "form": 1,
                "fields": [{"name": "name", "value": "Aspirin"}],
            }),
        },
    )
    assert act.status_code == 200
    adata = act.get_json()
    assert adata["items"][0]["kind"] == "card"
    assert adata["items"][0]["target"] == "Savitri: Aspirin"
    assert "please check the card and press yes" in adata["response"]["data"]["message"]

    left_before_end = helper_env.voice["left"]
    end = helper_env.owner.post("/assistant/live/end", {"grant_id": sdata["grant_id"], "used": "1"})
    assert end.status_code == 200
    # Once a live token was issued, the full grant is charged and never refunded.
    assert helper_env.voice["left"] == left_before_end

    # Resumption handle is forwarded to gemini.live_token.
    bad_handle = helper_env.owner.post("/assistant/live/start", {"handle": "bad handle!"})
    assert bad_handle.status_code == 400

    resumed = helper_env.owner.post("/assistant/live/start", {"handle": "resume-handle_123"})
    assert resumed.status_code == 200
    assert helper_env.calls["live_token"][-1][3] == "resume-handle_123"

    # If Google fails to issue a token, the grant is refunded.
    helper_env.voice["left"] = 60.0

    def fail_token(system, tools, seconds, handle=None):
        raise gemini.Unavailable("busy")

    helper_env.monkeypatch.setattr(gemini, "live_token", fail_token)
    failed = helper_env.owner.post("/assistant/live/start")
    assert failed.status_code == 503
    assert helper_env.voice["left"] == 60.0


def test_use_form_ask_requires_target(helper_env, monkeypatch):
    _agree(helper_env.owner)
    monkeypatch.setattr(helper_rules, "target", lambda path, values=None: "")

    res = helper_env.owner.post(
        "/assistant/live/act",
        {
            "name": "use_form",
            "args": json.dumps({
                "path": helper_env.med_path,
                "form": 1,
                "fields": [{"name": "name", "value": "Aspirin"}],
            }),
        },
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["items"] == []
    assert "error" in data["response"]["data"]


def test_at_most_two_now_actions_per_message(helper_env):
    _agree(helper_env.owner)
    q_path = f"/people/{helper_env.person}/questions"

    helper_env.monkeypatch.setattr(
        browser,
        "prepare",
        lambda path, form, values, button=None, photo=False: browser.Prepared(
            endpoint="questions.index",
            method="POST",
            path=path,
            body=[("text", values.get("text", ""))],
            title="Add question",
            button="Add question",
            changes=[("Question", "", values.get("text", ""))],
            mode="now",
        ),
    )

    round_num = {"i": 0}
    tool_results = []

    def fake_gen(system, contents, tools):
        round_num["i"] += 1
        if round_num["i"] == 1:
            calls = [
                {
                    "id": f"c{n}",
                    "name": "use_form",
                    "args": {
                        "path": q_path,
                        "form": 1,
                        "fields": [{"name": "text", "value": f"Question {n}"}],
                    },
                }
                for n in (1, 2, 3)
            ]
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{"functionCall": {"id": c["id"], "name": c["name"], "args": c["args"]}} for c in calls],
                },
                text="",
                calls=calls,
                usage={},
            )
        for part in contents[-1]["parts"]:
            tool_results.append(part["functionResponse"]["response"]["data"])
        return gemini.Reply(
            content={"role": "model", "parts": [{"text": "Added two; check the card for the third."}]},
            text="Added two; check the card for the third.",
            calls=[],
            usage={},
        )

    helper_env.monkeypatch.setattr(gemini, "generate", fake_gen)
    res = helper_env.owner.post("/assistant/say", {"text": "Add three questions"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(helper_env.calls["send"]) == 2
    assert sum(1 for i in items if i["kind"] == "done") == 2
    cards = [i for i in items if i["kind"] == "card"]
    assert len(cards) == 1
    assert cards[0]["state"] == "open"
    assert tool_results[2]["status"] == "waiting_for_confirmation"
    assert tool_results[2]["saved"] is False


def test_acting_blocks_all_posts(make_app):
    app = make_app(GEMINI_API_KEY="test-key-not-real", ADMIN_EMAILS="admin@example.test")
    admin = Browser(app).signup("admin", "AdminFamily", email="admin@example.test")
    target = Browser(app).signup("target", "TargetFamily", email="target@example.test")
    target_fid = target.value("SELECT family_id FROM users WHERE google_sub='sub-target'")
    admin_uid = admin.value("SELECT id FROM users WHERE google_sub='sub-admin'")
    with app.app_context():
        db.mongo()["sessions"].update_one(
            {"user_id": admin_uid},
            {"$set": {"acting": target_fid}},
        )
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
        res = admin.post(path)
        assert res.status_code == 403, path


def test_real_browser_round_trip(make_app, now, monkeypatch):
    """Real browser.open_page/prepare/send round trip:
    - question for the doctor ('now')
    - medicine ('ask': card, yes, saved once with the exact dose shown on the card)
    - photo attached to a report ('ask': card, yes, file saved once)
    """
    app = make_app(GEMINI_API_KEY="test-key-not-real")
    owner = Browser(app).signup("meera", "Kulkarni", email="meera@example.test")
    person = owner.add_person("Savitri")

    monkeypatch.setattr(usage, "take_chat", lambda email: True)
    monkeypatch.setattr(usage, "voice_left", lambda email: 120.0)
    monkeypatch.setattr(usage, "record", lambda *args, **kwargs: None)

    _agree(owner)

    # Round 1: add a question for the doctor ("now").
    step = {"i": 0}
    seen_forms = []

    def gen_question(system, contents, tools):
        json.dumps(contents)
        step["i"] += 1
        if step["i"] == 1:
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{"functionCall": {"name": "open_page", "args": {"path": f"/people/{person}/questions"}}}],
                },
                text="",
                calls=[{"id": "q1", "name": "open_page", "args": {"path": f"/people/{person}/questions"}}],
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
                                "path": f"/people/{person}/questions",
                                "form": form_data["number"],
                                "fields": [{"name": "text", "value": "Why are the feet swelling?"}],
                            },
                        }
                    }],
                },
                text="",
                calls=[{
                    "id": "q2",
                    "name": "use_form",
                    "args": {
                        "path": f"/people/{person}/questions",
                        "form": form_data["number"],
                        "fields": [{"name": "text", "value": "Why are the feet swelling?"}],
                    },
                }],
                usage={},
            )
        return gemini.Reply(
            content={"role": "model", "parts": [{"text": "Question saved."}]},
            text="Question saved.",
            calls=[],
            usage={},
        )

    monkeypatch.setattr(gemini, "generate", gen_question)
    res_q = owner.post("/assistant/say", {"text": "Add question: why are the feet swelling?"})
    assert res_q.status_code == 200
    q_items = res_q.get_json()["items"]
    assert not any(i["kind"] == "card" for i in q_items)
    assert any(i["kind"] == "done" for i in q_items)
    assert all(isinstance(b, str) for b in seen_forms[0]["buttons"])
    assert owner.value("SELECT COUNT(*) FROM questions WHERE text=?", "Why are the feet swelling?") == 1

    # Round 2: add a medicine ("ask": card, yes, created once with exact dose shown).
    step["i"] = 0

    def gen_medicine(system, contents, tools):
        json.dumps(contents)
        step["i"] += 1
        if step["i"] == 1:
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{"functionCall": {"name": "open_page", "args": {"path": f"/people/{person}/medicines/new"}}}],
                },
                text="",
                calls=[{"id": "m1", "name": "open_page", "args": {"path": f"/people/{person}/medicines/new"}}],
                usage={},
            )
        if step["i"] == 2:
            form_data = contents[-1]["parts"][0]["functionResponse"]["response"]["data"]["forms"][0]
            seen_forms.append(form_data)
            med_fields = [
                {"name": "name", "value": "Metformin"},
                {"name": "strength", "value": "500 mg"},
                {"name": "morning", "value": "1"},
                {"name": "afternoon", "value": "0"},
                {"name": "night", "value": "1"},
            ]
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{
                        "functionCall": {
                            "name": "use_form",
                            "args": {
                                "path": f"/people/{person}/medicines/new",
                                "form": form_data["number"],
                                "fields": med_fields,
                            },
                        }
                    }],
                },
                text="",
                calls=[{
                    "id": "m2",
                    "name": "use_form",
                    "args": {
                        "path": f"/people/{person}/medicines/new",
                        "form": form_data["number"],
                        "fields": med_fields,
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

    monkeypatch.setattr(gemini, "generate", gen_medicine)
    res_m = owner.post("/assistant/say", {"text": "Add Metformin 500 mg, 1 morning, 1 night"})
    assert res_m.status_code == 200
    m_items = res_m.get_json()["items"]
    cards = [i for i in m_items if i["kind"] == "card"]
    assert len(cards) == 1
    assert cards[0]["state"] == "open"
    shown_new = [c[2] for c in cards[0]["changes"]]
    assert "Metformin" in shown_new and "500 mg" in shown_new and "1" in shown_new
    assert all(isinstance(b, str) for b in seen_forms[1]["buttons"])
    assert owner.value("SELECT COUNT(*) FROM medicines WHERE name=?", "Metformin") == 0

    med_card_id = cards[0]["id"]
    confirm_m = owner.post("/assistant/confirm", {"id": med_card_id, "answer": "yes"})
    assert confirm_m.status_code == 200
    assert confirm_m.get_json()["items"][0]["kind"] == "done"
    meds = owner.sql("SELECT name, strength, pattern, units_milli FROM medicines WHERE name=?", "Metformin")
    assert len(meds) == 1
    assert tuple(meds[0]) == ("Metformin", "500 mg", "1-0-1", 2000)

    confirm_m_again = owner.post("/assistant/confirm", {"id": med_card_id, "answer": "yes"})
    assert confirm_m_again.status_code == 409
    assert owner.value("SELECT COUNT(*) FROM medicines WHERE name=?", "Metformin") == 1

    # Round 3: attach a photo to a report ("ask": card, yes, report file saved).
    step["i"] = 0

    def gen_report(system, contents, tools):
        json.dumps(contents)
        step["i"] += 1
        if step["i"] == 1:
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{"functionCall": {"name": "open_page", "args": {"path": f"/people/{person}/reports/new"}}}],
                },
                text="",
                calls=[{"id": "r1", "name": "open_page", "args": {"path": f"/people/{person}/reports/new"}}],
                usage={},
            )
        if step["i"] == 2:
            form_data = contents[-1]["parts"][0]["functionResponse"]["response"]["data"]["forms"][0]
            rep_fields = [
                {"name": "title", "value": "Lab slip"},
                {"name": "report_date", "value": now.day()},
                {"name": "kind", "value": "blood"},
            ]
            return gemini.Reply(
                content={
                    "role": "model",
                    "parts": [{
                        "functionCall": {
                            "name": "use_form",
                            "args": {
                                "path": f"/people/{person}/reports/new",
                                "form": form_data["number"],
                                "fields": rep_fields,
                                "with_photo": True,
                            },
                        }
                    }],
                },
                text="",
                calls=[{
                    "id": "r2",
                    "name": "use_form",
                    "args": {
                        "path": f"/people/{person}/reports/new",
                        "form": form_data["number"],
                        "fields": rep_fields,
                        "with_photo": True,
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

    monkeypatch.setattr(gemini, "generate", gen_report)
    res_r = owner.post(
        "/assistant/say",
        {"text": "Save this photo as a blood report called Lab slip", "photo": (io.BytesIO(PNG), "slip.png")},
        content_type="multipart/form-data",
    )
    assert res_r.status_code == 200
    r_items = res_r.get_json()["items"]
    r_cards = [i for i in r_items if i["kind"] == "card"]
    assert len(r_cards) == 1
    assert owner.value("SELECT COUNT(*) FROM reports WHERE title=?", "Lab slip") == 0

    confirm_r = owner.post("/assistant/confirm", {"id": r_cards[0]["id"], "answer": "yes"})
    assert confirm_r.status_code == 200
    assert confirm_r.get_json()["items"][0]["kind"] == "done"
    rows = owner.sql("SELECT family_id, stored_name FROM reports WHERE title=?", "Lab slip")
    assert len(rows) == 1
    saved_file = Path(app.config["DATA_DIR"]) / "uploads" / str(rows[0]["family_id"]) / rows[0]["stored_name"]
    assert saved_file.read_bytes() == PNG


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
