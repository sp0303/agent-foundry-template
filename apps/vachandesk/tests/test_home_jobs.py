"""Slice 6a: Home job towers, ordering, folding, exact paise sums, and step()."""
import re

import pytest

from app import db, home, views
from conftest import approve_extra, visit


def home_context(owner, monkeypatch, query="/"):
    """Load GET / and return the template context passed to home.html."""
    captured = {}
    real_render = home.render_template

    def capture(template, **ctx):
        captured["template"] = template
        captured.update(ctx)
        return real_render(template, **ctx)

    monkeypatch.setattr(home, "render_template", capture)
    response = owner.get(query)
    assert response.status_code == 200
    assert captured["template"] == "home.html"
    return captured


def cut_for_restore(owner, item_id):
    """Simulate a restore cutting an open link so Home puts it in resend."""
    conn = db.connect(db.path(owner.app.config["DATA_DIR"]))
    try:
        row = conn.execute("SELECT link_hash, workspace_id FROM items WHERE id=?",
                           (item_id,)).fetchone()
        conn.execute(
            "INSERT INTO dead_links(link_hash, item_id, workspace_id, reason, cut_at) "
            "VALUES (?, ?, ?, 'restore', 1)", (row["link_hash"], item_id, row["workspace_id"]))
        conn.execute("UPDATE items SET status='withdrawn', closed_at=1 WHERE id=?", (item_id,))
    finally:
        conn.close()


def all_tower_ids(job):
    ids = []
    for block in job["blocks"]:
        if block["folded"]:
            ids.extend(r["id"] for r in block["rows"])
        else:
            ids.append(block["row"]["id"])
    return ids


def make_job(id, asked=None, expiring=None, resend=False, unbilled=0, soonest=None):
    return {
        "id": id,
        "oldest_asked_at": asked,
        "expiring_soon_until": expiring,
        "has_resend": resend,
        "unbilled_paise": unbilled,
        "soonest_valid_until": soonest,
    }


# ---- job order: neighbours and ties ----------------------------------------

@pytest.mark.parametrize("first,second", [
    (make_job(2, asked=500), make_job(1, expiring="2026-06-20")),
    (make_job(2, expiring="2026-06-21"), make_job(1, resend=True)),
    (make_job(2, resend=True), make_job(1, unbilled=999_999_00)),
    (make_job(2, unbilled=100), make_job(1, soonest="2026-06-22")),
])
def test_job_order_each_neighbour_pair(first, second):
    ordered = sorted([second, first], key=home.job_sort_key)
    assert [j["id"] for j in ordered] == [first["id"], second["id"]]


def test_job_order_within_ranks_and_ties_by_project_id():
    jobs = [
        make_job(10, asked=200),
        make_job(9, asked=100),
        make_job(5, asked=100),
        make_job(12, expiring="2026-06-21"),
        make_job(11, expiring="2026-06-20"),
        make_job(7, expiring="2026-06-20"),
        make_job(15, resend=True),
        make_job(13, resend=True),
        make_job(20, unbilled=500),
        make_job(19, unbilled=1000),
        make_job(17, unbilled=1000),
        make_job(25, soonest="2026-06-28"),
        make_job(24, soonest="2026-06-25"),
        make_job(22, soonest="2026-06-25"),
    ]
    ordered = sorted(reversed(jobs), key=home.job_sort_key)
    assert [j["id"] for j in ordered] == [
        5, 9, 10,
        7, 11, 12,
        13, 15,
        17, 19, 20,
        22, 24, 25,
    ]


def test_job_order_end_to_end_with_most_urgent_item(owner, monkeypatch, fake_clock):
    # Fake clock starts on 2026-06-20 10:00 IST.
    p_wait = owner.project(title="Only waiting")
    owner.extra(p_wait, title="W far", valid_until="2026-06-27")

    p_bill = owner.project(title="To bill")
    approve_extra(owner, p_bill, title="B big", price="9000")
    owner.extra(p_bill, title="W also", valid_until="2026-06-25")

    p_resend = owner.project(title="Resend")
    resend_item = owner.extra(p_resend, title="Cut link", price="100")
    cut_for_restore(owner, resend_item)

    p_soon = owner.project(title="Expiring tomorrow")
    owner.extra(p_soon, title="Tomorrow", valid_until="2026-06-21")

    p_today = owner.project(title="Expiring today")
    owner.extra(p_today, title="Today", valid_until="2026-06-20")

    p_q_old = owner.project(title="Question older")
    q_old_item = owner.extra(p_q_old, title="Q old", valid_until="2026-06-27")
    fake_clock.forward(seconds=60)
    visit(owner, q_old_item).ask("Asked first?")

    p_q_new = owner.project(title="Question newer")
    q_new_item = owner.extra(p_q_new, title="Q new", valid_until="2026-06-27")
    fake_clock.forward(seconds=60)
    visit(owner, q_new_item).ask("Asked later?")

    ctx = home_context(owner, monkeypatch)
    # q_old has the earlier asked_at, so it must come before q_new.
    assert [j["id"] for j in ctx["jobs"]] == [
        p_q_old, p_q_new, p_today, p_soon, p_resend, p_bill, p_wait
    ]
    assert [j["rank"] for j in ctx["jobs"]] == [0, 0, 1, 1, 2, 3, 4]


# ---- folding and sums ------------------------------------------------------

def test_two_of_a_kind_do_not_fold_and_three_do(owner, monkeypatch, fake_clock):
    p2 = owner.project(title="Two each")
    owner.extra(p2, title="W1", price="100.25", valid_until="2026-06-25")
    owner.extra(p2, title="W2", price="200.75", valid_until="2026-06-26")
    approve_extra(owner, p2, title="T1", price="300.50")
    approve_extra(owner, p2, title="T2", price="400.50")
    b1 = approve_extra(owner, p2, title="B1", price="500.25")
    owner.ok(owner.post(f"/items/{b1}/billed"))
    fake_clock.forward(seconds=10)
    b2 = approve_extra(owner, p2, title="B2", price="600.75")
    owner.ok(owner.post(f"/items/{b2}/billed"))

    ctx = home_context(owner, monkeypatch)
    [job2] = ctx["jobs"]
    assert len(job2["blocks"]) == 6
    assert all(not b["folded"] for b in job2["blocks"])
    assert [b["row"]["title"] for b in job2["blocks"]] == ["W1", "W2", "T2", "T1", "B2", "B1"]

    p3 = owner.project(title="Three each")
    owner.extra(p3, title="W1", price="100.10", valid_until="2026-06-22")
    owner.extra(p3, title="W2", price="200.20", valid_until="2026-06-23")
    owner.extra(p3, title="W3", price="300.35", valid_until="2026-06-24")
    approve_extra(owner, p3, title="T1", price="1000.00")
    approve_extra(owner, p3, title="T2", price="250.50")
    approve_extra(owner, p3, title="T3", price="149.75")
    for idx, amt in enumerate(("50.25", "75.50", "100.75")):
        fake_clock.forward(seconds=10)
        bid = approve_extra(owner, p3, title=f"B{idx + 1}", price=amt)
        owner.ok(owner.post(f"/items/{bid}/billed"))

    ctx = home_context(owner, monkeypatch)
    job3 = next(j for j in ctx["jobs"] if j["id"] == p3)
    # waiting: 1 out + 1 fold (2); to_bill: 1 out + 1 fold (2); billed: 1 fold (all 3).
    assert len(job3["blocks"]) == 5
    w_head, w_fold, t_head, t_fold, b_fold = job3["blocks"]

    assert not w_head["folded"] and w_head["row"]["title"] == "W1"
    assert w_fold["folded"] and w_fold["kind"] == "waiting" and w_fold["count"] == 2
    assert w_fold["label_key"] == "block.more_waiting"
    assert w_fold["sum_paise"] == 20020 + 30035
    assert w_fold["sum_paise"] == sum(r["amount_paise"] for r in w_fold["rows"])
    assert [r["title"] for r in w_fold["rows"]] == ["W2", "W3"]

    assert not t_head["folded"] and t_head["row"]["title"] == "T1"
    assert t_fold["folded"] and t_fold["kind"] == "to_bill" and t_fold["count"] == 2
    assert t_fold["label_key"] == "block.more_to_bill"
    assert t_fold["sum_paise"] == 25050 + 14975
    assert t_fold["sum_paise"] == sum(r["amount_paise"] for r in t_fold["rows"])
    assert [r["title"] for r in t_fold["rows"]] == ["T2", "T3"]

    assert b_fold["folded"] and b_fold["kind"] == "billed" and b_fold["count"] == 3
    assert b_fold["label_key"] == "block.billed_group"
    assert b_fold["sum_paise"] == 5025 + 7550 + 10075
    assert b_fold["sum_paise"] == sum(r["amount_paise"] for r in b_fold["rows"])
    assert [r["title"] for r in b_fold["rows"]] == ["B3", "B2", "B1"]
    assert all(r["billing_id"] is not None for r in b_fold["rows"])


def test_a_question_counts_as_waiting_and_comes_first(owner, monkeypatch):
    p = owner.project(title="Q counts as waiting")
    # w_soon expires earlier than q_item, yet q_item must come first.
    owner.extra(p, title="W soon", price="100", valid_until="2026-06-21")
    q_item = owner.extra(p, title="Q later", price="200", valid_until="2026-06-27")
    visit(owner, q_item).ask("Any discount?")

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    assert len(job["blocks"]) == 2
    assert all(not b["folded"] for b in job["blocks"])
    assert job["blocks"][0]["kind"] == "asked"
    assert job["blocks"][0]["row"]["title"] == "Q later"
    assert job["blocks"][0]["row"]["question_text"] == "Any discount?"
    assert job["blocks"][1]["kind"] == "wait"
    assert job["blocks"][1]["row"]["title"] == "W soon"

    # Adding a second non-question waiting item makes 3 waiting total: Q stays out, 2 fold.
    owner.extra(p, title="W third", price="300", valid_until="2026-06-28")
    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    assert len(job["blocks"]) == 2
    assert not job["blocks"][0]["folded"] and job["blocks"][0]["kind"] == "asked"
    assert job["blocks"][1]["folded"] and job["blocks"][1]["kind"] == "waiting"
    assert job["blocks"][1]["count"] == 2
    assert job["blocks"][1]["sum_paise"] == 10000 + 30000
    assert [r["title"] for r in job["blocks"][1]["rows"]] == ["W soon", "W third"]


def test_tower_never_exceeds_six_blocks_above_base(owner, monkeypatch, fake_clock):
    p = owner.project(title="Huge")
    for n in range(4):
        qi = owner.extra(p, title=f"Q{n}", price="100", valid_until="2026-06-26")
        visit(owner, qi).ask(f"Question {n}?")
        fake_clock.forward(seconds=5)
    for n in range(4):
        owner.extra(p, title=f"W{n}", price="200", valid_until=f"2026-06-2{2 + n}")
    for n in range(4):
        approve_extra(owner, p, title=f"T{n}", price=str(300 + n))
    for n in range(4):
        bid = approve_extra(owner, p, title=f"B{n}", price=str(400 + n))
        owner.ok(owner.post(f"/items/{bid}/billed"))
        fake_clock.forward(seconds=5)

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    assert len(job["blocks"]) <= 6
    assert len(job["blocks"]) == 5  # (1 asked + 1 waiting fold) + (1 to_bill + 1 fold) + 1 billed fold


def test_fold_opens_when_its_list_is_expanded(owner, monkeypatch):
    p = owner.project(title="Expanded")
    for n in range(3):
        owner.extra(p, title=f"W{n}", price="100", valid_until=f"2026-06-2{2 + n}")
        approve_extra(owner, p, title=f"T{n}", price=str(200 + n))

    ctx = home_context(owner, monkeypatch, "/")
    w_fold = next(b for b in ctx["jobs"][0]["blocks"] if b["folded"] and b["kind"] == "waiting")
    t_fold = next(b for b in ctx["jobs"][0]["blocks"] if b["folded"] and b["kind"] == "to_bill")
    assert not w_fold["open"] and not t_fold["open"]

    ctx_w = home_context(owner, monkeypatch, "/?show=waiting")
    assert next(b for b in ctx_w["jobs"][0]["blocks"] if b["folded"] and b["kind"] == "waiting")["open"]
    assert not next(b for b in ctx_w["jobs"][0]["blocks"] if b["folded"] and b["kind"] == "to_bill")["open"]

    ctx_t = home_context(owner, monkeypatch, "/?show=owed")
    assert not next(b for b in ctx_t["jobs"][0]["blocks"] if b["folded"] and b["kind"] == "waiting")["open"]
    assert next(b for b in ctx_t["jobs"][0]["blocks"] if b["folded"] and b["kind"] == "to_bill")["open"]


# ---- set-aside, no-charge, noted doubles, clipping, quiet ------------------

def test_set_aside_extra_is_in_no_tower(owner, monkeypatch):
    p = owner.project(title="Set aside test", price="50000")
    approved_bad = approve_extra(owner, p, title="Forwarded yes", price="4000")
    declined_bad = owner.extra(p, title="Forwarded no", price="3000")
    visit(owner, declined_bad).decline("no")
    billed_bad = approve_extra(owner, p, title="Billed then aside", price="2000")
    owner.ok(owner.post(f"/items/{billed_bad}/billed"))
    real = approve_extra(owner, p, title="Real extra", price="2500")

    owner.ok(owner.post(f"/items/{approved_bad}/set-aside", {"reason": "not client"}))
    owner.ok(owner.post(f"/items/{declined_bad}/set-aside", {"reason": "not client"}))
    owner.ok(owner.post(f"/items/{billed_bad}/set-aside", {"reason": "not client"}))

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    ids = all_tower_ids(job)
    assert approved_bad not in ids
    assert declined_bad not in ids
    assert billed_bad not in ids
    assert ids == [real]
    assert job["now_paise"] == 5250000
    assert job["unbilled_paise"] == 250000


def test_no_charge_extras_are_not_in_home_towers(owner, monkeypatch):
    p = owner.project(title="Goodwill test", price="50000")
    free_yes = owner.extra(p, title="Free yes", price="3000", no_charge="1")
    visit(owner, free_yes).approve()
    free_wait = owner.extra(p, title="Free wait", price="1500", no_charge="1")
    real = approve_extra(owner, p, title="Paid", price="2000")

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    ids = all_tower_ids(job)
    assert free_yes not in ids and free_wait not in ids
    assert ids == [real]
    assert job["goodwill_paise"] == 300000
    assert job["more_if_yes_paise"] == 0


def test_noted_extra_is_never_counted_twice_in_more_if_yes(owner, monkeypatch):
    p = owner.project(title="Noted once", price="50000")
    note = owner.noted(p, title="Logo tweak", price="2000")
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/send"))

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    assert job["now_paise"] == 5200000
    assert job["more_if_yes_paise"] == 0

    # Revised higher: only the delta (+₹500) counts as more_if_yes.
    ask2 = int(owner.ok(owner.post(f"/items/{ask}/revise")).location.split("/")[-2])
    owner.ok(owner.post(f"/items/{ask2}/edit", {
        "title": "Logo tweak", "price": "2500", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    assert job["now_paise"] == 5200000
    assert job["more_if_yes_paise"] == 50000


def test_part_billed_extra_keeps_full_price_and_exact_owed_sum(owner, monkeypatch):
    p = owner.project(title="Part billed", price="50000")
    note = owner.noted(p, title="Tweak", price="2000")
    owner.ok(owner.post(f"/items/{note}/billed"))
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Tweak", "price": "2500", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    visit(owner, ask).approve()
    # Two more owed items to trigger folding.
    approve_extra(owner, p, title="Small A", price="100")
    approve_extra(owner, p, title="Small B", price="200")

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    t_head, t_fold = job["blocks"]
    assert t_head["row"]["id"] == ask
    assert t_head["amount_paise"] == 50000
    assert t_head["full_price_paise"] == 250000
    assert t_head["row"]["already_paise"] == 200000
    assert "₹2,000" in t_head["row"]["billing_note"]
    assert t_fold["sum_paise"] == 30000
    assert job["unbilled_paise"] == 80000


def test_clipped_rows_keep_job_figures_exact_and_fold_sum_exact(owner, monkeypatch):
    monkeypatch.setattr(home, "SHORT", 3)
    p = owner.project(title="Clipped", price="50000")
    for n in range(5):
        owner.extra(p, title=f"W{n}", price="100", valid_until=f"2026-06-2{2 + n}")
    for n in range(4):
        owner.noted(p, title=f"N{n}", price="50")

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    # Job-level figures cover everything, never just the 3 rows that fitted.
    assert job["now_paise"] == 5020000
    assert job["unbilled_paise"] == 20000
    assert job["more_if_yes_paise"] == 50000
    assert job["clipped_waiting"] is True
    assert job["clipped_owed"] is True
    # Each fold's sum equals the exact sum of the rows inside that fold.
    for block in job["blocks"]:
        if block["folded"]:
            assert block["sum_paise"] == sum(r["amount_paise"] for r in block["rows"])
            assert block["count"] == len(block["rows"]) == 2


def test_quiet_list_holds_up_to_five_inactive_projects(owner, monkeypatch):
    active = owner.project(title="Active", price="50000")
    approve_extra(owner, active, title="Unbilled", price="9000")

    quiet_ids = []
    for n in range(6):
        pid = owner.project(title=f"Quiet {n}", price="10000")
        item = approve_extra(owner, pid, title=f"Done {n}", price=str((n + 1) * 1000))
        owner.ok(owner.post(f"/items/{item}/billed"))
        quiet_ids.append(pid)

    ctx = home_context(owner, monkeypatch)
    assert [j["id"] for j in ctx["jobs"]] == [active]
    assert [p["id"] for p in ctx["quiet"]] == list(reversed(quiet_ids[1:]))
    assert active not in [p["id"] for p in ctx["quiet"]]


def test_nudge_data_on_jobs_with_and_without_phone(owner, monkeypatch):
    c_phone = owner.client(name="With Phone", phone="98111 11111")
    p_phone = owner.project(title="Has phone", client_id=c_phone)
    w_phone = owner.extra(p_phone, title="Waiting phone")

    c_none = owner.client(name="No Phone", phone="")
    p_none = owner.project(title="No phone", client_id=c_none)
    owner.extra(p_none, title="Waiting none")

    ctx = home_context(owner, monkeypatch)
    by_id = {j["id"]: j for j in ctx["jobs"]}
    r_phone = by_id[p_phone]["blocks"][0]["row"]
    assert r_phone["nudge_url"].startswith("https://wa.me/919811111111?text=")
    assert r_phone["nudged_today"] is False
    assert r_phone["has_phone"] is True

    r_none = by_id[p_none]["blocks"][0]["row"]
    assert r_none["nudge_url"] is None
    assert r_none["has_phone"] is False

    owner.web.post(f"/items/{w_phone}/nudged", data={"csrf": owner.csrf()})
    ctx = home_context(owner, monkeypatch)
    by_id = {j["id"]: j for j in ctx["jobs"]}
    assert by_id[p_phone]["blocks"][0]["row"]["nudged_today"] is True


def test_clipped_question_still_appears_in_its_job_tower(owner, monkeypatch, fake_clock):
    monkeypatch.setattr(home, "SHORT", 1)
    p = owner.project(title="Clipped Q")
    first = owner.extra(p, title="Earlier sent", price="100", valid_until="2026-06-27")
    fake_clock.forward(seconds=10)
    second = owner.extra(p, title="Later sent with Q", price="200", valid_until="2026-06-27")
    visit(owner, second).ask("Clipped?")

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    ids = all_tower_ids(job)
    assert second in ids and first in ids
    assert job["blocks"][0]["kind"] == "asked"
    assert job["blocks"][0]["row"]["question_text"] == "Clipped?"
    assert job["blocks"][0]["row"]["nudge_url"].startswith("https://wa.me/")
    assert job["more_if_yes_paise"] == 30000


# ---- step() boundaries and monotonicity ------------------------------------

@pytest.mark.parametrize("paise,expected", [
    (0, "step-0"),
    (19_999_99, "step-1"),
    (20_000_00, "step-2"),
    (99_999_99, "step-2"),
    (1_00_000_00, "step-3"),
    (5_00_000_00, "step-4"),
    (25_00_000_00, "step-5"),
])
def test_step_boundaries(paise, expected):
    assert views.step(paise) == expected


def test_step_never_goes_down_as_amount_goes_up():
    amounts = [
        -100, 0, 1, 99, 100,
        19_999_98, 19_999_99, 20_000_00, 20_000_01,
        99_999_98, 99_999_99, 1_00_000_00, 1_00_000_01,
        4_99_999_98, 4_99_999_99, 5_00_000_00, 5_00_000_01,
        24_99_999_98, 24_99_999_99, 25_00_000_00, 25_00_000_01,
        99_99_99_999_99,
    ]
    levels = [int(re.fullmatch(r"step-(\d)", views.step(a)).group(1)) for a in amounts]
    assert levels == sorted(levels)
    assert levels[0] == 0 and levels[-1] == 5


# ---- slice 6b decisions: waiting scope, billing_note, zero more_if_yes -----

def test_waiting_scope_stays_single_step_zero_without_amount(owner, monkeypatch):
    p = owner.project(title="Scope project", price="250000")
    scope_id = int(owner.ok(owner.post(f"/projects/{p}/scope")).location.split("/")[-2])
    # Add 3 paid waiting extras so folding triggers for waiting extras.
    for idx, day in enumerate(("2026-06-22", "2026-06-23", "2026-06-24")):
        owner.extra(p, title=f"Extra {idx}", price="5000", valid_until=day)

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    scope_blocks = [b for b in job["blocks"] if not b["folded"] and b["row"]["id"] == scope_id]
    assert len(scope_blocks) == 1
    scope_block = scope_blocks[0]
    assert scope_block["step"] == "step-0"
    assert scope_block["amount_paise"] == 0
    assert scope_block["row"]["is_scope"] is True
    # Scope must never be inside any fold.
    for b in job["blocks"]:
        if b["folded"]:
            assert scope_id not in [r["id"] for r in b["rows"]]

    html = owner.get("/").get_data(as_text=True)
    scope_li = re.search(
        rf'<li class="block block--wait step-0">.*?/items/{scope_id}".*?</li>', html, re.S
    )
    assert scope_li is not None
    assert '<b class="money' not in scope_li.group(0)


def test_billed_row_with_billing_note_is_never_folded(owner, monkeypatch, fake_clock):
    p = owner.project(title="Overbilled", price="50000")
    # Noted extra billed at 3000, then client confirms a lower price (2000) -> billing_note set.
    note = owner.noted(p, title="Overbilled tweak", price="3000")
    owner.ok(owner.post(f"/items/{note}/billed"))
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Overbilled tweak", "price": "2000", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    visit(owner, ask).approve()

    # Add 3 normal billed extras so normal billed rows fold into one group.
    for idx in range(3):
        fake_clock.forward(seconds=10)
        bid = approve_extra(owner, p, title=f"Normal billed {idx}", price=str(1000 + idx * 100))
        owner.ok(owner.post(f"/items/{bid}/billed"))

    # Keep one open extra on the project so it stays in `jobs`.
    owner.extra(p, title="Still open", price="500", valid_until="2026-06-27")

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    unfolded_ask = [b for b in job["blocks"] if not b["folded"] and b["row"]["id"] == ask]
    assert len(unfolded_ask) == 1
    assert "₹1,000" in unfolded_ask[0]["row"]["billing_note"]
    billed_folds = [b for b in job["blocks"] if b["folded"] and b["kind"] == "billed"]
    assert len(billed_folds) == 1
    assert billed_folds[0]["count"] == 3
    assert ask not in [r["id"] for r in billed_folds[0]["rows"]]
    assert "more billed" not in owner.text("/")
    assert "You billed ₹1,000 more than agreed" in owner.text("/")


def test_zero_more_if_yes_shows_no_sentence(owner, monkeypatch):
    p = owner.project(title="Zero more", price="50000")
    note = owner.noted(p, title="Logo tweak", price="2000")
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/send"))

    ctx = home_context(owner, monkeypatch)
    [job] = ctx["jobs"]
    assert job["more_if_yes_paise"] == 0
    assert "more if they say yes" not in owner.text("/")


# ---- review fixes: quiet, expiring_soon, rendered checks, low polish -------

def parse_paise(amount_text):
    """Parse an exact rupee string like '₹1,234.50' or '-₹1,000' into integer paise."""
    match = re.fullmatch(r"(-?)₹([\d,]+)(?:\.(\d{2}))?", amount_text.strip())
    assert match is not None, f"unexpected money text: {amount_text!r}"
    sign = -1 if match.group(1) else 1
    rupees = int(match.group(2).replace(",", ""))
    paise = int(match.group(3) or "0")
    return sign * (rupees * 100 + paise)


def rendered_waiting_total(html):
    match = re.search(
        r'<div class="facts">.*?<p><b>([^<]+)</b><span>[^<]*waiting for a yes',
        html,
        re.S,
    )
    assert match is not None, "waiting total not found in .facts"
    return match.group(1)


def job_card(html, title):
    body = html.split('<div class="home-below">', 1)[0]
    for part in body.split('<li class="job">')[1:]:
        if f">{title}</a></h3>" in part:
            return part
    raise AssertionError(f"job card not found: {title}")


def test_clipped_unbilled_project_not_filed_under_nothing_to_do(owner, monkeypatch):
    p_old = owner.project(title="Older small", price="50000")
    for n in range(20):
        owner.noted(p_old, title=f"Small {n}", price="10", agreed_on="2026-06-19")

    p_big = owner.project(title="Big approved", price="50000")
    approve_extra(owner, p_big, title="Big extra", price="90000")

    ctx = home_context(owner, monkeypatch)
    assert p_big not in [p["id"] for p in ctx["quiet"]]

    html = owner.get("/").get_data(as_text=True)
    quiet_section = re.search(r'<section aria-labelledby="quiet-head">.*?</section>', html, re.S)
    assert quiet_section is None or "Big approved" not in quiet_section.group(0)
    assert 'href="/?show=owed#unbilled"' in html
    assert "Show all 21" in html

    shown_all = owner.text("/?show=owed")
    assert "Big approved" in shown_all
    assert "Big extra" in shown_all


def test_expiring_soon_reads_full_waiting_list(owner):
    # Fake clock starts on 2026-06-20 10:00 IST.
    p = owner.project(title="Expiring clip", price="50000")
    for n in range(20):
        owner.extra(p, title=f"Later {n}", price="100", valid_until="2026-06-27")

    owner.extra(p, title="Expiring today", price="70000", valid_until="2026-06-20")
    owner.extra(p, title="Expiring tomorrow", price="15000", valid_until="2026-06-21")
    owner.extra(p, title="Expiring day after", price="25000", valid_until="2026-06-22")

    html = owner.get("/").get_data(as_text=True)
    soon = re.search(r'<section id="expiring" aria-labelledby="soon-head">.*?</section>', html, re.S)
    assert soon is not None
    section = soon.group(0)
    assert "Expiring today" in section
    assert "₹70,000" in section
    assert "Expiring tomorrow" in section
    assert "₹15,000" in section
    assert section.index("Expiring today") < section.index("Expiring tomorrow")
    assert "Expiring day after" not in section
    assert "Show all" not in section


def test_rendered_waiting_total_exact_paise(owner):
    p1 = owner.project(title="Wait one", price="50000")
    note = owner.noted(p1, title="Logo tweak", price="2000")
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Logo tweak", "price": "2500.50", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    owner.extra(p1, title="Open paise", price="1234.25", valid_until="2026-06-27")
    owner.extra(p1, title="Free open", price="3000", no_charge="1", valid_until="2026-06-27")

    p2 = owner.project(title="Wait two", price="50000")
    owner.extra(p2, title="Another paise", price="400.10", valid_until="2026-06-27")

    html = owner.get("/").get_data(as_text=True)
    # 500.50 (confirmation delta) + 1234.25 + 400.10 = 2134.85
    assert rendered_waiting_total(html) == "₹2,134.85"


def test_rendered_fold_sums_match_sum_of_rows(owner, fake_clock):
    p = owner.project(title="Fold sums", price="50000")
    owner.extra(p, title="W1", price="100.10", valid_until="2026-06-22")
    owner.extra(p, title="W2", price="200.20", valid_until="2026-06-23")
    owner.extra(p, title="W3", price="300.35", valid_until="2026-06-24")
    approve_extra(owner, p, title="T1", price="1000.00")
    approve_extra(owner, p, title="T2", price="250.50")
    approve_extra(owner, p, title="T3", price="149.75")
    for idx, amt in enumerate(("50.25", "75.50", "100.75")):
        fake_clock.forward(seconds=10)
        bid = approve_extra(owner, p, title=f"B{idx + 1}", price=amt)
        owner.ok(owner.post(f"/items/{bid}/billed"))

    html = owner.get("/").get_data(as_text=True)
    folds = re.findall(
        r'<li class="block [^"]*block--fold">\s*<details[^>]*>\s*'
        r'<summary[^>]*>.*?<b class="money[^"]*">([^<]+)</b>.*?</summary>\s*'
        r'<ul class="fold-rows">(.*?)</ul>\s*</details>\s*</li>',
        html,
        re.S,
    )
    assert len(folds) == 3
    printed_sums = []
    for summary_amount, rows_html in folds:
        row_amounts = [parse_paise(x) for x in re.findall(r'<b class="money[^"]*">([^<]+)</b>', rows_html)]
        assert len(row_amounts) >= 2
        fold_sum = parse_paise(summary_amount)
        assert fold_sum == sum(row_amounts)
        printed_sums.append(fold_sum)
    assert printed_sums == [20020 + 30035, 25050 + 14975, 5025 + 7550 + 10075]


def test_rendered_more_if_yes_clamped_at_zero(owner):
    p_down = owner.project(title="Lower confirm", price="50000")
    note = owner.noted(p_down, title="Logo tweak", price="2000")
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Logo tweak", "price": "1000", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))

    html_single = owner.get("/").get_data(as_text=True)
    assert rendered_waiting_total(html_single) == "₹0"
    assert "more if they say yes" not in html_single

    p_other = owner.project(title="Positive wait", price="50000")
    owner.extra(p_other, title="Fresh extra", price="5000", valid_until="2026-06-27")

    html_both = owner.get("/").get_data(as_text=True)
    assert rendered_waiting_total(html_both) == "₹5,000"
    assert "more if they say yes" not in job_card(html_both, "Lower confirm")
    assert "₹5,000 more if they say yes" in job_card(html_both, "Positive wait")


def test_across_link_only_when_unbilled_target_exists(owner, monkeypatch):
    p = owner.project(title="Across test", price="50000")
    approve_extra(owner, p, title="First", price="1000")

    html_short = owner.get("/").get_data(as_text=True)
    assert 'id="unbilled"' not in html_short
    assert 'href="#unbilled"' not in html_short
    assert "across 1 extra" in owner.text("/")

    monkeypatch.setattr(home, "SHORT", 1)
    approve_extra(owner, p, title="Second", price="2000")

    html_clipped = owner.get("/").get_data(as_text=True)
    assert 'id="unbilled"' in html_clipped
    assert '<a href="#unbilled">across 2 extras</a>' in html_clipped


def test_clipped_tower_shows_notice_and_show_all_links(owner, monkeypatch):
    monkeypatch.setattr(home, "SHORT", 2)
    p = owner.project(title="Clipped tower", price="50000")
    for n in range(3):
        owner.extra(p, title=f"W{n}", price="100", valid_until=f"2026-06-2{2 + n}")
        owner.noted(p, title=f"N{n}", price="50")

    html = owner.get("/").get_data(as_text=True)
    card = job_card(html, "Clipped tower")
    assert "Not every extra is shown here." in card
    assert 'href="/?show=waiting#waiting"' in card
    assert 'href="/?show=owed#unbilled"' in card

    monkeypatch.setattr(home, "SHORT", 20)
    unclipped_card = job_card(owner.get("/").get_data(as_text=True), "Clipped tower")
    assert "Not every extra is shown here." not in unclipped_card


def test_overbilled_warning_headed_check_these_bills(owner):
    p = owner.project(title="Check bills", price="50000")
    note = owner.noted(p, title="Overbilled item", price="3000")
    owner.ok(owner.post(f"/items/{note}/billed"))
    ask = int(owner.ok(owner.post(f"/items/{note}/confirm")).location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Overbilled item", "price": "2000", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    visit(owner, ask).approve()

    html = owner.get("/").get_data(as_text=True)
    heading = re.search(r'<h2 id="over-head">.*?</h2>', html, re.S)
    assert heading is not None
    assert "Check these bills" in heading.group(0)
    assert ">Billed</h2>" not in heading.group(0)
