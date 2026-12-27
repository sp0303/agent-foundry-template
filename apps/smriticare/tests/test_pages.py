"""Every page renders without inline script or style, and templates hold no words of their
own (A10, automated part)."""
import re
from pathlib import Path

import pytest

from conftest import Browser, text
from smriticare.text import TEXT, t
from test_isolation import populate

PACKAGE = Path(__file__).parent.parent / "smriticare"
# Routes that do not answer with a page of their own.
NOT_PAGES = {"static", "healthz", "public.goodbye", "reports.file", "family.export", "visits.calendar_file",
             "follow_ups.calendar_file"}


def check(page, path):
    assert not re.search(r"<style|<script(?![^>]*\ssrc=)", page), path
    assert not re.search(r"\s(style|on\w+)=[\"']", page), path
    assert page.count("<h1") == 1, path
    assert 'name="viewport"' in page, path


@pytest.fixture
def app(ai_app):
    return ai_app


def test_every_get_page(owner, app, now):
    ids = populate(owner, now, "Aa")
    Browser(app).join(owner.invite(), "rohan")
    ids["user_id"] = owner.value("SELECT id FROM users WHERE email LIKE 'rohan%'")
    anon = Browser(app)
    token = owner.invite()
    seen = set()
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods or rule.endpoint in NOT_PAGES:
            continue
        if rule.endpoint.startswith("admin."):
            continue  # 404 for everyone else: tests/test_admin.py walks these
        path = rule.rule.replace("<token>", token)
        for name in rule.arguments - {"token"}:
            path = path.replace(f"<int:{name}>", str(ids[name]))
        browser = anon if rule.endpoint in ("auth.signup", "auth.login", "auth.join") else owner
        response = browser.get(path, follow_redirects=True)
        assert response.status_code == 200, (path, response.status_code)
        check(text(response), path)
        seen.add(rule.endpoint)
    assert len(seen) > 30
    done = ids["visit_id"]
    owner.wrap(done, "medicines", {"changed_any": "no"})
    for path in (f"/visits/{done}", f"/visits/{done}/wrap-up", "/goodbye"):
        check(owner.page(path), path)


def template_words(source: str) -> str:
    source = re.sub(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", " ", source, flags=re.S)
    source = re.sub(r"<svg.*?</svg>", " ", source, flags=re.S)
    # attribute pairs that a macro builds outside a tag; literal labels are checked separately
    source = re.sub(r'\baria-(?:describedby|invalid)="[^"]*"', " ", source)
    source = re.sub(r"<!doctype[^>]*>|<[^<>]*>|&[a-z]+;", " ", source, flags=re.S | re.I)
    return source.replace("SmritiCare", " ")


def test_templates_have_no_literal_words():
    for path in (PACKAGE / "templates").glob("*.html"):
        source = path.read_text(encoding="utf-8")
        left = re.findall(r"[^\W\d_]{2,}", template_words(source))
        assert not left, f"{path.name}: {left}"
        for attribute in re.findall(r'\s(?:aria-label|placeholder|title|alt)="([^"{]*)"', source):
            assert not attribute.strip(), f"{path.name}: {attribute}"


def test_every_key_used_exists():
    used = set()
    for path in [*(PACKAGE / "templates").glob("*.html"), *PACKAGE.rglob("*.py")]:
        used.update(re.findall(r"""\bt\(\s*['"]([a-z0-9_.]+)['"]\s*[,)]""", path.read_text(encoding="utf-8")))
    assert used and not used - set(TEXT)


def test_a_missing_key_raises():
    with pytest.raises(KeyError):
        t("no.such.key")


def test_product_name_is_in_one_place():
    for path in [*(PACKAGE / "templates").glob("*.html"), *PACKAGE.rglob("*.py")]:
        lines = [l for l in path.read_text(encoding="utf-8").splitlines() if "SmritiCare" in l]
        if path.name == "en.py":
            assert lines == ['APP_NAME = "SmritiCare"']
        elif path.name != "__init__.py":
            assert not lines, f"{path.name}: {lines}"


def test_static_files_carry_no_hardcoded_addresses():
    for path in (PACKAGE / "static").glob("*.[cj]s*"):
        assert not re.search(r"""url\(\s*['"]?/|['"]/[a-z]""", path.read_text(encoding="utf-8")), path.name


def test_tokens_are_a_copy_of_the_design():
    design = PACKAGE.parent / "design" / "tokens.css"
    assert (PACKAGE / "static" / "tokens.css").read_bytes() == design.read_bytes()
