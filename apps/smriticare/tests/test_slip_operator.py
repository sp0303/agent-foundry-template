"""What the operator runs: clean-up, end-sessions after a restore, init and check-slips."""
import copy
import re
from pathlib import Path

import pytest

from conftest import FAKE, JPG, Browser
from smriticare.ai import SlipError, accuracy, anthropic, fake
from smriticare.cli import clean_up

REAL = {"AI_PROVIDER": "anthropic", "AI_MODEL": "a-model", "AI_API_KEY": "zz-secret-key"}
NOTICE = {"AI_COMPANY": "A company", "AI_COUNTRY": "A country", "AI_RETENTION": "Kept 30 days."}


def with_a_draft(app):
    owner = Browser(app).signup()
    owner.opt_in()
    report = owner.upload_slip(owner.add_person())
    owner.read_slip(report)
    return owner


def run(app, *args):
    return app.test_cli_runner().invoke(args=list(args))


def test_clean_up_drops_old_drafts_dead_reads_and_old_counts(ai_app, now):
    owner = with_a_draft(ai_app)
    data_dir = ai_app.config["DATA_DIR"]
    clean_up(ai_app.config, 30)
    assert owner.value("SELECT COUNT(*) FROM slip_reads") == 1
    now.advance(days=8)
    clean_up(ai_app.config, 30)
    assert owner.value("SELECT COUNT(*) FROM slip_reads") == 0
    assert owner.value("SELECT COUNT(*) FROM ai_family_days") == 1
    now.advance(days=30)
    clean_up(ai_app.config, 30)
    assert owner.value("SELECT COUNT(*) FROM ai_family_days") == 0
    assert owner.value("SELECT reads FROM ai_months") == 1


def test_end_sessions_turns_reading_off_for_every_family(ai_app, now):
    owner = with_a_draft(ai_app)
    result = run(ai_app, "end-sessions")
    assert result.exit_code == 0 and "off for 1 families" in result.output
    assert owner.value("SELECT COUNT(*) FROM slip_reads") == 0
    assert owner.value("SELECT withdrawn_by FROM ai_consents") == "operator"


def test_init_names_the_missing_notice_facts(make_app):
    result = run(make_app(**REAL, AI_COMPANY="A company"), "init")
    assert "AI_COUNTRY, AI_RETENTION" in result.output and "zz-secret-key" not in result.output
    assert "photo reading" not in run(make_app(**REAL, **NOTICE), "init").output


def slips(folder, count, rows=1):
    lines = ["file,name,strength,pattern,duration"]
    for n in range(count):
        (folder / f"{n}.jpg").write_bytes(JPG)
        lines += [f"{n}.jpg,Metformin,500 mg,1-0-1,5 days"] * rows
    (folder / "expected.csv").write_text("\n".join(lines), encoding="utf-8")


def draft(*medicines):
    return {"readable": True, "follow_up": {"text": None, "date": None}, "tests": [],
            "medicines": [dict(zip(accuracy.FIELDS, row)) for row in medicines]}


def checked(make_app, monkeypatch, folder, answer, *args, **config):
    def read(jpeg, **kwargs):
        if isinstance(answer, Exception):
            raise answer
        return copy.deepcopy(answer)

    monkeypatch.setattr(anthropic, "read", read)
    return run(make_app(**REAL, **config), "check-slips", str(folder), *args)


GOOD = draft(("metformin", "500mg", "1-0-1", "5 days"))


def test_thirty_right_slips_pass_and_only_counts_are_printed(make_app, monkeypatch, tmp_path):
    slips(tmp_path, 30)
    result = checked(make_app, monkeypatch, tmp_path, GOOD)
    assert result.exit_code == 0, result.output
    assert "name: right 30, blank 0, wrong 0" in result.output and "PASS" in result.output
    assert "etformin" not in result.output and "zz-secret-key" not in result.output


@pytest.mark.parametrize("count,answer,line", [
    (29, GOOD, "Fewer than 30 slips read never passes."),
    (30, draft(("Metformin", "850 mg", "1-0-1", "5 days")), "rows with a wrong name, strength or timing: 30"),
    (30, draft(("Metformin", "500 mg", "1-0-0", "5 days")), "rows with a wrong name, strength or timing: 30"),
    (30, draft(("Metformin", "500 mg", "1-0-1", "5 days"), ("Extra", None, None, None)), "rows invented: 30"),
    (30, draft(), "rows missed: 30"),
    (30, SlipError("timeout"), "slips not read (timeout): 30"),
    (30, SlipError("bad_answer"), "slips not read (cut or garbled): 30"),
    (30, SlipError("unavailable"), "slips not read (other): 30"),
    (30, {**draft(), "readable": False}, "slips not read (unreadable): 30")])
def test_what_fails_the_gate(make_app, monkeypatch, tmp_path, count, answer, line):
    slips(tmp_path, count)
    result = checked(make_app, monkeypatch, tmp_path, answer)
    assert result.exit_code == 1 and line in result.output and "FAIL" in result.output


def test_blanks_are_acceptable(make_app, monkeypatch, tmp_path):
    slips(tmp_path, 30)
    result = checked(make_app, monkeypatch, tmp_path, draft(("Metformin", None, None, None)))
    assert result.exit_code == 0 and "strength: right 0, blank 30, wrong 0" in result.output


def row(name, strength="5 mg", pattern="1-0-1"):
    return {"name": name, "strength": strength, "pattern": pattern, "duration": ""}


def rows(n, count=3):
    return [row(f"M{n}x{i}") for i in range(count)]


def gate(read_slips, *more, **limits):
    lines, passed = accuracy.score([*read_slips, *more], limits.get("wrong", 2.0), 0, limits.get("missed", 5.0))
    return "\n".join(lines), passed


def test_unread_slips_count_in_no_percentage():
    good = [(rows(n), rows(n)) for n in range(27)]
    wrong = [([row("Xa")], [row("Xa", "50 mg")])] * 3
    assert gate(good + wrong)[1] is False
    assert gate(good + wrong, *[(rows(99, 5), None)] * 3)[1] is False  # 3 of 33 unread: under the limit
    out, _ = gate(good + wrong, *[(rows(99, 5), None)] * 3)
    assert "expected rows: 84" in out


def test_at_most_one_slip_in_ten_unread_and_one_row_in_twenty_missed():
    good = [(rows(n), rows(n)) for n in range(36)]
    assert gate(good, *[(rows(99), None)] * 4)[1] is True
    assert gate(good, *[(rows(99), None)] * 5)[1] is False
    twenty = [(rows(n, 2), rows(n, 2)) for n in range(27)] + [(rows(n, 2), rows(n, 1)) for n in range(27, 30)]
    assert gate(twenty)[1] is True  # 3 of 60
    assert gate(twenty, (rows(31, 2), rows(31, 1)))[1] is False  # 4 of 62
    assert gate(twenty, (rows(31, 2), rows(31, 1)), missed=10.0)[1] is True


def test_timings_are_compared_as_on_the_confirm_screen():
    same = [([row("Aa", pattern="1-0-1")], [row("Aa", pattern="1.0 - 0 - 1")])] * 30
    assert gate(same)[1] is True
    zero = [([row("Aa", pattern="")], [row("Aa", pattern="0-0-0")])] * 30
    assert gate(zero)[1] is True


def test_leftovers_pair_only_where_strength_or_timing_agrees():
    pairs, missed, invented = accuracy.pair([row("A"), row("B", "9 mg", "1-1-1")],
                                            [row("Invented", "1 g", "0-0-1")])
    assert pairs == [] and (missed, invented) == (2, 1)
    pairs, missed, invented = accuracy.pair([row("A"), row("B"), row("C", "7 mg", "BD")],
                                            [row("b"), row("x", "", ""), row("y", "7mg", "")])
    assert pairs == [(row("B"), row("b")), (row("C", "7 mg", "BD"), row("y", "7mg", ""))]
    assert (missed, invented) == (1, 1)


def test_check_slips_keeps_to_the_budget_and_refuses_the_fake(make_app, monkeypatch, tmp_path):
    slips(tmp_path, 3)
    result = checked(make_app, monkeypatch, tmp_path, GOOD, AI_MONTHLY_BUDGET_INR="10")
    assert result.exit_code == 1 and "budget" in result.output
    result = run(make_app(**FAKE), "check-slips", str(tmp_path))
    assert result.exit_code != 0 and "real provider" in result.output
    assert fake.DRAFT["medicines"]


@pytest.mark.parametrize("csv_text,message", [
    (None, "cannot open"), ("file,name\n", "needs the columns"),
    ("file,name,strength,pattern,duration\n../x.jpg,a,,,\n", "a file name in that folder")])
def test_a_bad_expected_file(make_app, monkeypatch, tmp_path, csv_text, message):
    if csv_text:
        (tmp_path / "expected.csv").write_text(csv_text, encoding="utf-8")
    result = checked(make_app, monkeypatch, tmp_path, GOOD)
    assert result.exit_code == 1 and message in result.output


def test_the_proxy_waits_longer_than_a_read():
    example = (Path(__file__).parent.parent / "deploy" / "nginx.conf.example").read_text(encoding="utf-8")
    block = re.search(r"location ~ (\S+) \{[^}]*?\n\s*proxy_read_timeout 75s;", example)
    assert re.search(block[1], "/prefix/reports/12/read")
