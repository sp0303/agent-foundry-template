import copy, os, re, random, html, threading
import pytest
from conftest import Browser, JPG, text
from test_slip_screen import *
from test_slip_screen import Slip, one, answers, medicines, events, ticked, fields
from smriticare import clock
from smriticare.ai import accuracy

def vis(resp_or_str):
    s = resp_or_str if isinstance(resp_or_str, str) else resp_or_str.get_data(as_text=True)
    s = s[s.find("<main"):] if "<main" in s else s
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))

def test_a_unread_strength(owner, now, monkeypatch):
    p = owner.add_person(); owner.add_medicine(p, "Metformin", strength="500 mg", morning="1", night="1")
    answers(monkeypatch, one("Metformin", None, "1-0-1"))
    s = Slip(owner, now, person=p)
    print("\nQQ unread strength:", vis(s.page())[:900])

def test_b_bd(owner, now, monkeypatch):
    p = owner.add_person()
    v0 = owner.add_visit(p, now.day(-30)); owner.wrap(v0, "medicines", {"changed_any": "no"})
    m = owner.add_medicine(p, "Metformin", strength="500 mg", morning="1", night="1", stock="60", start_date="2026-01-01")
    answers(monkeypatch, one("Metformin", "500 mg", "BD"))
    s = Slip(owner, now, person=p)
    print("\nQQ bd:", vis(s.page())[:1500])
    s.save(ticked(0, slip_0_choice=str(m)))
    print("QQ row", {k: medicines(owner)[0][k] for k in ("pattern","units_milli","stock_milli")})
    v = owner.add_visit(p, now.day(3), doctor="Dr Other"); owner.wrap(s.visit, "medicines", {"changed_any": "no", f"med-{m}-seen": owner.seen(m), f"med-{m}-action": "same"})
    print("QQ brief:", vis(owner.page(f"/visits/{v}/brief"))[150:620])

def test_c_name_edited_off(owner, now, monkeypatch):
    p = owner.add_person(); m = owner.add_medicine(p, "Metformin", strength="500 mg", morning="1")
    answers(monkeypatch, one("Metformin", "850 mg", "1-0-1"))
    s = Slip(owner, now, person=p)
    r = s.save({**ticked(0), "slip-0-choice": str(m), "slip-0-name": "Metformin SR"}, 409)
    print("\nQQ off:", vis(r)[:900]); b = r.get_data(as_text=True)
    print("QQ radio", 'name="slip-0-choice"' in b, 'id="f-slip-0-choice"' in b)
    d = fields(b, s.url); r = owner.post(s.url, d); print("QQ second", r.status_code)

def test_d_lost_typing(owner, app, now, monkeypatch):
    for how in ("off", "kind", "person", "report", "expired", "discard"):
        p = owner.add_person(how)
        s = Slip(owner, now, person=p)
        d = s.form(**{"slip-3-name": "ZzTypedName", "slip-3-tick": "1", "page": "1"})
        if how == "off": owner.ok("/family/ai/off")
        if how == "kind":
            owner.edit(f"/reports/{s.report}/edit", {"title": "x", "report_date": now.day(-1), "kind": "blood"})
            print("QQ kind now", owner.value("SELECT kind FROM reports WHERE id=?", s.report))
        if how == "person": owner.sql("SELECT 1"); r=owner.post(f"/people/{p}/delete", {"confirm": how, "name": how, "page":"1"}); print("QQ del", r.status_code, owner.value("SELECT COUNT(*) FROM persons WHERE id=?", p))
        if how == "report": r=owner.post(f"/reports/{s.report}/delete", {"page":"1"}); print("QQ del", r.status_code)
        if how == "expired": now.advance(days=8)
        if how == "discard": owner.ok(f"/reports/{s.report}/slip/discard")
        r = owner.post(s.url, d)
        print("QQ", how, r.status_code, "typed kept" if "ZzTypedName" in r.get_data(as_text=True) else "TYPED LOST", len(medicines(owner)), vis(r)[-260:] if r.status_code != 303 else r.headers["Location"])
        if how == "off": owner.opt_in()

def test_e_midread(owner, app, now, monkeypatch):
    from smriticare.ai import fake
    from smriticare import db
    for how in ("person", "off", "kind", "family", "midnight"):
        p = owner.add_person(how); s = Slip(owner, now, person=p, read=False)
        other = owner
        def read(jpeg, **k):
            conn = db.connect(app.config["DATA_DIR"])
            if how == "person": conn.execute("DELETE FROM persons WHERE id=?", (p,))
            if how == "off": conn.execute("UPDATE ai_consents SET withdrawn_at=1, withdrawn_by='x'"); conn.execute("DELETE FROM slip_reads")
            if how == "kind": conn.execute("UPDATE reports SET kind='blood' WHERE id=?", (s.report,))
            if how == "family": conn.execute("DELETE FROM persons"); conn.execute("DELETE FROM families")
            if how == "midnight": now.advance(days=1)
            conn.close(); return copy.deepcopy(fake.DRAFT)
        monkeypatch.setattr(fake, "read", read)
        if how == "family": continue
        r = owner.post(f"/reports/{s.report}/read"); r2 = owner.get(f"/reports/{s.report}/slip")
        print("QQ mid", how, r.status_code, r2.status_code, drafts(owner), [tuple(x) for x in owner.sql("SELECT day,reads FROM ai_family_days")])
        if how == "off": owner.opt_in()

def test_f_midnight(owner, app, now, monkeypatch):
    from smriticare.ai import photo
    from smriticare import slip as S
    now.set("2027-01-31T23:59:30+05:30") if False else None
    import datetime as D
    print("QQ clock", clock.today())
    s = Slip(owner, now, read=False)
    target = D.datetime(2027,1,31,23,59,50, tzinfo=D.timezone(D.timedelta(hours=5, minutes=30)))
    now.advance(seconds=int(target.timestamp()) - clock.now())
    def bad(path): now.advance(seconds=20); raise photo.BadPhoto()
    monkeypatch.setattr(photo, "prepare", bad)
    owner.post(f"/reports/{s.report}/read")
    print("QQ refund", clock.today(), [tuple(x) for x in owner.sql("SELECT day,reads FROM ai_family_days")], [tuple(x) for x in owner.sql("SELECT * FROM ai_months")])

def test_g_score():
    row = lambda n, s="5 mg", p="1-0-1": {"name": n, "strength": s, "pattern": p, "duration": ""}
    ok = ([row("Aa")]*3, [row("Aa")]*3)
    good = [([row(f"M{i}{j}") for j in range(3)],)*2 for i in range(27)]
    wrong = [([row("Xa")], [row("Xa", "50 mg")])]*3
    print("\nQQ 30 read, 3 wrong of 84:", accuracy.score(good + wrong, 2.0, 0)[1])
    unread = [([row(f"U{j}") for j in range(5)], None)]*20
    L, P = accuracy.score(good + wrong + unread, 2.0, 0); print("QQ plus 20 unread slips:", P, L[:3], L[-2:])
    miss = [([row(f"M{i}{j}") for j in range(4)], [row(f"M{i}0")]) for i in range(30)]
    print("QQ three of four missed on every slip:", accuracy.score(miss, 2.0, 0)[1])
    pat = [([row("Aa")], [row("Aa", p="1-0-0")])]*30
    print("QQ every timing wrong:", accuracy.score(pat, 2.0, 0)[1])
    print("QQ all rows blank:", accuracy.score([([row("Aa")], [])]*30, 2.0, 0)[1])
    swap = [([row(f"M{i}{j}") for j in range(4)],)*2 for i in range(29)] + [([row("Pa"), row("Pb")], [row("Pa"), row("Invented")])]
    print("QQ one invented + one missed:", accuracy.score(swap, 2.0, 0)[1])

def test_h_caution(owner, now):
    p = owner.add_person(); s = Slip(owner, now, person=p)
    s.save({**ticked(0, 1), "test-0-tick": "1", "test-0-by": now.day(5), "fu-tick": "1"})
    w = owner.page(f"/visits/{s.visit}/wrap-up"); print("\nQQ wording", "Any other change, or a medicine stopped?" in w)
    v = owner.value("SELECT id FROM visits WHERE visit_date='2030-01-15'")
    b1 = vis(owner.page(f"/visits/{v}/brief")); 
    owner.wrap(s.visit, "medicines", {"changed_any": "no", **{f"med-{m['id']}-seen": owner.seen(m["id"]) for m in medicines(owner)}, **{f"med-{m['id']}-action": "same" for m in medicines(owner)}})
    b2 = vis(owner.page(f"/visits/{v}/brief")); import difflib
    print("QQ before", b1[:1300]); print("QQ after", b2[:1300])
