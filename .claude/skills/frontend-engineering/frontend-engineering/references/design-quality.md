# Design quality

The bar is "a thoughtful product team shipped this". Products such as Linear, Vercel, Stripe, Notion and Raycast are useful as a standard for care (tight type, disciplined spacing, quiet surfaces, clear hierarchy), not as templates. Never copy their branding or layouts.

When the project has a design language, the job is to extend it so new screens look native. Only design from scratch when there is nothing to extend.

## Contents
1. Start from the system
2. Hierarchy and layout
3. Typography
4. Color
5. Surfaces, borders, radius, shadow
6. Motion
7. Generic-AI patterns to avoid
8. Design-to-code (screenshots, mockups)
9. Self-review before handing back

## 1. Start from the system

- Use the existing tokens for color, type, spacing, radius and shadow. If a value is missing, add a token in the same place and style as the others; don't inline a one-off.
- Reuse existing components and their variants. A third button style for one screen is usually a mistake.
- With no system at all, define a small one first: about 5 neutrals, 1 accent, status colors, a 4px- or 8px-based spacing scale, 2–3 radii, at most 2 font families. Then build.

## 2. Hierarchy and layout

- Each screen should have one primary action and one focal point. Everything else steps down in size, weight or color.
- Spacing carries the grouping. Keep related items close and put more space between groups than inside them. Use the scale; avoid arbitrary 13px or 27px gaps.
- Align to a few strong edges. Ragged left edges and centered body text make a layout look amateur.
- Constrain reading width (about 60–75 characters for prose) and form width (about 400–560px). Full-width forms on desktop are hard to use.
- Dense data views (tables, lists) should be compact and scannable: right-align numbers, use tabular figures (`font-variant-numeric: tabular-nums`) and keep row heights consistent.
- Lay out mobile deliberately; don't just shrink the desktop version. Decide what stacks, what collapses, and what hides behind a disclosure.

## 3. Typography

- Use the type scale. Body text is usually 14–16px with a line height of about 1.5. Headings get tighter line height (1.1–1.3) and, at large sizes, slightly negative letter-spacing.
- Build hierarchy from weight and color as much as size. A 600-weight label in a muted color often beats making something bigger.
- Size headings to their role. A 64px hero heading belongs on a marketing page, not on a settings screen.
- Use real copy, or realistic placeholder copy, so line lengths and wrapping are honest. Lorem ipsum hides layout bugs.

## 4. Color

- Keep the accent for actions, selection and key data. If everything is accent-colored, nothing stands out.
- Neutrals do most of the work. Use slightly tinted neutrals that match the brand rather than pure grey.
- Status colors (success, warning, danger, info) each need a strong and a subtle version (text on a tinted background).
- Contrast: text at least 4.5:1 (3:1 for large text and UI boundaries). Check muted text especially.
- Never rely on color alone. Pair it with an icon, text or shape (for example an error icon plus a message, not just a red border).
- Dark mode, if the project supports it: use tokens and lift surfaces with lighter fills rather than shadows. Don't simply invert.

## 5. Surfaces, borders, radius, shadow

- Use few surface levels: page, card or panel, raised (popover or dialog). Each level differs by a subtle fill or border, not heavy shadows.
- 1px borders in a low-contrast neutral separate most things. Shadows belong mainly to floating layers: menus, dialogs, toasts.
- Keep radius consistent and nested correctly. The inner radius is roughly the outer radius minus the padding. Don't round everything to 24px.

## 6. Motion

- Motion should explain something: where an element came from, what changed, that an action registered. Use 150–250ms for UI transitions with ease-out on enter, and keep it shorter on exit.
- Animate `transform` and `opacity`, not layout properties.
- Respect `prefers-reduced-motion: reduce` by cutting or removing non-essential animation.
- No idle animation loops, entrance animations on every scroll, or parallax without a reason.

## 7. Generic-AI patterns to avoid

These make UI look auto-generated. Don't reach for them by default; use one only when it serves a real purpose:

- Purple-to-blue gradients, gradient text, gradient buttons.
- Glassmorphism (blur plus translucency) on ordinary cards.
- Every element inside its own heavily rounded, shadowed card. Cards nested in cards.
- Emoji as icons. A grid of three identical feature cards with icons on top.
- Huge centered hero text on screens that aren't marketing pages.
- Metric cards with made-up "+12.5%" deltas and decorative sparklines that mean nothing.
- Animations on everything, hover lifts on non-interactive elements.
- Default framework blue with no thought given to palette.
- Decorative blobs, grain and glows added to fill empty space.

Whitespace is fine. Empty space is better than decoration.

## 8. Design-to-code (screenshots, mockups)

- First inventory the design: layout grid, spacing rhythm, type sizes and weights, colors, components, states shown.
- Map each value to the nearest existing token. Only introduce new values when the design clearly needs them, and mention it.
- Match structure and proportion faithfully. Where the mockup conflicts with accessibility (low contrast, tiny tap targets) or the system, follow the system and flag the deviation.
- Fill in what static designs leave out: hover, focus, loading, empty and error states, and the mobile layout.
- If asked to match "exactly", compare side by side at the same width once it's built (a screenshot if you can render) and fix the differences.

## 9. Self-review before handing back

Look at the result (render it if you can) and ask:

- Is it obvious what this screen is for and what to do first?
- Does it look like the rest of the app?
- Are the spacing and alignment consistent? Any orphaned elements or uneven gaps?
- Does anything exist only for decoration?
- How does it hold up at 375px, with long names or numbers, and with zero items?
