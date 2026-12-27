"""All interface text. Hindi later means text/hi.py and a way to choose it."""
from . import admin_en, helper_en
from .en import APP_NAME, DAYS, MONTHS, TEXT

TEXT.update(helper_en.TEXT)
TEXT.update(admin_en.TEXT)


def t(key: str, **values) -> str:
    """A missing key raises, so a typo cannot reach a family's screen."""
    text = TEXT[key]
    return text.format(**values) if values else text


__all__ = ["t", "APP_NAME", "DAYS", "MONTHS", "TEXT"]
