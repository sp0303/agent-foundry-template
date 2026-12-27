# Finding a visual direction

A direction is a point of view that settles later arguments. Write it in half a page before drawing.

1. **One sentence** a person could repeat: "The calm page you hand the doctor." "The running total you can trust."
2. **Three words for how it should feel, and one it must not.** Then test every choice against them.
3. **The one memorable thing.** A layout idea, a figure, a timeline, a way of showing change. Spend the boldness there; keep the rest quiet.
4. **Type.** One family, two if they are clearly different. Choose for the job:
   - figures: tabular numerals, clear 1/7 and 6/8, a good `₹`;
   - Indian names and Hindi later: a Devanagari companion that sits well beside the Latin;
   - older readers: open shapes, generous x-height, no thin weights.
   Take open-licence fonts (SIL OFL) as files, subset to what is used, licence beside them. Say why this one and not the usual pick.
   Scale: 5 or 6 sizes in rem, a clear jump between text and title, tight leading for titles and 1.5 for text.
5. **Colour.** A neutral ramp with a slight tint, **one** brand colour that means "you can act here", and the few meanings the product needs
   (late, waiting, done). Write whole ramps, light and dark together. The brand colour is not used for decoration.
6. **Shape and depth.** Two or three radii by role (control, surface, pill). Depth only for what floats: menu, dialog, sticky bar.
7. **Space.** One scale. More space between groups than inside them; a reader should see the groups with the text blurred.
8. **Icons.** One set, one stroke weight, always with a word beside them unless universally known. Lucide (ISC licence) as a local sprite is a safe default.
9. **Pictures.** Small drawings or real shapes from the subject. Never stock photos, never invented people presented as real.
10. **Motion.** Answers an action: pressed, opened, added, moved. 120 to 250 ms. Nothing plays by itself.

**Three directions must differ in at least three of:** main layout, type family, density, colour strategy, the memorable thing.
If two could swap colours and look the same, one of them is not a direction.

**Check for sameness.** Cover the name. Could this be any other health app or billing tool? If yes, go back to step 3.
Read "calibration" in `frontend-design` for looks that machines fall into.

## Mockups

- Plain HTML and CSS in `design/directions/<a|b|c>/`, real words and real amounts, made-up people marked as such.
- Phone first, then a proper computer layout. Light and dark for the recommended one.
- Fonts and icons as local files, so the picture is what will be built.
- Deliver a sheet of images per direction, with three lines: the idea, its strength, its risk.
