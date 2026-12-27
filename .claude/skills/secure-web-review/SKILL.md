---
name: secure-web-review
description: Use when reviewing or designing the security of a web app - threat modelling, sign-in, sessions, secret links, uploads, exports, outgoing requests, headers and CSP, AI features, dependencies. Includes detailed checklists for Python Flask servers and browser JavaScript, and how to prove a finding instead of guessing.
---

# Security review of a web app

## Order

1. **Model first, one page.** What is worth stealing or changing here? Who can send input, and where does it cross into trust? Use `references/prompt-template.md` and
   `references/security-controls-and-assets.md`. Name the three abuses that would hurt a real person most.
2. **Read the checklist for the stack**, whole file: `references/python-flask-web-server-security.md` for Flask,
   `references/javascript-general-web-frontend-security.md` for browser code. Use their search patterns on the diff.
3. **Attack the running app** on localhost with made-up data. Two accounts, always: everything one can see or do, try as the other and signed out.
4. **Dependencies:** audit, licence, is it needed at all, does the pinned version match the lock.
5. **Report** what you proved.

## Where our kind of app breaks

| Surface | Try |
|---|---|
| Secret links | Guess, reuse after revoke, leak through `Referer`, logs, page titles, previews by chat apps. Does opening a link change anything? It must not |
| Owner checks | Change every id in the URL, form and hidden field to another account's |
| Two at once | Same form twice, in parallel; a new version sent while the other person answers |
| Uploads | Wrong type with right name, huge pixel size, SVG or HTML inside an image, location data in photos, path in the filename |
| Exports | CSV cells starting with `= + - @` or tab; another account's rows |
| Outgoing requests | Redirects, private addresses, slow answers, huge answers, the total time across all tries |
| Limits | Sign-in, link opening, uploads, AI calls. Behind a proxy, whose address is counted? |
| Pages | CSP without `unsafe-inline`; `frame-ancestors`; private pages not cached |
| Backups and logs | Names, health details, tokens or whole request bodies |

## AI features
Text from a photo, client or web page is data. Assume it contains instructions. Check: the model cannot act, only suggest; its answer is validated against a fixed shape;
a person confirms before it becomes a record; it says when it cannot read something; nothing is sent before the person agreed; the key never reaches the browser or logs; spending has a hard stop.

## Findings
Each one: **severity, file:line, exact steps or request, what happened, who is hurt, direction of the fix.** Mark it *proved* (you did it) or *suspected* (you did not).
- **High:** another person's data or money, sign-in bypass, code running, or a health or money fact shown wrongly because of input. Blocks.
- **Medium:** needs an unlikely step, or limited damage. Fix before release.
- **Low:** hardening.

A known hole in a dependency: say if our code reaches it, how, and what limits it. "No fix exists" is not a reason to ignore it; remove, replace, isolate or limit, and record who accepted it and until when.
Do not report missing TLS or HSTS on localhost. Do not pad the list.

## Source
Reference files come from OpenAI's `security-best-practices` and `security-threat-model` skills, Apache 2.0 (`references/LICENSE.txt`), unchanged, taken from the davila7/claude-code-templates collection.
