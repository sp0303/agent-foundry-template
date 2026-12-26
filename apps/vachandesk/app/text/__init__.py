"""All interface text. A missing key raises, so none can slip through."""
from .. import brand
from .en import TEXT


def t(key, **values):
    return TEXT[key].format(app=brand.NAME, **values)


def tn(key, count):
    """Counted text: key.one or key.other."""
    return t(f"{key}.{'one' if count == 1 else 'other'}", count=count)
