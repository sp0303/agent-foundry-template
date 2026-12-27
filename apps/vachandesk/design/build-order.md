# Build order

## Before you start

Copy `design/tokens.css`, `design/app.css`, `design/icons.svg`, and `design/fonts/` unchanged into `app/static/`. No inline styles or scripts anywhere (CSP and tests).

Exact hooks and texts that `app.js` and `tests/` depend on:
- CSP and inline code (`tests/test_pages.py::test_no_inline_script_or_style_anywhere`): no `<style`, no `style=`, no `on*=`, no inline `<script>` without `src=`, no external `http(s)://` except `wa.me` or `localhost:8000`.
- Template text rules (`tests/test_pages.py::test_no_literal_words_in_templates`): no literal ASCII words outside Jinja tags, and none inside `placeholder`, `aria-label`, `title`, or `alt`. Every `t('...')` key must exist in `app/text/en.py` (`test_every_text_key_in_templates_exists`). Brand name only in `brand.py` (`test_name_only_in_brand`).
- Design tokens (`tests/test_pages.py::test_stylesheet_tokens_match_the_design`): `app/static/tokens.css` after `*/` must match `design/tokens.css`.
- Stamp div (`_macros.html`, `tests/test_set_aside.py::test_the_wrong_person_button_stops_at_a_set_aside_answer`, `tests/test_noted.py::test_marked_everywhere_and_never_stamped`): `.stamp` stays a `div` with `aria-hidden="true">{{ t('stamp.' ~ kind) }}</div>` so `aria-hidden="true">PAKKA</div>` and `"SET ASIDE"` match.
- Forms and disclosures:
  - `tests/test_pages.py::test_k11_fast_path_fields`: regex `<form method="post" class="extra-form".*?</form>` must leave only `["project", "title", "price"]` outside `<fieldset>`/`<details>`/hidden inputs, with no `required` inside collapsed blocks.
  - `tests/test_set_aside.py::test_w9_refusals_change_nothing`: regex `<details class="confirm" open>` when set-aside reason validation fails.
  - `tests/test_set_aside.py::test_once_answered_the_notice_is_quiet_and_past`: `"banner--wait"` must not appear once an item with an earlier set-aside is answered.
  - `tests/test_set_aside.py::test_the_set_aside_page_labels_its_totals_as_sent`: `"As it was sent Total before ₹50,000 This extra + ₹4,000 New total ₹54,000"`.
- Exact texts checked across pages:
  - `tests/test_tally.py::test_k1_same_total_everywhere`: `"Now ₹56,500"`, `"₹6,500 approved, not billed yet"`, `"True total ₹56,500"`, `"+ Approved extras (2) + ₹6,500"`, `"Total ₹56,500"`, `"Total so far ₹56,500"`, `"New total if you say yes ₹57,500"`.
  - `tests/test_tally.py::test_k5_no_charge`, `test_k6_delivery_for_both`, `test_billed_and_undo`: `"No charge"`, `"Usually ₹3,000"`, `"Total stays ₹54,000"`, `"Goodwill given away: ₹3,000"`, `"₹3,000 in work you didn't charge for"`, `"No charge (value ₹3,000)"`, `"Delivery moves from 12 July to 15 July."`, `"Delivery 15 July (was 10 July)"`, `"Marked as billed."`, `"All billed. Nice."`.
  - `tests/test_noted.py::test_marked_everywhere_and_never_stamped`, `test_line_on_another_client_page`: `"Noted by you, not confirmed by the client"`, `"Noted by Kite Studio, not confirmed by link"`, `"₹2,000 agreed, not billed yet"`, `"Includes ₹2,000 noted by Kite Studio, not confirmed by link."`.
  - `tests/test_questions.py::test_ask_answer_approve`, `test_reply_cannot_change_or_follow_closing`: `"Questions to answer"`, `"1 question"`, `"You asked"`, `"Waiting for a reply"`, `"Kite Studio replied"`, `"Closed without a reply."`.
  - `tests/test_expiry.py::test_last_second_is_a_yes`, `test_midnight_is_too_late`: `"Needs your yes by 30 June"`, `"Expires today"`, `"This one has expired."`, `"It was open until 30 June 2026."`, `"Recently closed"`, `"Expired"`.
  - `tests/test_pages.py::test_nudge`, `test_nudge_without_a_phone_uses_the_send_sheet`: `data-nudge="/items/{id}/nudged"`, `"Nudged today"`, `href="/items/{id}/share?m=nudge"`.
- `ref/app.js` hooks (keep no icons inside submit, nudge, or copy buttons because JS replaces `textContent`):
  - `[autofocus]`, `body[data-sending]`, `button[data-label]`, `[data-copy]`, `[data-copy-text]`, `data-copied`, `[data-select]`, `[data-print]`, `[data-show]`, `data-hide-text`, `a[data-nudge]`, `data-csrf`, `data-nudged`, `[data-preview]`, `.preview[data-text]`, `#f-project option[data-total]`, `#f-no_charge`.
- Money must never wrap or be cut (`tests/test_recheck.py` and `tests/test_review_pages.py` read `app.css` with regexes). The new `app.css` keeps `white-space: nowrap` on `.money .figure .figures b .price b .headline b .tally dd .sheet .num` and `overflow-wrap: anywhere` on `.sheet`. Do not rename these classes. `<dd class="long">` stays on Project and Statement.
- `tests/test_billed_once.py` reads `class="headline"><b...>₹...<` on Home and "Not billed yet: ₹..." on Project. The `<b>` must come straight after `class="headline">`.
- `tests/test_sec_growth.py` needs `href="/?show=waiting#waiting"`, `href="/?show=owed#unbilled"`, "Show all N" and the ids `waiting` and `unbilled`, with rows still clipped.
- "Waiting for a yes" (capital W) must not appear on Home when nothing waits. An expired client page must not contain the word "Total".
- `id="recovery-code">`, `name="shown"`, `name="csrf"` and `<option value="N" ... selected>` keep their exact form.
- Keep `.new-extra` and `.new-extra--wide` class hooks in `owner.html`.
- Server block-height helper `step(paise)` returning `step-0`..`step-5`: 0 or free -> 0; under Rs 20,000 -> 1; under 1,00,000 -> 2; under 5,00,000 -> 3; under 25,00,000 -> 4; else 5.

## Rules for every slice

- Run the full test suite at the end. Only a test named here as an expected failure may fail.
- After slice 1 the pages not yet rebuilt look broken. That is expected. Do not release until slice 7 is done.
- If a word in a mockup differs from `app/text/en.py`, the existing words win, unless the key is listed as new here or the words are in `spec.md`. Key names below are suggestions.
- Match `screens/pictures/` at 360 and 1280, and check dark, before handing over.

## Slice 1: Base, assets, and shared macros
- Goal: Copy static assets and rebuild `base.html`, `owner.html`, and `_macros.html` with icon macro and single menu list.
- Files: `app/static/tokens.css`, `app/static/app.css`, `app/static/icons.svg`, `app/static/fonts/`, `app/templates/base.html`, `app/templates/owner.html`, `app/templates/_macros.html`, `app/views.py` and `app/__init__.py` (add the `step` Jinja helper), `app/text/en.py`.
- Mockups: `home.html` (header/menu shell).
- New text keys: none required beyond existing `nav.*`, `action.*`, `status.*`, `stamp.*`.
- Tests: `test_pages.py::test_stylesheet_tokens_match_the_design` (fails until `tokens.css` is copied), `test_no_inline_script_or_style_anywhere`, `test_no_literal_words_in_templates`, `test_every_text_key_in_templates_exists`.
- Done when: Assets are copied, icon macro renders `<svg class="i" aria-hidden="true"><use href="..."/></svg>`, single `.menu` works at all widths with `.new-extra`/`.new-extra--wide`, `.stamp` stays a `div`, and slice 1 tests pass.

## Slice 2: Forms and account pages
- Goal: Update shared form partials and all account/auth templates to match the new form layout.
- Files: `app/templates/_business.html`, `_project_select.html`, `_price.html`, `_more.html`, `signup.html`, `login.html`, `recover.html`, `code.html`, `setup.html`, `password.html`, `delete.html`, `client_form.html`, `project_form.html`.
- Mockups: `signup.html` (nearest for all auth/account/simple forms), `extra-new.html` (for partials).
- New text keys: none required. Keep `action.show`/`action.hide` text on password toggle button (no icon inside).
- Tests: `test_pages.py::test_login_redirect_for_every_private_route`, `test_csrf_on_every_post_route`, `test_project_lock_after_a_yes`, `test_phone`, `test_client_field_errors`, `test_url_prefix`.
- Done when: All 13 templates render cleanly with `field`/`hint`/`check`/`summary`/`back` classes and tests pass.

## Slice 3: Extra pages and send sheet
- Goal: Rebuild extra creation, editing, noted entry, item detail split layout, and send sheet.
- Files: `app/templates/extra_new.html`, `extra_edit.html`, `noted_new.html`, `item.html`, `share.html`, `app/text/en.py`.
- Mockups: `extra-new.html`, `extra-question.html`, `extra-waiting.html`, `extra-yes.html`, `extra-set-aside.html`, `share.html`.
- New text keys: `tally.new_owner`: `"New total if they say yes"` (optional; keep `"New total if you say yes"` on client page).
- Tests: `test_pages.py::test_k11_fast_path_fields`, `test_fast_path_new_client_and_project_in_one_go`, `test_draft_without_price`, `test_form_key_stops_double_submits`, `test_messages_by_kind`; `test_questions.py::test_ask_answer_approve`, `test_reply_cannot_change_or_follow_closing`; `test_set_aside.py::test_w9_refusals_change_nothing`, `test_the_wrong_person_button_stops_at_a_set_aside_answer`, `test_the_set_aside_page_labels_its_totals_as_sent`; `test_noted.py::test_noted_form_errors`.
- Done when: All 5 templates match the mockups, `.extra-form` fast-path regex passes, copy/submit buttons have no icons inside, and tests pass.

## Slice 4: Client page
- Goal: Rebuild the client-facing offer paper page and missing/gone page.
- Files: `app/templates/client.html`, `client_failed.html`, `client_missing.html`, `app/text/en.py`.
- Mockups: `client-open.html`, `client-question.html`, `client-yes.html`, `client-no.html`, `client-expired.html`, `client-replaced.html`.
- New text keys: none required (existing `client.*`, `tally.*`, `thread.*`, `stamp.*` cover all mockup words).
- Tests: `test_tally.py::test_k1_same_total_everywhere`, `test_k5_no_charge`, `test_k6_delivery_for_both`, `test_no_delivery_date_omits_the_row`; `test_expiry.py::test_last_second_is_a_yes`, `test_midnight_is_too_late`; `test_set_aside.py::test_w3_the_client_is_told_on_the_next_versions`, `test_w4_every_old_link_says_why_and_takes_nothing`, `test_once_answered_the_notice_is_quiet_and_past`; `test_noted.py::test_line_on_another_client_page`.
- Done when: Both templates use `.paper`/`.from`/`.monogram`/`.offer`/`.tally`/`.result`/`.others`/`.other`/`.stamp` and all client-page tests pass.

## Slice 5: Project and statement
- Goal: Rebuild `project.html` with the side-by-side tower layout and `statement.html` with the printable sheet.
- Files: `app/templates/project.html`, `statement.html`, `app/text/en.py`.
- Mockups: `project.html`, `statement.html`.
- New text keys: `project.counts_from`: `"True total counts from here down"`; `project.not_in_total`: `"Not in the total"`; `block.added_on`: `"Added {date}"`; `project.no_on`: `"no on {date}"`.
- Tests: `test_tally.py::test_k1_same_total_everywhere`, `test_k5_no_charge`, `test_k6_delivery_for_both`; `test_noted.py::test_marked_everywhere_and_never_stamped`, `test_waiting_counts_once_and_yes_counts_once`, `test_client_no_stops_counting`; `test_set_aside.py::test_w1_it_leaves_every_figure`, `test_w5_the_statement_lists_it_until_a_later_answer_stands`, `test_w6_billed_money_stays_in_sight_until_undone`, `test_w8_the_scope_unlocks_and_can_be_confirmed_again`.
- Done when: Project tower groups/folds extras with `step-*` classes, statement renders cleanly for screen and print, and tests pass.

## Slice 6a: Home data, no change to the page
- Goal: In `app/home.py`, build the list of jobs from the clipped rows: order of jobs, order in a tower, folds with count and sum (spec 3.4), and the quiet list.
- Files: a new test file. No templates.
- New tests to write: each pair of neighbours in the job order; ties; 2 of a kind do not fold and 3 do; a fold's sum; a question counts as waiting; a set-aside extra is in no tower; `step()` at 0, 19,999.99, 20,000, 99,999.99, 1,00,000, 5,00,000 and 25,00,000, and never going down as the amount goes up.
- Done when: the new tests pass and the rest of the suite is unchanged.

## Slice 6b: Home page
- Goal: Show the jobs from 6a as towers, with preserved `clip()` / "Show all N" links.
- Files: `app/templates/home.html`, `app/text/en.py`.
- Mockups: `home.html`, `home-empty.html`, `home-many.html` (stress).
- New text keys: `home.across_gst.one` / `.other` (or reuse `gst.{mode}`); `home.waiting_count.one`: `"{count} waiting for a yes"` / `.other`; `home.expiring_soon`: `"Expires today or tomorrow"`; `home.expires_tomorrow`: `"expires tomorrow"`; `home.more_if_yes`: `"{amount} more if they say yes"`; `home.nothing_to_do`: `"Nothing to do on these"`; `home.declined_on`: `"Declined on {date}"`; `block.asked`: `"Asked you a question"`; `block.said_yes_on`: `"Said yes on {date}"`; `block.billed_group.one` / `.other`: `"{count} billed extras"`; `block.more_waiting`: `"{count} more waiting"`; `block.more_to_bill`: `"{count} more to bill"`; `home.example_head`: `"How it stacks up"`; `home.example_wait`: `"Not counted yet"`; `home.example_yes`: `"Ready to bill"`.
- Tests: `test_pages.py::test_nudge`, `test_nudge_without_a_phone_uses_the_send_sheet`; `test_tally.py::test_k1_same_total_everywhere`, `test_k5_no_charge`, `test_billed_and_undo`; `test_questions.py::test_ask_answer_approve`; `test_expiry.py::test_midnight_is_too_late`; `test_noted.py::test_marked_everywhere_and_never_stamped`; `test_set_aside.py::test_w6_billed_money_stays_in_sight_until_undone`, `test_w7_a_no_on_a_noted_extra`.
- Done when: Jobs order by question (oldest first), expiring today/tomorrow, resend, to bill (largest first), waiting (soonest first); others go under "Nothing to do on these"; towers fold >2 of a kind (billed all in one, others keep first out); `clip()` and "Show all N" stay under the jobs; nudge/mark-billed buttons have no icons inside.

## Slice 7: Clients, settings, landing, and the rest
- Goal: Rebuild the remaining owner and public pages.
- Files: `app/templates/clients.html`, `client_view.html`, `settings.html`, `landing.html`, `privacy.html`, `goodbye.html`, `error.html`, `app/text/en.py`.
- Mockups: `clients.html`, `client.html`, `settings.html`, `landing.html`.
- New text keys: `clients.count.one` / `.other`: `"{count} clients, {gst}"`; `settings.used_of`: `"{used} of {limit}"`; `landing.sample_now`: `"Now {now}. {unbilled} of it is not billed yet."`; `landing.sample_extra2`: `"Contact form"`.
- Tests: `test_pages.py::test_plan_limits`, `test_gst_change_reaches_only_untouched_projects`, `test_no_inline_script_or_style_anywhere`, `test_no_literal_words_in_templates`, `test_every_text_key_in_templates_exists`; `test_set_aside.py::test_w1_it_leaves_every_figure`.
- Done when: All 33 templates match the new design system and the full test suite passes.
