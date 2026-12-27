---
name: product-ui
description: Use when designing, redesigning, building or judging the screens of an app people use every day - home, lists, detail pages, forms, dashboards, client-facing pages. Covers finding a visual direction, tokens, type, colour, icons, layout for phone and computer, components, states and motion, plus a screenshot tool and a scored review a screen must pass before anyone calls it done.
---

# Product UI

"It works, fits a phone and passes contrast" is the floor. This skill is about the rest: a screen
that looks made for this product, is quick to read, and feels like an app from this year.

Pair it with `frontend-design` (taste, and what looks machine-made) and `modern-web` (how to build each part).

## The one rule

**Nobody designs or approves a screen they have not looked at.** Take the screenshot, open the image,
say what is wrong with it, fix it, look again. Reading CSS is not looking.

```bash
node .claude/skills/product-ui/scripts/shoot.cjs --out <dir> <url or file> [more...]
```

It saves each page on a phone, tablet and computer, in light and dark, makes one sheet per page to compare,
and measures sideways scroll, small tap targets, tiny text, console errors and how many type sizes, corner
radii and text colours are in use. `--help` shows the options, including signing in.

## Order of work

1. **The job.** For each main screen write one line: who, holding what device, needs to know or do what,
   in how many seconds. The answer to that line is the biggest thing on the screen.
2. **Look outside.** Find three good current products that do a similar *job*, in any industry. Note what each does
   well, in words. Learn the idea; never copy a layout, asset or brand.
3. **Two or three directions**, really different in layout, type and mood, not three colours of one page.
   Build each as a real HTML mockup of the **same two screens with real content** (the busiest and the one outsiders see).
   See `references/direction.md`.
4. **Look and score** each with `references/critique.md`. Throw away what scores low. Recommend one, say why.
5. **The human picks.** No screen of the app is rebuilt before that. Show images, not a specification.
6. **System from the winner:** tokens, components with every state, then the remaining screens. See `references/app-patterns.md`.
7. **Build, look, score again**, on the running app with a full, an empty and an ugly data set (long names, ₹1,23,45,678, 40 rows).

## What we got wrong once

The first versions of our two apps passed every check and the sponsor called them "early 2000s". They were right. Why:

| What was there | What it says to a person | Do instead |
|---|---|---|
| System font everywhere, bold as the only contrast | Nobody chose this | One self-hosted family with character, a real scale, weights that mean something |
| Underlined blue links as titles of list rows | A web page from 2003 | The whole row or card is the target; title in ink; chevron or icon if it leads somewhere |
| Four full-width outlined buttons in a stack | Everything matters, so nothing does | One main action. The rest in a menu, on the row, or as quiet text buttons |
| Flat white squares on a tinted page | A form printout | Surfaces with purpose: group by space first, then tone, then a line; elevation only for things that float |
| Torn paper edges, rubber stamps, highlighter | A costume | Carry the idea in layout, type and words, not in fake materials |
| No icon, face, picture, chart or shape anywhere | Unfinished | Icons for things people scan for, initials or photos for people, a small drawing or chart where it answers faster than words |
| Phone layout stretched across a computer | An afterthought | Lay it out again: side navigation, list beside detail, a summary that stays in view |
| A history of 17 lines, each with the same full timestamp | A log file | Group by day, show relative time, fold what is old |
| Every page arrives with a white flash | Old web | View transitions, instant pressed states, skeletons shaped like the content |

## Floors that never move

- WCAG 2.2 AA: text 4.5:1, large text and control edges 3:1, visible focus, whole flow by keyboard, works at 200% text and 320 px.
- Tap targets 44 px on touch screens, with space between them. The main phone action sits where a thumb reaches.
- Meaning never by colour alone. Reduced motion respected. Works without JavaScript.
- Honest words: a button says what will happen, and the message after it uses the same word.
- Numbers, doses, names and money are never cut off with an ellipsis.
- Budget for a first visit on a slow phone: under 200 KB in total, at most 2 font files, subset, with `₹` and Devanagari checked.

`python3 .claude/skills/product-ui/scripts/contrast.py '#17211D' '#FFFFFF'` gives a ratio.
