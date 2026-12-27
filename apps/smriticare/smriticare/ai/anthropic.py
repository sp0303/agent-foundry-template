"""Claude, over the Messages API with the standard library.

Request and answer shapes are from Anthropic's Claude API reference (the claude-api skill,
read 27 December 2026). When the vendor changes its API, this file is what to update."""
import base64
import json

from . import SlipError, post_json

HOST = "api.anthropic.com"
PATH = "/v1/messages"
VERSION = "2026-10-21"
# A hard cap on the model's thinking and its answer together. A cut answer is bad_answer.
MAX_TOKENS = 2000
# These refuse the effort setting. Others are asked to think little, to fit inside the cap.
NO_EFFORT = ("claude-haiku-4-5", "claude-sonnet-4-5")


def read(jpeg: bytes, *, instructions: str, schema: dict, model: str, key: str, deadline: float) -> dict:
    output = {"format": {"type": "json_schema", "schema": schema}}
    if not model.startswith(NO_EFFORT):
        output["effort"] = "low"
    message = post_json(HOST, PATH, {
        "content-type": "application/json",
        "x-api-key": key,
        "anthropic-version": VERSION,
    }, {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": instructions,
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.standard_b64encode(jpeg).decode("ascii")}}]}],
        "output_config": output,
    }, deadline=deadline)
    try:
        stop = message["stop_reason"]
        if stop == "refusal":
            raise SlipError("refused")
        if stop != "end_turn":  # max_tokens, schema_enforcement_failed and the rest
            raise SlipError("bad_answer")
        text = [block["text"] for block in message["content"] if block["type"] == "text"][-1]
        return json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise SlipError("bad_answer") from None
