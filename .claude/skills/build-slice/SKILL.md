---
name: build-slice
description: Use when building one task contract - turning an approved contract and design into working, tested code on its own branch. Covers reading first, a thin first path, tests that can fail, building screens that match the approved look, and handing over with evidence.
---

# Build one slice

1. **Read** the contract, the design, and the code next to what you will change. Copy how this project already does things.
2. **Say your plan in five lines.** Anything unclear about behaviour: stop and ask with `BRIDGE_QUESTION:`. Unclear about code style: choose, and note it.
3. **Thin path first:** the smallest version that goes from the screen to storage and back. Run it. Then widen.
4. **Test first for rules** (money, doses, dates, permission, state). See it fail for the right reason, then make it pass.
5. **A bug:** use `systematic-debugging`. Reproduce it in a test before touching the code. Then look for the same mistake elsewhere.
6. **A screen:** follow *Screens* below.
7. **Hand over** with evidence.

## Screens
- The approved mockup is the contract for the look. Use its tokens, type, icons and spacing; do not improvise a simpler version. If it cannot be built, say so before building something else.
- Look up each part with `modern-web`, and use shared templates or macros for a component that appears twice.
- Build every state in the contract: first use, empty, long, error, no script.
- Take screenshots with `product-ui/scripts/shoot.cjs`, **open them beside the mockup**, and fix what differs. Hand them over.
- Server renders the page; script only improves it. No inline script or style, nothing from another host.

## Code
- Small functions with plain names. No layer, option or library that this slice does not need.
- Check input at the edge once, keep types strict inside. Money as whole paise, times stored in UTC.
- Anything that can be sent twice will be: make the second time harmless.
- Changing stored data: a numbered migration, tested on a copy of old data, with a backup first.
- Comments say why, never what. Remove what you replaced.
- Never weaken, skip or delete a test to get green.

## Hand over
What changed and why · commands run with their results · screenshots · assumptions · what you did **not** do or are unsure of. Read your own diff as a stranger first: only `allowed_paths`, no secrets, no leftovers.
