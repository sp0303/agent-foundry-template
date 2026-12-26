"""K9: ask, answer, still approve."""
import pytest

from conftest import text_of, visit


@pytest.fixture
def asked(owner):
    item = owner.extra(owner.project())
    client = visit(owner, item)
    assert client.ask("Does it include the text?").status_code == 303
    return owner, item, client, owner.one("SELECT id FROM questions")


def test_ask_answer_approve(asked):
    owner, item, client, question = asked
    page = client.text()
    assert "You asked" in page and "Waiting for a reply" in page and "Yes, go ahead" in page
    home = owner.text("/")
    assert "Questions to answer" in home and "Does it include the text?" in home
    assert "1 question" in home
    response = owner.post(f"/questions/{question}/reply", {"reply": "Yes, one round."})
    assert response.location.endswith(f"/items/{item}/share?m=answered")
    assert "I've replied to your question" in owner.text(f"/items/{item}/share?m=answered")
    page = client.text()
    assert "Kite Studio replied" in page and "Yes, one round." in page
    assert "Questions to answer" not in owner.text("/")
    assert client.approve().status_code == 303
    assert "Yes, one round." in client.text()


def test_reply_cannot_change_or_follow_closing(asked):
    owner, item, client, question = asked
    owner.ok(owner.post(f"/questions/{question}/reply", {"reply": "one"}))
    assert owner.post(f"/questions/{question}/reply", {"reply": "two"}).status_code == 409
    assert owner.one("SELECT reply FROM questions") == "one"
    client.ask("another")
    later = owner.one("SELECT MAX(id) FROM questions")
    client.approve()
    assert owner.post(f"/questions/{later}/reply", {"reply": "late"}).status_code == 409
    assert "Closed without a reply." in owner.text(f"/items/{item}")


def test_empty_reply_and_question(asked):
    owner, _item, client, question = asked
    assert owner.post(f"/questions/{question}/reply", {"reply": " "}).status_code == 400
    assert client.ask("   ").status_code == 400
    assert client.ask("x" * 1001).status_code == 400


def test_duplicate_ignored_and_caps(asked):
    owner, _item, client, question = asked
    assert client.ask("Does it include the text?").status_code == 303
    assert owner.one("SELECT COUNT(*) FROM questions") == 1
    client.ask("two")
    client.ask("three")
    response = client.ask("four")
    assert response.status_code == 429 and "enough questions" in text_of(response)
    assert owner.one("SELECT COUNT(*) FROM questions") == 3


def test_twenty_per_item(asked, fake_clock):
    owner, _item, client, _question = asked
    for n in range(19):
        fake_clock.forward(seconds=3600)
        pending = owner.one("SELECT MAX(id) FROM questions")
        owner.post(f"/questions/{pending}/reply", {"reply": "r"})
        assert client.ask(f"q{n}").status_code == 303
    fake_clock.forward(seconds=3600)
    owner.post(f"/questions/{owner.one('SELECT MAX(id) FROM questions')}/reply", {"reply": "r"})
    assert client.ask("one too many").status_code == 429
    assert owner.one("SELECT COUNT(*) FROM questions") == 20


def test_throttle_per_item(owner):
    client = visit(owner, owner.extra(owner.project()))
    codes = [client.ask("same").status_code for _ in range(11)]
    assert codes == [303] * 10 + [429]
