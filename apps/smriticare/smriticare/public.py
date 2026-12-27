"""Pages anyone can see, and the health check."""
import os
import secrets

from flask import Blueprint, current_app, g, jsonify, request

from . import db, slip
from .brief import brief_text
from .sample import sample_brief
from .web import page

bp = Blueprint("public", __name__)


def healthz():
    try:
        data_dir = current_app.config["DATA_DIR"]
        if not db.healthy():
            raise OSError("database not ready")
        probe = os.path.join(data_dir, "tmp", f"health-{secrets.token_hex(8)}")
        with open(probe, "x"):
            pass
        os.unlink(probe)
    except Exception:
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok")


def carried_code() -> str | None:
    """A sign-up code from a printed card, passed on to the sign-up link."""
    code = request.args.get("code", "")
    return code if 4 <= len(code) <= 40 and code.replace("-", "").isalnum() and code.isascii() else None


@bp.get("/welcome")
def welcome():
    return page("welcome.html", code=carried_code(), closed=not current_app.config["OPEN_SIGNUP"])


@bp.get("/sample")
def sample():
    brief = sample_brief()
    text = brief_text(brief, current_app.config["PUBLIC_URL"] + "/sample")
    return page("brief.html", brief=brief, text=text, sample=True, code=carried_code(), first=False)


@bp.get("/privacy")
def privacy():
    config = current_app.config
    return page("privacy.html", operator=config["OPERATOR_NAME"], contact=config["OPERATOR_CONTACT"],
                country=config["OPERATOR_COUNTRY"], backup_days=config["BACKUP_DAYS"] + 1,
                ai=config["AI_NOTICE"] if slip.available() else None,
                helper_on=bool(config["GEMINI_API_KEY"]))


@bp.get("/goodbye")
def goodbye():
    return page("goodbye.html")
