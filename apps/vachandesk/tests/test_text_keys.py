"""A missing text key is a 500, and a key built from a variable is missed by reading the code."""
import re
from pathlib import Path

from app import messages, projects, tally
from app.text import TEXT

from conftest import text_of, visit

APP = Path(__file__).resolve().parents[1] / "app"


def test_an_older_version_of_a_cut_off_extra_still_opens(owner):
    first = owner.extra(owner.project())
    response = owner.ok(owner.post(f"/items/{first}/revise"))
    second = int(re.search(r"/items/(\d+)", response.location).group(1))
    owner.ok(owner.post(f"/items/{second}/send"))
    owner.ok(owner.post(f"/items/{second}/wrong-person"))
    assert "This link was cut off. It no longer works." in text_of(owner.get(f"/items/{first}"))


def source(pattern):
    return "\n".join(p.read_text() for p in sorted(APP.rglob(pattern)) if p.name != "en.py")


def test_every_key_built_from_a_variable_exists():
    templates, code = source("*.html"), source("*.py")
    everything = templates + code
    built = set(re.findall(r"'([a-z0-9_.]+\.)' *~", templates))
    built |= set(re.findall(r"~ *'(\.[a-z0-9_.]+)'", templates))
    built |= set(re.findall(r"[\"']([a-z0-9_]+\.[a-z0-9_.]*)[\"'] *\+", code))
    built |= set(re.findall(r"f[\"']((?:[a-z0-9_]+\.)+)\{", code))

    schema = source("*.sql")
    def allowed(column):
        return re.findall(r"'(\w+)'", re.search(rf"\b{column} IN \(([^)]*)\)", schema).group(1))

    codes = {400, 404, 405, 413, 500}  # Flask's own
    codes |= {int(c) for c in re.findall(r"abort\((\d+)", code)} - {410}  # 410: client page only
    codes |= {int(c) for c in re.findall(r"Refused\([^)]*, (\d+)\)", code)} - {410}
    codes.add(409)  # Refused's default
    values = {
        "item.link_cut.": allowed("reason") + ["capped"],
        "gst.": allowed("gst_mode"),
        "gst_start.": allowed("gst_mode"),
        "statement.gst.": allowed("gst_mode"),
        "noted.client_said.": tally.ANSWERED,
        # items.view_state, and "billed" for a page that shows it
        "status.": ["noted", "removed", "draft", "approved", "replaced", "declined", "updating",
                    "withdrawn", "open", "expired", "billed", "set_aside"],
        "stamp.": re.findall(r"stamp\('(\w+)'\)", templates)
                  + ["declined", "expired", "replaced", "withdrawn", "set_aside"],
        "event.": [*projects.STEP, "project", "approved", "declined", "withdrawn", "removed"],
        "message.": ["send", "scope", "nocharge", "nocharge_plain", "newversion", "nudge",
                     "answered", "record"],
        "month.": range(1, 13),
        "client.earlier.": tally.ANSWERED,
        "client.earlier_free.": tally.ANSWERED,
        "client.before.": tally.ANSWERED,
        "client.before_free.": tally.ANSWERED,
        "statement.said.": tally.ANSWERED,
        "error.http.": sorted(codes),
        # dynamic reasons mapped in app/helper/routes.py when gemini.Unavailable is raised
        "helper.err.": ["off", "busy", "network", "refused"],
        # the second button of a confirmation
        ".yes": re.findall(r"'([a-z0-9_]+\.[a-z0-9_.]+)'[^)\n]*\bconfirm='", templates),
    }
    assert built == set(values), "a new kind of built key: list its possible values here"
    keys = [v + part if part.startswith(".") else part + str(v)
            for part, found in values.items() for v in found]
    counted = re.findall(r"\btn\(['\"]([a-z0-9_.]+)['\"]", everything)
    keys += [f"{key}.{form}" for key in counted for form in ("one", "other")]
    assert counted and all(values.values())
    assert len(values[".yes"]) == templates.count("confirm='")
    assert sorted(k for k in set(keys) if k not in TEXT) == []
    assert messages.pick({"kind": "scope"}) in values["message."]
