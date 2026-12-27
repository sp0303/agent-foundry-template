"""Shared AI assistant helper package."""
from .. import db


def forget(owner_id, email=None):
    """Remove chats, cards, agreements, photos, ai_days and ai_grants; anonymise ai_calls.

    When `email` is given, only that person's records inside `owner_id` are
    affected. When `email` is None, every record for `owner_id` is affected.
    """
    database = db.mongo()
    if email is None:
        emails = set()
        for name in ("chats", "helper_cards", "helper_photos", "ai_calls", "ai_grants"):
            for value in database[name].distinct("email", {"owner_id": owner_id}):
                if isinstance(value, str) and value and value != "deleted":
                    emails.add(value)
        scope = {"owner_id": owner_id}
        database["chats"].delete_many(scope)
        database["helper_cards"].delete_many(scope)
        database["helper_photos"].delete_many(scope)
        database["ai_grants"].delete_many(scope)
        if emails:
            sorted_emails = sorted(emails)
            database["helper_agreed"].delete_many(
                {"$or": [{"owner_id": owner_id}, {"email": {"$in": sorted_emails}}]}
            )
            database["ai_days"].delete_many({"email": {"$in": sorted_emails}})
        else:
            database["helper_agreed"].delete_many(scope)
        database["ai_calls"].update_many(scope, {"$set": {"email": "deleted"}})
        return

    norm = email.strip().lower()
    scope = {"owner_id": owner_id, "email": norm}
    database["chats"].delete_many(scope)
    database["helper_cards"].delete_many(scope)
    database["helper_photos"].delete_many(scope)
    database["ai_grants"].delete_many(scope)
    database["ai_days"].delete_many({"email": norm})
    database["helper_agreed"].delete_many(
        {"email": norm, "$or": [{"owner_id": owner_id}, {"owner_id": {"$exists": False}}]}
    )
    database["ai_calls"].update_many(scope, {"$set": {"email": "deleted"}})
