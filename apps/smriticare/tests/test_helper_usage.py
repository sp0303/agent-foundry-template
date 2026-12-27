import base64
import io
import threading
import wave
from datetime import datetime, timezone

import pytest

from smriticare import auth, db
from smriticare.helper import forget, gemini, usage


def _pcm_bytes(samples=2400):
    return b"\x00\x00" * samples


def _wav_bytes(samples=2400, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(_pcm_bytes(samples))
    return buf.getvalue()


def test_gemini_off_when_no_key(app):
    app.config["GEMINI_API_KEY"] = ""
    with app.app_context():
        with pytest.raises(gemini.Unavailable) as exc:
            gemini.generate("sys", [], [])
        assert exc.value.reason == "off"
        assert str(exc.value) == "gemini unavailable: off"


def test_gemini_generate_preserves_content_and_calls(app, monkeypatch):
    seen = {}

    def fake_post(path, body):
        seen["path"] = path
        seen["body"] = body
        return {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {"text": "Checking now.", "thoughtSignature": "sig-123"},
                            {
                                "functionCall": {
                                    "id": "call-1",
                                    "name": "open_page",
                                    "args": {"path": "/"},
                                }
                            },
                        ],
                    }
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 100,
                "candidatesTokenCount": 20,
                "thoughtsTokenCount": 10,
            },
        }

    monkeypatch.setattr(gemini, "_post", fake_post)
    with app.app_context():
        reply = gemini.generate("be helpful", [{"role": "user", "parts": [{"text": "hi"}]}], [
            {"name": "open_page", "description": "Open a page"}
        ])
    assert seen["path"] == "v1beta/models/gemini-3.1-flash-lite:generateContent"
    assert seen["body"]["systemInstruction"] == {"parts": [{"text": "be helpful"}]}
    assert seen["body"]["tools"] == [{"functionDeclarations": [{"name": "open_page", "description": "Open a page"}]}]
    assert reply.content["parts"][0]["thoughtSignature"] == "sig-123"
    assert reply.text == "Checking now."
    assert reply.calls == [{"id": "call-1", "name": "open_page", "args": {"path": "/"}}]
    assert gemini.tool_reply(reply.calls[0], {"ok": True}) == {
        "functionResponse": {
            "name": "open_page",
            "id": "call-1",
            "response": {"ok": True},
        }
    }


def test_gemini_speak_wraps_l16_and_accepts_wav(app, monkeypatch):
    pcm = _pcm_bytes(24000)  # 1.0 second at 24 kHz mono 16-bit

    def fake_pcm(_path, _body):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/L16;rate=24000",
                                    "data": base64.b64encode(pcm).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {"candidatesTokenCount": 25},
        }

    monkeypatch.setattr(gemini, "_post", fake_pcm)
    with app.app_context():
        speech = gemini.speak("hello")
    assert speech.wav[:4] == b"RIFF"
    assert speech.seconds == pytest.approx(1.0, abs=0.01)

    wav = _wav_bytes(12000, 24000)

    def fake_wav(_path, _body):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/wav",
                                    "data": base64.b64encode(wav).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {},
        }

    monkeypatch.setattr(gemini, "_post", fake_wav)
    with app.app_context():
        speech2 = gemini.speak("hello again")
    assert speech2.wav == wav
    assert speech2.seconds == pytest.approx(0.5, abs=0.01)


def test_gemini_live_token_uses_real_time(app, monkeypatch, now):
    now.set(2020, 1, 1, 0, 0)
    seen = {}

    def fake_post(path, body):
        seen["path"] = path
        seen["body"] = body
        return {"name": "auth_tokens/abc"}

    monkeypatch.setattr(gemini, "_post", fake_post)
    before = datetime.now(timezone.utc)
    with app.app_context():
        result = gemini.live_token("sys", [], 60)
    assert seen["path"] == "v1alpha/auth_tokens"
    assert result["token"] == "auth_tokens/abc"
    assert result["model"] == "models/gemini-3.8-live"
    assert seen["body"]["uses"] == 1
    assert seen["body"]["bidiGenerateContentSetup"]["inputAudioTranscription"] == {}
    assert seen["body"]["bidiGenerateContentSetup"]["outputAudioTranscription"] == {}
    assert seen["body"]["bidiGenerateContentSetup"]["sessionResumption"] == {}
    expires = datetime.fromisoformat(seen["body"]["expireTime"].replace("Z", "+00:00"))
    assert abs((expires - before).total_seconds() - 60) < 5
    new_sess = datetime.fromisoformat(seen["body"]["newSessionExpireTime"].replace("Z", "+00:00"))
    assert abs((new_sess - before).total_seconds() - 60) < 5

    with app.app_context():
        gemini.live_token("sys", [], 60, handle="resume-1")
    assert seen["body"]["bidiGenerateContentSetup"]["sessionResumption"] == {"handle": "resume-1"}


def test_cost_calculation_and_price_change(app):
    # gemini-3.1-flash-lite: text in 0.25, audio in 0.50, out 1.50 (thinking counts as out)
    meta = {
        "promptTokenCount": 1_000_000,
        "candidatesTokenCount": 100_000,
        "thoughtsTokenCount": 50_000,
        "promptTokensDetails": [
            {"modality": "TEXT", "tokenCount": 600_000},
            {"modality": "AUDIO", "tokenCount": 400_000},
        ],
    }
    expected = int(round(600_000 * 0.25 + 400_000 * 0.50 + 150_000 * 1.50))
    assert usage.cost("gemini-3.1-flash-lite", meta, "2026-12-27") == expected

    # TTS price doubles on 2027-01-01
    tts_meta = {"candidatesTokensDetails": [{"modality": "AUDIO", "tokenCount": 1_000_000}]}
    assert usage.cost("gemini-3.8-flash-lite-tts", tts_meta, "2026-12-31") == 6_000_000
    assert usage.cost("gemini-3.8-flash-lite-tts", tts_meta, "2027-01-01") == 12_000_000
    assert usage.cost("gemini-3.8-flash-tts", tts_meta, "2026-12-31") == 9_000_000
    assert usage.cost("gemini-3.8-flash-tts", tts_meta, "2027-01-01") == 18_000_000

    # Audio-only seconds estimate: 25 tokens/second
    assert usage.cost("gemini-3.8-flash-lite-tts", {}, "2026-12-27", seconds=4) == 600

    # Unknown model returns None, never 0
    assert usage.cost("unknown-model", meta, "2026-12-27") is None


def test_take_chat_exact_under_parallel_tries(app):
    app.config["CHAT_DAILY"] = 5
    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(20)

    def worker():
        barrier.wait()
        with app.app_context():
            ok = usage.take_chat("a@example.com")
        with lock:
            results.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert results.count(True) == 5
    assert results.count(False) == 15


def test_take_voice_and_settle_parallel(app, now):
    app.config["VOICE_SECONDS_DAILY"] = 100
    app.config["LIVE_STARTS_DAILY"] = 2

    with app.app_context():
        assert usage.voice_left("u@example.com") == 100

    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(20)

    def worker():
        barrier.wait()
        with app.app_context():
            got = usage.take_voice("u@example.com", "speech", 25)
        with lock:
            results.append(got)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    granted = [r for r in results if r is not None]
    assert len(granted) == 4
    assert sum(secs for _gid, secs in granted) == pytest.approx(100.0)

    grant_id, secs = granted[0]
    with app.app_context():
        assert usage.voice_left("u@example.com") == 0.0
        # Parallel settle only refunds once
        s1 = usage.settle_voice(grant_id, 10)
        s2 = usage.settle_voice(grant_id, 0)
        assert s1 == pytest.approx(10.0)
        assert s2 is None
        assert usage.voice_left("u@example.com") == pytest.approx(15.0)

        # Live is capped at 60 s, charged in full and never refunded once a token was issued.
        live = usage.take_voice("u@example.com", "live", 999)
        assert live is not None
        live_id, live_secs = live
        assert live_secs == pytest.approx(15.0)
        assert usage.voice_left("u@example.com") == 0.0
        now.advance(seconds=7)
        used = usage.settle_voice(live_id, 0)
        assert used == pytest.approx(15.0)
        assert usage.voice_left("u@example.com") == pytest.approx(0.0)

        # Live is refunded when Google issued no token (ok=False).
        live_fail = usage.take_voice("v@example.com", "live", 999)
        assert live_fail is not None
        fail_id, fail_secs = live_fail
        assert fail_secs == pytest.approx(60.0)
        assert usage.voice_left("v@example.com") == pytest.approx(40.0)
        assert usage.settle_voice(fail_id, 0, ok=False) == pytest.approx(0.0)
        assert usage.voice_left("v@example.com") == pytest.approx(100.0)

        # Resuming does not increment live_starts.
        resumed = usage.take_voice("v@example.com", "live", 999, resuming=True)
        assert resumed is not None
        assert resumed[1] == pytest.approx(60.0)
        day_doc = db.mongo()["ai_days"].find_one({"email": "v@example.com"})
        assert day_doc["live_starts"] == 1


def test_record_report_and_forget(app, monkeypatch):
    monkeypatch.setattr(
        auth,
        "who",
        lambda: {"email": "me@example.com", "owner_id": 42, "person_id": 1, "admin": False, "acting": False},
    )
    with app.app_context():
        usage.record("chat", "gemini-3.1-flash-lite", {"promptTokenCount": 1000, "candidatesTokenCount": 200}, True, 120)
        usage.record("chat", "mystery-model", {}, False, 50, error="busy")
        rep = usage.report("2000-01-01", "2099-12-31")
        assert rep["total"]["calls"] == 2
        assert rep["total"]["tokens"] == 1200
        assert rep["total"]["unknown_cost"] == 1
        assert rep["total"]["failures"] == 1
        assert "me@example.com" in rep["by_person"]
        assert "gemini-3.1-flash-lite" in rep["by_model"]
        assert "chat" in rep["by_kind"]

        mdb = db.mongo()
        mdb["chats"].insert_one({"owner_id": 42, "email": "me@example.com", "entries": []})
        mdb["helper_cards"].insert_one({"owner_id": 42, "email": "me@example.com"})
        mdb["helper_agreed"].insert_one({"email": "me@example.com", "version": 1, "at": 1})
        mdb["helper_photos"].insert_one({"owner_id": 42, "email": "me@example.com"})

        forget(42, "me@example.com")
        assert mdb["chats"].count_documents({"owner_id": 42}) == 0
        assert mdb["helper_cards"].count_documents({"owner_id": 42}) == 0
        assert mdb["helper_agreed"].count_documents({"email": "me@example.com"}) == 0
        assert mdb["helper_photos"].count_documents({"owner_id": 42}) == 0
        assert mdb["ai_calls"].count_documents({"owner_id": 42, "email": "deleted"}) == 2
