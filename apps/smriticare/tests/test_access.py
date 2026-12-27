"""Logged out, nothing but the public pages (A2)."""
from conftest import PDF, Browser, text
from test_security import fill

PUBLIC_PATHS = {"/healthz", "/static/<path:filename>", "/welcome", "/sample", "/privacy", "/goodbye", "/signup",
                "/login", "/login/finish", "/join/<token>", "/join/<token>/finish"}


def test_every_private_route_redirects_to_login(owner, app, now):
    person = owner.add_person("Zzperson")
    owner.upload(person, PDF, title="Zzreport")
    owner.add_visit(person, now.day(1))
    anon = Browser(app)
    checked = 0
    for rule in app.url_map.iter_rules():
        if rule.rule in PUBLIC_PATHS:
            continue
        for method in rule.methods & {"GET", "POST"}:
            path = fill(rule)
            response = anon.http.open(path, method=method)
            if path == "/":
                assert response.headers["Location"] == "/welcome"
            else:
                assert response.status_code == 303, (method, path)
                assert response.headers["Location"].startswith("/login"), (method, path)
            assert "Zz" not in text(response)
            checked += 1
    assert checked > 70


def test_unknown_paths_look_like_private_ones(anon):
    for path in ("/nope", "/people/999999", "/reports/1/file", "/reports/99999999999999999999/file"):
        response = anon.get(path)
        assert response.status_code == 303 and response.headers["Location"].startswith("/login?next="), path
    assert anon.http.put("/people").headers["Location"].startswith("/login")
    assert anon.get("/").headers["Location"] == "/welcome"


def test_only_the_expected_routes_are_public(app):
    from smriticare import PUBLIC
    assert {rule.rule for rule in app.url_map.iter_rules() if rule.endpoint in PUBLIC} == PUBLIC_PATHS


def test_logged_in_unknown_pages_are_not_found(owner):
    assert "We cannot find that page." in owner.page("/nope", 404)
    owner.page("/reports/99999999999999999999/file", 404)
    owner.page("/people/99999999999999999999", 404)


def test_admin_routes_are_not_found_for_non_admin(owner, app):
    checked = 0
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith("admin."):
            continue
        for method in rule.methods & {"GET", "POST"}:
            path = fill(rule)
            response = owner.get(path) if method == "GET" else owner.post(path, {})
            assert response.status_code == 404, (method, path, response.status_code)
            checked += 1
    assert checked > 0


def test_helper_routes_need_sign_in(app):
    anon = Browser(app)
    checked = 0
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith("helper."):
            continue
        for method in rule.methods & {"GET", "POST"}:
            path = fill(rule)
            response = anon.http.open(path, method=method)
            assert response.status_code == 303, (method, path, response.status_code)
            assert response.headers["Location"].startswith("/login"), (method, path)
            checked += 1
    assert checked > 0
