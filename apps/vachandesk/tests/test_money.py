"""K12: exact to the paisa, Indian grouping."""
import pytest

from app import money


@pytest.mark.parametrize("text,paise,shown", [
    ("0.01", 1, "₹0.01"),
    ("999", 99900, "₹999"),
    ("1,000", 100000, "₹1,000"),
    ("125000", 12500000, "₹1,25,000"),
    ("₹ 1,25,000", 12500000, "₹1,25,000"),
    ("4000.50", 400050, "₹4,000.50"),
    ("4000.5", 400050, "₹4,000.50"),
    ("99,99,99,999.99", 99999999999, "₹99,99,99,999.99"),
    ("0", 0, "₹0"),
])
def test_parse_and_format(text, paise, shown):
    assert money.parse(text) == paise
    assert money.fmt(paise) == shown


@pytest.mark.parametrize("text", [
    "1.005", "-5", "abc", "", "4k", "1e5", "4000.", ".5", "100,00,00,000", "4 000 rs", "४०००",
])
def test_refused(text):
    assert money.parse(text) is None


def test_plain_and_field():
    assert money.plain(400000) == "4000.00"
    assert money.plain(1) == "0.01"
    assert money.field(400000) == "4000"
    assert money.field(400050) == "4000.50"
    assert money.field(None) == ""


def test_form_shows_error_and_keeps_value(owner):
    project = owner.project()
    for bad in ("10.005", "-1", "ten", "0"):
        response = owner.post("/extras/new", {"project": str(project), "title": "x", "price": bad})
        assert response.status_code == 400
        assert f'value="{bad}"' in response.get_data(as_text=True)
    assert owner.one("SELECT COUNT(*) FROM items") == 0
