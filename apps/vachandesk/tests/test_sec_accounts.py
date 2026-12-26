"""Kara M3 and M6: password races and lock-out. Each race is forced, not hoped for."""
import re
import threading

from werkzeug.security import check_password_hash as real_check

from app import auth
from conftest import Owner, csrf_in

OLD, NEW = "correct horse", "brand new pass"


def browser(app, ip=None):
    web = app.test_client()
    if ip:
        web.environ_base["REMOTE_ADDR"] = ip
    return web


def anon(web, path):
    return csrf_in(web.get(path).get_data(as_text=True))


def login(app, password=OLD, web=None, ip=None, name="kite"):
    web = web or browser(app, ip)
    return web, web.post("/login", data={"csrf": anon(web, "/login"), "login_name": name,
                                         "password": password})


def recover(app, code, password=NEW, ip=None):
    web = browser(app, ip)
    return web, web.post("/recover", data={"csrf": anon(web, "/recover"), "login_name": "kite",
                                           "code": code, "password": password})


def signed_in(web):
    return web.get("/settings").status_code == 200


def interleave(monkeypatch, action):
    """Run `action` once, in another thread, just after a password has been checked and before
    the request that checked it carries on."""
    ran = []

    def check(stored, password):
        result = real_check(stored, password)
        if not ran:
            ran.append(1)
            thread = threading.Thread(target=action)
            thread.start()
            thread.join(20)
        return result

    monkeypatch.setattr(auth, "check_password_hash", check)


def test_sign_in_with_the_old_password_loses_to_a_recovery(app, owner, monkeypatch):
    interleave(monkeypatch, lambda: recover(app, owner.recovery))
    web, response = login(app)
    assert response.status_code == 400 and not signed_in(web)
    assert login(app, NEW)[1].status_code == 303


def test_sign_in_with_the_old_password_loses_to_a_password_change(app, owner, monkeypatch):
    interleave(monkeypatch, lambda: owner.post("/settings/password",
                                               {"current": OLD, "password": NEW}))
    web, response = login(app)
    assert response.status_code == 400 and not signed_in(web)


def test_a_password_change_in_flight_cannot_undo_a_recovery(app, owner, monkeypatch):
    thief = login(app)[0]
    token = anon(thief, "/setup")
    interleave(monkeypatch, lambda: recover(app, owner.recovery))
    response = thief.post("/settings/password",
                          data={"csrf": token, "current": OLD, "password": "thief pass 1"})
    assert response.status_code == 400
    assert login(app, NEW)[1].status_code == 303
    assert login(app, "thief pass 1")[1].status_code == 400


def test_a_new_recovery_code_in_flight_cannot_undo_a_recovery(app, owner, monkeypatch):
    thief = login(app)[0]
    token = anon(thief, "/setup")
    fresh = []
    interleave(monkeypatch, lambda: fresh.append(recover(app, owner.recovery)[1]))
    response = thief.post("/settings/recovery-code", data={"csrf": token, "password": OLD})
    assert response.status_code == 400 and 'id="recovery-code"' not in response.get_data(as_text=True)
    mine = re.search(r'id="recovery-code">([^<]+)<', fresh[0].get_data(as_text=True)).group(1)
    assert recover(app, mine, "another pass")[1].status_code == 200


def test_reset_owner_stops_the_old_password_and_code(app, owner):
    result = app.test_cli_runner().invoke(args=["reset-owner", "kite"])
    code = result.output.split(": ")[1].strip()
    assert login(app)[1].status_code == 400
    assert recover(app, owner.recovery)[1].status_code == 400
    assert owner.get("/settings").status_code == 303
    assert recover(app, code)[1].status_code == 200
    assert login(app, NEW)[1].status_code == 303


def lock_name(app):
    for n in range(50):
        assert login(app, "wrong wrong", ip=f"10.0.{n}.1")[1].status_code == 400
    assert login(app, ip="10.9.9.9")[1].status_code == 429


def test_refused_tries_do_not_count_against_the_name(app, owner):
    codes = [login(app, "wrong wrong", ip="10.1.1.1")[1].status_code for _ in range(60)]
    assert codes.count(429) == 52
    assert owner.one("SELECT COUNT(*) FROM attempts") == 3 * 8 + 1  # the one is the sign-up
    assert login(app, ip="10.2.2.2")[1].status_code == 303


def test_a_device_that_signed_in_before_keeps_its_own_allowance(app, owner):
    mine = login(app, ip="10.5.5.5")[0]
    mine.post("/logout", data={"csrf": anon(mine, "/setup")})
    lock_name(app)
    assert login(app, web=mine)[1].status_code == 303
    mine.post("/logout", data={"csrf": anon(mine, "/setup")})
    codes = [login(app, "wrong wrong", web=mine)[1].status_code for _ in range(9)]
    assert codes == [400] * 8 + [429]


def test_a_device_allowance_is_for_one_business_and_ends_with_recovery(app, owner):
    other = Owner(app, "other", "Other")
    lock_name(app)
    assert login(app, web=other.web)[1].status_code == 429  # its cookie is for "other"
    recover(app, owner.recovery, ip="10.7.7.7")
    assert login(app, NEW, web=owner.web)[1].status_code == 429


def test_recovery_has_its_own_limit(app, owner):
    lock_name(app)
    assert recover(app, owner.recovery, ip="10.8.8.8")[1].status_code == 200


def test_recovery_guesses_are_still_limited(app, owner):
    codes = [recover(app, "x", ip="10.3.3.3")[1].status_code for _ in range(9)]
    assert codes == [400] * 8 + [429]


def test_signed_in_confirmations_ignore_failures_from_elsewhere(app, owner):
    lock_name(app)
    response = owner.post("/settings/recovery-code", {"password": OLD})
    assert response.status_code == 200


def test_ipv6_is_limited_by_its_64(app, owner):
    codes = [login(app, "wrong wrong", ip=f"2001:db8:0:1::{n:x}")[1].status_code
             for n in range(1, 10)]
    assert codes == [400] * 8 + [429]
    assert login(app, "wrong wrong", ip="2001:db8:0:2::1")[1].status_code == 400
