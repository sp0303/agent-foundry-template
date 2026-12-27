"""Made-up drafts for tests and for trying the screens: no key, no network, the same answer for
the same message. Each line of the message is one request. The messages `timeout`, `refused`,
`unavailable`, `bad` and `none` give those outcomes."""
import json

from . import AiError
from .checks import MAX_REQUESTS, TITLE

FAILURES = {"timeout": "timeout", "refused": "refused", "unavailable": "unavailable",
            "bad": "bad_answer"}


def ask(instructions, data, schema, max_tokens, deadline, cfg):
    sent = json.loads(data)
    message = sent["their_message"]
    if message in FAILURES:
        raise AiError(FAILURES[message])
    lines = [] if message == "none" else \
        [line.strip() for line in message.split("\n") if line.strip()]
    requests = []
    for line in lines[:MAX_REQUESTS]:
        verdict, quote = "not_sure", None
        # A line of theirs that repeats a whole scope line gets that line as its opinion.
        for name, opinion in (("included", "included"), ("not_included", "extra")):
            for scope in sent[name]:
                if quote is None and len(scope) >= 8 and scope.casefold() in line.casefold():
                    verdict, quote = opinion, scope
        requests.append({"title": f"[Made-up] {line}"[:TITLE], "details": line[:1000],
                         "message": "[Made-up] I have written this up as an extra for you to check.",
                         "verdict": verdict, "quote": quote})
    return json.dumps({"requests": requests, "more": len(lines) > MAX_REQUESTS})
