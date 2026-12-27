# Build order for the "Day chart" look

Each slice is one run and one pull request. Run all tests after each. Copy markup from `screens/src/_macros.html` and the page of the same name; do not invent classes.

## Never change (tests or `app.js` use them)
- Ids and hooks: `f-…`, `h-…`, `e-…`, `main`, `share`, `wa`, `summary-text`, `code`, `temp`, `count`, `said`, `medicines`, `answers`, `follow-ups`, `next`, `photo`; every `data-…`, field name and hidden `base`, `seen`, `form_key`.
- Exact markup: `<ul class="changes">` with plain `<li>`; inside, the words stay in the order verb, medicine and values, date and reason. `<textarea id="wa"`. `<div data-dose` with its closing `</details>` after "Other". `<details class="more">` and `<details class="more" open>`. `<details class="repeat" data-row open>`. `repeat med-choice asked`, `asking`, `class="caution"`. `<a class="quiet" href="…/slip">Read this slip</a>`: add no icon inside.
- With photo reading off, no page may contain the word "slip" except as `class="slip…"` at the START of a class list. So write `class="slip block"`, never `class="block slip"`, and no "slip" in icon names or comments.
- One `<h1>` a page. No `style=`, `<style>` or inline script. No words in templates: all through `t()`. No `url(/…)` in CSS. `static/tokens.css` must equal `design/tokens.css` byte for byte: **that test fails until slice 1 is done.**

## Slices
|#|What|Files|Tests to watch|
|---|---|---|---|
|1|Copy `tokens.css`, `app.css`, `icons.svg`, `fonts/`, licences to `static/`. Base: name bar, back link moved into `main`, `has-back`, bar with icons. All pages change at once and must still work|`static/*`, `base`|`test_pages`, `test_security` (links, headers)|
|2|Macros: `icon`, `row` with tile, `strip`, `stepper`, `dose_fields`, `cal`, `was_now`, `field-error` icon. Fractions and "Dose not recorded" in `fmt.py`|`macros`, `fmt.py`, `text/en.py`|`test_pure`, `test_qa` 448-454, `test_medicines`|
|3|Medicines: one list, key, changed since|`medicines`, `medicine`, `medicine_form`, `medicine_action`, `medicines.py`|`test_medicines`, `test_qa`, `test_slip_screen`|
|4|Home data only, no look: see below. New tests first|`home.py`|new `test_home`|
|5|Home look|`home`|`test_home`, `test_follow_ups`, `test_start`|
|6|Brief and A4 print|`brief`|`test_brief`, `test_slip_screen` 806|
|7|Wrap-up and visits|`wrapup`, `visit`, `visit_head`, `visit_done`, `visits`, `visit_form`|`test_wrapup`, `test_qa`, `test_qa2`|
|8|Photo check|`slip`, `slip_photo`, `slip_read`, `slip_discard`, `slip_gone`|`test_slip_screen`|
|9|Files, person, questions, reports, follow-ups, doctors, family, account, delete pages|as in `spec.md` 12|`test_family`, `test_reports`, `test_follow_ups`|
|10|Landing, sign up, log in, join, first visit steps, privacy|as in `spec.md` 12|`test_accounts`, `test_start`, `test_security`|

## The server must newly supply
- **Home:** chosen person (`/?person=ID`, only from this family, remembered in the session); for every other person: overdue follow-ups, wrap-up waiting, visit today or tomorrow, and counts; for the chosen person: current medicines with `dose_cells`, the changes the next brief would list (`brief.build_brief` already has the rule), shown and hidden medicines, last completed visit.
- **Medicines page:** the same changes with old and new strength (`frm`, `to` in `brief.timeline`).
- **Fractions:** 0.25 ¼, 0.5 ½, 0.75 ¾, with a whole number before them (1½). For reading only: form boxes, saved values and the WhatsApp text keep decimals unless the sponsor says otherwise.

Tests `test_home` must have: 0, 8, 10, 11, 15 and 25 medicines with the right "Show n more"; 9 changed medicines, all shown; a missing dose says "Dose not recorded" and never "no dose"; 2 and 5 people with overdue items, each named; another family's person refused.

## Known smaller faults
- Wrap-up: the photo title and slip link are 27px high; put them in 48px `row`s.
- Landing, `cal-s` lists and `progress` are styled but no page shows them yet: look at them in slices 7 and 10.
- At 200% text the wrap-up is long but complete.
- Slip mockup shows an empty photo box; test with a real, tall photo.
