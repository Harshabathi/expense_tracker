# Production checklist

Use this during implementation (step 4) and validation (step 5). Not every item applies to every task. Skip what's irrelevant, but deliberately rather than by omission.

## Contents
1. UI states
2. Forms
3. Responsiveness
4. Accessibility
5. Performance
6. Security
7. Validation commands by stack
8. Reporting verification honestly

## 1. UI states

For every view that loads, submits or depends on data:

- **Loading:** a skeleton or spinner sized like the content, to avoid layout shift. Avoid flashing it for very fast responses.
- **Empty:** explain why it's empty and give the next action ("No expenses yet. Add your first one"). An empty table is not an empty state.
- **Error:** a human-readable message, a retry where it makes sense, and no raw stack traces. Keep the user's input.
- **Success:** confirm the action (toast, flash, inline message, or redirect to the result).
- **Disabled and pending:** disable submit while a request is in flight to stop double submissions, and show progress.
- **Partial and long content:** long names, big numbers, many items, missing optional fields. Truncate with a tooltip or wrap deliberately, and paginate or virtualize long lists.
- **Interactive states:** hover, active, focus-visible, selected and disabled for every control.
- **Permissions and auth:** what a signed-out user or a user without access sees.

## 2. Forms

- Every input has a visible `<label>` connected by `for`/`id`. A placeholder is not a label.
- Use the right input types and attributes (`type="email"`, `inputmode="decimal"`, `autocomplete="email"`, `autocomplete="current-password"`, `required`, `min`, `step`).
- Validate on the server always, and on the client for speed. Use the project's validation library if it has one.
- Show errors next to the field (`aria-describedby`, `aria-invalid="true"`) plus a summary on submit for long forms. Move focus to the first error.
- Keep the user's input after a failed submit, except passwords.
- Group related fields, and only make fields required when they really are.

## 3. Responsiveness

- Test at about 375px, 768px and 1280px or wider. No horizontal scroll at 320px.
- Follow the project's existing breakpoints and direction (mobile-first `min-width` or desktop-first `max-width`).
- Use flexible layouts (flex or grid with `minmax`, `clamp()` for fluid type), not fixed widths.
- Touch targets should be about 44×44px. Don't rely on hover alone for important information or actions on touch devices.
- Tables on mobile: scroll inside their container, or reflow into stacked cards.
- Images: set `width`/`height` or `aspect-ratio`, use `max-width: 100%`, and provide responsive sources where the framework supports them.

## 4. Accessibility

- Use semantic elements first: `button` for actions, `a` for navigation, `nav`, `main`, `header`, `footer`, `section`, headings in order, `table` for tabular data. Never use `div onclick`.
- Everything works from the keyboard in a logical tab order. There's a visible `:focus-visible` style; never remove an outline without replacing it.
- Dialogs: move focus in when they open, trap it while open, close on Escape, and return focus to the trigger on close. Use `role="dialog"`, `aria-modal`, and an accessible name. Prefer the native `<dialog>` or the project's dialog primitive.
- Menus, tabs, comboboxes: use an accessible primitive (Radix, Headless UI, the native element) or follow the WAI-ARIA pattern exactly. Half-built ARIA is worse than none.
- Icon-only buttons need `aria-label`. Decorative icons and images get `aria-hidden` or `alt=""`; informative images get real alt text.
- Dynamic updates (toasts, async results, errors) use a live region (`role="status"` or `aria-live="polite"`).
- Meet the color contrast rules in design-quality.md, and respect `prefers-reduced-motion`.
- Set `lang` on `<html>` and give each page a unique `<title>`.

## 5. Performance

- Follow the framework's own patterns first: server components and loaders in Next, Remix and SvelteKit; `defer` scripts in server-rendered apps.
- Avoid unnecessary re-renders: keep state local, use stable callbacks and memoization only where profiling or obvious cost justifies it, and don't create objects inline in props of memoized children.
- Code-split heavy routes and components (charts, editors, maps) with lazy loading.
- Debounce search and filter inputs that trigger requests. Cancel stale requests.
- Optimize images: modern formats, correct size, `loading="lazy"` below the fold. Use the framework's image component if there is one.
- Don't add a dependency for something the platform or the project already does (dates, deep clone, icons). Check bundle cost before adding one.
- Avoid layout shift: reserve space for async content, fonts (`font-display: swap`) and images.

## 6. Security

- Never render untrusted HTML without sanitizing it (DOMPurify or the framework's sanitizer). Prefer text rendering.
- Don't build URLs or `href`s from user input without validating them. Block `javascript:` URLs.
- No secrets in client code or public env vars. API keys that need protecting belong on the server.
- Follow the project's auth pattern. Don't put tokens in `localStorage` if the project uses httpOnly cookies.
- State-changing actions use `POST`, `PUT`, `PATCH` or `DELETE`, never `GET`, and use the project's CSRF protection where there is one.
- Confirm destructive actions, or offer undo.
- Open external links with `rel="noopener noreferrer"` when using `target="_blank"`.

## 7. Validation commands by stack

Prefer the project's own scripts (`npm run lint`, `typecheck`, `test`, `build`, or a Makefile). Common fallbacks:

| Stack | Type check | Lint | Test | Build or run |
|---|---|---|---|---|
| React/Next (TS) | `npx tsc --noEmit` | `npx eslint .` / `npx biome check` | `npx vitest run` / `npx jest` | `npm run build` / `npx next build` |
| Vue/Nuxt | `npx vue-tsc --noEmit` | `npx eslint .` | `npx vitest run` | `npm run build` |
| SvelteKit | `npx svelte-check` | `npx eslint .` | `npx vitest run` | `npm run build` |
| Angular | `npx ng build` | `npx ng lint` | `npx ng test --watch=false` | `npx ng build` |
| Flask/Django (templates) | — | `ruff`/`flake8` if configured | `pytest` | run the dev server and request the changed routes |
| Plain HTML/CSS/JS | — | — | — | open the page; check the console for errors |

E2E and visual tests: if the project has Playwright or Cypress, run the specs that cover your change. If you can render pages, take screenshots at mobile and desktop widths and look at them.

Fix errors you introduced. For errors that already existed, mention them and don't fix unrelated ones unless asked.

## 8. Reporting verification honestly

Say exactly what ran and what didn't:

- "`tsc` and `eslint` pass; `vitest` 42/42."
- "Started the dev server and loaded /expenses (200). Didn't check in a browser, so the responsive layout is unverified."
- "No test suite exists; I verified the POST flow with the Flask test client."

Don't write "fully tested" or "works perfectly" unless you actually checked.
