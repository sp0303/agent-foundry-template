"""Parsed HTML checks: doses, columns, counts and other people's updates on rendered pages."""
from collections import Counter
from decimal import Decimal
import html
import re

from smriticare.fmt import day as fmt_day

FRACTIONS = {"\u00bc": ".25", "\u00bd": ".5", "\u00be": ".75"}
SLOTS = (("am", "Morning"), ("noon", "Afternoon"), ("night", "Night"))


def _parse_num(value: str) -> Decimal:
    text = value.strip()
    if text and text[-1] in FRACTIONS:
        return Decimal((text[:-1] or "0") + FRACTIONS[text[-1]])
    return Decimal(text)


def _inner_text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def _span_html(fragment: str, cls: str) -> str | None:
    pattern = rf'<span\s+class="(?:[^"]*\s)?{re.escape(cls)}(?:\s[^"]*)?"[^>]*>'
    match = re.search(pattern, fragment)
    if not match:
        return None
    pos = match.end()
    depth = 1
    for tag in re.finditer(r"<(/?)span(?:\s[^>]*)?>", fragment[pos:]):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return fragment[pos:pos + tag.start()]
    raise AssertionError(f"Unclosed <span class='{cls}'>")


def _span_text(fragment: str, cls: str) -> str | None:
    inner = _span_html(fragment, cls)
    return None if inner is None else _inner_text(inner)


def _raw(browser, path: str) -> str:
    response = browser.get(path)
    assert response.status_code == 200, (path, response.status_code)
    return response.get_data(as_text=True)


def _strip_columns(fragment: str) -> dict[str, str]:
    """Read (slot -> displayed dose value) from an m.strip() block, checking order and labels."""
    strip_html = _span_html(fragment, "strip")
    assert strip_html is not None, f"missing strip in {fragment!r}"
    out = {}
    positions = []
    for slot, expected_label in SLOTS:
        pattern = rf'<span\s+class="(?:[^"]*\s)?cell-{slot}(?:\s[^"]*)?"[^>]*>'
        match = re.search(pattern, strip_html)
        assert match is not None, f"missing cell-{slot} in {strip_html!r}"
        cell_html = _span_html(strip_html, f"cell-{slot}")
        assert cell_html is not None
        label = _span_text(cell_html, "cell-label")
        assert label == expected_label, (slot, label, expected_label)
        value = _span_text(cell_html, "cell-value")
        assert value is not None, f"missing cell-value in cell-{slot}"
        out[slot] = value
        positions.append((match.start(), slot))
    assert [slot for _, slot in sorted(positions)] == ["am", "noon", "night"], positions
    return out


def _home_chart_columns(page_html: str, med_name: str) -> dict[str, str]:
    """Read (band -> displayed dose) for med_name from Home's day chart, checking header order."""
    tables = re.findall(r'<table\s+class="day">(.*?)</table>', page_html, re.S)
    assert tables, "missing day chart table on Home"
    target = f'<span class="day-name">{html.escape(med_name)}</span>'
    for table in tables:
        row = re.search(rf'<tr>\s*<th\s+scope="row"\s+class="day-med">(?:(?!</tr>).)*?{re.escape(target)}.*?</tr>',
                        table, re.S)
        if not row:
            continue
        thead = re.search(r"<thead>(.*?)</thead>", table, re.S)
        assert thead, "missing <thead> in day chart"
        headers = re.findall(r'<th\s+scope="col"\s+class="band\s+(am|noon|night)">(.*?)</th>', thead.group(1), re.S)
        assert [(cls, _inner_text(body)) for cls, body in headers] == list(SLOTS), headers
        tds = re.findall(r'<td\s+class="band\s+(am|noon|night)">(.*?)</td>', row.group(0), re.S)
        assert [cls for cls, _ in tds] == ["am", "noon", "night"], tds
        return {cls: _inner_text(body) for cls, body in tds}
    raise AssertionError(f"medicine {med_name!r} not found in Home day chart")


def _home_other_dose(page_html: str, med_name: str) -> str:
    target = f'<span class="day-name">{html.escape(med_name)}</span>'
    for ul in re.findall(r'<ul\s+class="other-doses">(.*?)</ul>', page_html, re.S):
        for li in re.findall(r"<li>(.*?)</li>", ul, re.S):
            if target in li:
                value = _span_text(li, "other-when")
                assert value is not None, f"missing other-when for {med_name!r}: {li!r}"
                return value
    raise AssertionError(f"medicine {med_name!r} not found in Home other-doses list")


def _med_list_row(page_html: str, med_name: str) -> str:
    for row in re.findall(r'<a\s+class="row med-row"[^>]*>(.*?)</a>', page_html, re.S):
        title = _span_text(row, "row-title")
        if title == med_name or (title and title.startswith(med_name + " ")):
            return row
    raise AssertionError(f"medicine {med_name!r} not found on medicines list")


def _brief_dose(page_html: str, med_name: str) -> str:
    target = f'<span class="name">{html.escape(med_name)}</span>'
    row = re.search(rf'<tr>\s*<th\s+scope="row">{re.escape(target)}(?:(?!</tr>).)*?</tr>', page_html, re.S)
    assert row is not None, f"medicine {med_name!r} not found in brief table"
    cell = re.search(r'<td\s+class="dose(?:\s+words)?">(.*?)</td>', row.group(0), re.S)
    assert cell is not None, f"missing dose cell for {med_name!r}: {row.group(0)!r}"
    return _inner_text(cell.group(1))


def _wrapup_med_strip(page_html: str, med_name: str) -> dict[str, str]:
    for legend in re.findall(r"<legend>(.*?)</legend>", page_html, re.S):
        if re.match(rf"\s*{re.escape(html.escape(med_name))}(?:\s|<|$)", legend):
            return _strip_columns(legend)
    raise AssertionError(f"medicine {med_name!r} not found in wrap-up legends")


def _home_medicines_section(page_html: str) -> str:
    match = re.search(r'<section\s+class="slip"\s+aria-labelledby="meds">(.*?)</section>', page_html, re.S)
    assert match is not None, "missing medicines section on Home"
    return match.group(1)


def _assert_four_part(raw_dose: str, expected: list[Decimal], page_label: str) -> None:
    parts = raw_dose.split("-")
    assert len(parts) == 4, (page_label, raw_dose)
    assert [_parse_num(part) for part in parts] == expected, (page_label, raw_dose)


def test_dose_columns_1_half_2_across_pages(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    med_id = owner.add_medicine(person, "DoseCheckMed", morning="1", afternoon="0.5", night="2")
    visit_id = owner.add_visit(person, now.day(0), doctor="Dr Sudha Menon")
    want = {"am": "1", "noon": "½", "night": "2"}

    home_html = _raw(owner, f"/?person={person}")
    assert _home_chart_columns(home_html, "DoseCheckMed") == want

    list_html = _raw(owner, f"/people/{person}/medicines")
    assert _strip_columns(_med_list_row(list_html, "DoseCheckMed")) == want

    med_html = _raw(owner, f"/medicines/{med_id}")
    assert _strip_columns(med_html) == want

    change_html = _raw(owner, f"/medicines/{med_id}/change")
    assert _strip_columns(change_html) == want
    for field_name, expected_val in (("morning", "1"), ("afternoon", "0.5"), ("night", "2")):
        input_match = re.search(rf'id="f-{field_name}"\s+name="{field_name}"[^>]*value="([^"]*)"', change_html)
        assert input_match is not None, f"missing input f-{field_name} on change page"
        assert re.fullmatch(r"[0-9.]*", input_match.group(1)), input_match.group(1)
        assert _parse_num(input_match.group(1)) == _parse_num(expected_val), (field_name, input_match.group(1))

    wrapup_html = _raw(owner, f"/visits/{visit_id}/wrap-up")
    assert _wrapup_med_strip(wrapup_html, "DoseCheckMed") == want


def test_four_part_dose_keeps_all_four_parts(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    med_id = owner.add_medicine(person, "FourPartMed", other="1-1-1-0.5")
    visit_id = owner.add_visit(person, now.day(2), doctor="Dr Sudha Menon")
    want = [Decimal("1"), Decimal("1"), Decimal("1"), Decimal("0.5")]

    home_html = _raw(owner, f"/?person={person}")
    _assert_four_part(_home_other_dose(home_html, "FourPartMed"), want, "home")

    list_html = _raw(owner, f"/people/{person}/medicines")
    list_dose = _span_text(_med_list_row(list_html, "FourPartMed"), "dose")
    assert list_dose is not None, "missing dose span on medicines list"
    _assert_four_part(list_dose, want, "medicines")

    med_html = _raw(owner, f"/medicines/{med_id}")
    med_dose = _span_text(med_html, "dose")
    assert med_dose is not None, "missing dose span on medicine page"
    _assert_four_part(med_dose, want, "medicine")

    brief_html = _raw(owner, f"/visits/{visit_id}/brief")
    _assert_four_part(_brief_dose(brief_html, "FourPartMed"), want, "brief")


def test_home_twelve_mixed_medicines_once_each_and_show_more_count(owner):
    person = owner.add_person("Savitri Kulkarni")
    entries = (
        ("M01 Daily", dict(morning="1")),
        ("M02 Word", dict(other="If needed")),
        ("M03 Daily", dict(morning="0.5", night="1")),
        ("M04 Word", dict(other="Once a week")),
        ("M05 Daily", dict(morning="1", afternoon="0.5", night="1")),
        ("M06 Word", dict(other="Every Monday")),
        ("M07 Daily", dict(night="1")),
        ("M08 Daily", dict(morning="2")),
        ("M09 Word", dict(other="Before breakfast")),
        ("M10 Daily", dict(afternoon="0.5")),
        ("M11 Word", dict(other="1-1-1-0.5")),
        ("M12 No Dose", {}),
    )
    for name, fields in entries:
        owner.add_medicine(person, name, **fields)
    expected_names = [name for name, _ in entries]

    section = _home_medicines_section(_raw(owner, f"/?person={person}"))
    all_names = [html.unescape(n) for n in re.findall(r'<span class="day-name">(.*?)</span>', section)]
    assert Counter(all_names) == Counter(expected_names), all_names
    for name in expected_names:
        assert section.count(html.escape(name)) == 1, name

    before_more, sep, rest = section.partition('<details class="more-meds">')
    assert sep, 'expected <details class="more-meds"> on Home'
    hidden_html, end_sep, _ = rest.partition("</details>")
    assert end_sep, 'unclosed <details class="more-meds"> on Home'

    shown_names = [html.unescape(n) for n in re.findall(r'<span class="day-name">(.*?)</span>', before_more)]
    hidden_names = [html.unescape(n) for n in re.findall(r'<span class="day-name">(.*?)</span>', hidden_html)]
    assert "M12 No Dose" in shown_names and "M12 No Dose" not in hidden_names
    assert set(shown_names).isdisjoint(set(hidden_names))
    assert Counter(shown_names + hidden_names) == Counter(expected_names)

    more_match = re.search(r"Show\s+(\d+)\s+more\s+medicine", hidden_html)
    assert more_match is not None, f"missing 'Show n more' label in {hidden_html!r}"
    shown_more_count = int(more_match.group(1))

    hidden_chart_rows = sum(
        len(re.findall(r'<th\s+scope="row"\s+class="day-med">', table))
        for table in re.findall(r'<table\s+class="day">(.*?)</table>', hidden_html, re.S)
    )
    hidden_other_rows = sum(
        len(re.findall(r"<li>", ul))
        for ul in re.findall(r'<ul\s+class="other-doses">(.*?)</ul>', hidden_html, re.S)
    )
    assert hidden_chart_rows > 0 and hidden_other_rows > 0
    assert shown_more_count == hidden_chart_rows + hidden_other_rows


def test_other_person_two_overdue_follow_ups(owner, now):
    chosen = owner.add_person("Savitri Kulkarni")
    other = owner.add_person("Ramesh Kulkarni")
    owner.add_visit(chosen, now.day(2), doctor="Dr Sudha Menon")
    newer_due = now.day(-2)
    oldest_due = now.day(-6)
    # Add the newer one first to verify ordering uses due_date, not insertion order.
    owner.add_follow_up(other, "Repeat BP reading", due=newer_due, who="Meera")
    owner.add_follow_up(other, "Show sugar report", due=oldest_due, who="Rohan")

    html_page = _raw(owner, f"/?person={chosen}")
    section = re.search(r'<section\s+aria-label="Overdue">(.*?)</section>', html_page, re.S)
    assert section is not None, "missing Overdue section on Home"
    rows = re.findall(rf'<a\s+class="row row-alert"\s+href="/\?person={other}">(.*?)</a>', section.group(1), re.S)
    assert len(rows) == 1, rows
    title = _span_text(rows[0], "row-title")
    line = _span_text(rows[0], "row-line")
    oldest_label = fmt_day(oldest_due, year=False)
    newer_label = fmt_day(newer_due, year=False)
    assert title == "Ramesh: 2 things overdue", title
    assert line is not None and f"Oldest since {oldest_label}" in line, line
    assert "Show sugar report" in line and "Rohan" in line, line
    assert newer_label not in line, line


def test_other_person_visit_today_and_tomorrow_both_shown(owner, now):
    chosen = owner.add_person("Asha Rao")
    other = owner.add_person("Bina Rao")
    owner.add_visit(other, now.day(0), doctor="Dr One", visit_time="09:30")
    owner.add_visit(other, now.day(1), doctor="Dr Two", visit_time="15:00")

    html_page = _raw(owner, f"/?person={chosen}")
    rows = re.findall(rf'<a\s+class="row"\s+href="/\?person={other}">(.*?)</a>', html_page, re.S)
    parsed = [(_span_text(row, "row-title"), _span_text(row, "row-line")) for row in rows]
    assert ("Bina: visit today", "9:30 am, Dr One") in parsed, parsed
    assert ("Bina: visit tomorrow", "3:00 pm, Dr Two") in parsed, parsed
    assert len(parsed) == 2, parsed


def test_units_only_medicine_says_time_not_recorded(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    med_id = owner.add_medicine(person, "UnitsOnlyMed", units="2")
    visit_id = owner.add_visit(person, now.day(2), doctor="Dr Sudha Menon")

    home_dose = _home_other_dose(_raw(owner, f"/?person={person}"), "UnitsOnlyMed")
    list_dose = _span_text(_med_list_row(_raw(owner, f"/people/{person}/medicines"), "UnitsOnlyMed"), "dose")
    med_dose = _span_text(_raw(owner, f"/medicines/{med_id}"), "dose")
    brief_dose = _brief_dose(_raw(owner, f"/visits/{visit_id}/brief"), "UnitsOnlyMed")

    for label, text in (("home", home_dose), ("medicines", list_dose), ("medicine", med_dose), ("brief", brief_dose)):
        assert text is not None, label
        low = text.lower()
        assert "2 a day" in low, (label, text)
        assert "time not recorded" in low, (label, text)
