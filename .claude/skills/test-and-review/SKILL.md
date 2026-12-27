---
name: test-and-review
description: Use when reviewing a change before merge, deciding whether tests are good enough, or checking a claim that something works. Covers trying to break the change, proving that tests can fail, walking the app in a browser, scoring screens, and writing findings a developer can act on.
---

# Test and review

A green test run says the tests agree with the code. Your question is a different one: **what will a real person see go wrong?**

## Order

1. **Read the contract, not the code**, and write down five ways it could be wrong. Then read the diff.
2. **Run the whole suite yourself**, in parts at the same time if it is slow. Never use someone else's number.
3. **Walk the story in a browser** as the user, with real-looking data, on a phone width. Then without JavaScript.
4. **Attack** (table below) and keep every script you wrote so the fix can be checked the same way.
5. **Prove the tests:** break the code on purpose in a scratch copy, one line at a time, in the 5 to 10 places that matter most. A break no test notices is a finding.
6. **Look at the screens:** run `product-ui/scripts/shoot.cjs`, open the images, score them with `product-ui/references/critique.md` before reading the designer's reasons. Under the pass mark is REQUEST CHANGES, like a failing test.
7. **Check that documents still tell the truth.**

## What found real bugs here

| Try | It found |
|---|---|
| Undo, then do again; answer after a new version; change an old item, not the newest | Money hidden, a wrong "already billed" warning |
| Compare what the screen says with what is stored, for hundreds of random cases | "Already on the list" for a strength nobody could read |
| The same fact written two ways (`BD` and `1-0-1`, `0-0-0`) | A false "dose changed", and a dose wiped |
| Ask what the acceptance check would let through | A bar that a bad result could pass |
| Slow and broken partner services, several in a row | A time limit that only counted the last try |
| Old data opened by new code, then restored | Silent loss on upgrade |
| Second account, second tab, double tap, back button | Repeated records |

**Random model test:** when there are rules about state (money, doses, approvals), write the rules again as a small simple model, run hundreds of random action sequences through both, compare after each step. Fix the seed in the report.

## Verdict

`APPROVE` or `REQUEST CHANGES`, first line. Then findings, worst first:

> **High · billing.py:142 ·** Undo the first of two billings. The second's ₹2,000 vanishes from the statement. Breaks acceptance 4. Steps: … Seen: … Expected: …

- Severity by harm: wrong health or money fact, lost data, someone misled = High.
- Say what you tried that **held**, and what you did **not** check.
- Taste is not a finding; a low score with a reason is.
- After a fix: rerun your own scripts, then look for what the fix broke next door.

## Before anyone says "done" or "fixed"
Name the command or picture that shows it, run it now, read the whole output, then say it with the result. "Should work", "tests passed earlier" and another agent's word are not evidence.
