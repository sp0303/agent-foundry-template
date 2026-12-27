# App patterns

Names in `code` are guides: `python3 .claude/skills/modern-web/scripts/find.py <name>`.

## Shell
- **Phone:** bottom bar with 3 to 5 places, icon and word, the current one marked by more than colour. One main action, in the bar or floating
  above it, never covering content: reserve its height and `env(safe-area-inset-bottom)`.
- **Computer (from about 1024 px):** side navigation with the same places. Lists open detail beside them where that saves going back and forth.
- A page title, then the answer. Back goes to where the person came from. `navbar`, `stack-drill-down`, `directional-navigation-transitions`.

## Home
Not a table of contents. It answers "what needs me now?": the next thing, what is late, what changed, one main action. Everything else is a step away.
If nothing needs doing, say so and show what comes next.

## Lists
- A row: leading icon or initials, title, one line of detail, the figure on the right, status. Two lines, three at most. The row is the target.
- At most one action on a row. More goes into its menu or the detail page.
- Group by what people think in (today, this week; waiting, agreed). From about 20 rows: a filter or search, and "show more".
- Status is a word with a shape or icon. Same word everywhere.
`card`, `responsive-table`, `menu`, `sortable-table`

## Detail
The key figure or fact first, then state, then what can be done, then history. Facts as label and value, not sentences.
History grouped by day; the newest few open, the rest folded. `accordion`

## Figures and charts
- Show money and doses large, tabular, right aligned in columns. Say what the figure is next to it, not in a legend.
- A chart must answer a question faster than the number does. A bar split into agreed, extra and unbilled can. Ten slices cannot.
- Draw it as inline SVG from the server, with the numbers in text as well.

## Forms
- Ask only what is needed now; the rest folded or later. One column. Label above, hint below the label, error by the field and in a summary.
- Right keyboard and autofill: `inputmode`, `autocomplete`, `enterkeyhint`. Steppers for small counts. Offer recent values.
- Main button says the result ("Send to Sharma Foods"). It stays reachable with the keyboard open.
`forms`, `validate-input-after-interaction`, `form-fields-automatically-fit-contents`, `select-menu-interaction`

## Confirm and undo
Prefer doing it and offering undo. A dialog only for what cannot be undone, naming the thing and the result. `dialog`, `persistent-toast-notifications`

## Every screen has these states
First use · empty after use · loading if it can take over a second · partial · full · very full · error with what to do next · no permission · no script · printed, if people print it.
First use shows what will be here and the first step, ideally with a sample. It never shows an empty table.

## Pages for outsiders
Someone's client, relative or doctor opens it once, from a chat app, with no idea what the product is. Within five seconds: who sent this, what is it, what do you want from me, is it safe.
Sender's name leads; ours is small. No sign up. One question, plain buttons, and what happens after each.

## Motion
- `cross-document-transitions` for moving between pages; the thing tapped grows into its page.
- Pressed state at once, on every control. `animate-element-entry-exit` for menus and messages.
- Figures that change may count up once. Nothing loops.
