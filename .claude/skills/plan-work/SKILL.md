---
name: plan-work
description: Use when turning an approved idea or change into a plan - choosing the stack, recording decisions, defining data and rules, and writing task contracts a developer can build without guessing. Also for judging whether a finished change fits the plan.
---

# Plan the work

## Order
1. **Restate the job** in one sentence and the one number or fact the product must never get wrong. Design around that.
2. **Read what exists.** Reuse before adding. Then choose the plainest stack that does the job for the next year and for who will run it.
3. **Rules before tables.** Write states and what moves between them as a table: from, event, to, who may, what is recorded. Hunt the awkward rows: undo, late answer, wrong person, two at once, change after agreement, deleted, revoked.
4. **Data:** facts that happened are added, not overwritten. Say what is unique, what is private, how long it is kept, how it is exported and restored.
5. **Cut into slices** that each show something working to a person, riskiest first. A slice is one sitting to review. Say what may run side by side (no shared files).
6. **Pre-mortem:** it is six months on and this failed. Write the five likeliest reasons; each becomes a rule, a test or an accepted risk.

## Decision record (one page, `docs/decisions/`)
Situation · the 2 or 3 real options with what each costs · choice · what gets worse because of it · what would make us change our mind.
Look up current versions, limits and prices; do not write them from memory.

## Task contract
`task_id`, title, objective, context to read, `allowed_paths`, `interfaces_frozen`, acceptance, definition of done, branch, budget, assignee, who to ask.

- **Acceptance is Given/When/Then with real values**, including the failure cases. Test it: could a lazy or wrong build pass? Then it is too loose.
- Give exact words for messages about money, health or consent.
- With screens: link the approved mockup, list states, and put the `product-ui` pass mark in the definition of done.
- List the edge cases you already know. A developer finding them later costs ten times more.
- For AI: what it may only suggest, what happens when it is wrong, slow, off or over budget, and how accuracy is measured on real examples before it is turned on.

## Judging a finished change
Does it keep the rules table true? Does it add something the next slice must fight? Are documents and decisions still right? Findings about lines of code belong to QA.
