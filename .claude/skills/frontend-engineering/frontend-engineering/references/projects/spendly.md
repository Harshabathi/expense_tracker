# Project profile: Spendly (expense tracker)

Repo: `github.com/Harshabathi/expense_tracker`. This profile was taken from the repo in December 2026. Re-read `CLAUDE.md` and the relevant `.claude/specs/*.md` before each task, because they are the live source and win over this file if they've changed.

## Stack

- **Server:** Flask 3.1 in a single `app.py` (no blueprints), on port **5001**.
- **Data:** SQLite through `database/db.py` only (parameterized `?` queries, `PRAGMA foreign_keys = ON` in `get_db()`). There's no ORM.
- **Templates:** Jinja2 in `templates/`. Every page extends `base.html` (blocks `title`, `head`, `content`, `scripts`).
- **CSS:** plain CSS in `static/css/`. `style.css` holds global tokens and shared components; page-specific CSS goes in its own file (for example `landing.css`), loaded through `{% block head %}`. No inline `<style>`.
- **JS:** vanilla only. There's no framework, no jQuery, no npm, no build step. Shared code goes in `static/js/main.js`; page scripts go in `{% block scripts %}` as an IIFE (see the video modal in `landing.html`).
- **Tests:** `pytest` and `pytest-flask` are in `requirements.txt`, but there is no `tests/` folder yet.
- **Packages:** no new pip packages without explicit approval. `requirements.txt` is fixed.

So the libraries in `references/libraries.md` (Tailwind, shadcn, React Hook Form, Zod, Framer Motion and so on) **do not apply here**. Build with semantic HTML, the existing CSS tokens and small vanilla scripts.

## Design language

The aesthetic is warm and editorial: paper backgrounds, ink text, deep green accent, serif display headings. Keep it; don't drift toward generic SaaS blue.

Tokens (`:root` in `style.css`). Always use these, never hard-coded hex:

- Text: `--ink`, `--ink-soft`, `--ink-muted`, `--ink-faint`
- Surfaces: `--paper` (page), `--paper-warm`, `--paper-card` (cards)
- Accent: `--accent` (#1a472a green), `--accent-light`; secondary `--accent-2` (amber), `--accent-2-light`
- Status: `--danger`, `--danger-light`; success reuses `--accent` / `--accent-light` (`.auth-success`)
- Lines: `--border`, `--border-soft`
- Type: `--font-display` (DM Serif Display, for headings) and `--font-body` (DM Sans, weights 300–600)
- Layout: `--max-width: 1200px`, `--auth-width: 440px`
- Radius: `--radius-sm` 6px, `--radius-md` 12px, `--radius-lg` 20px

Spacing is in `rem` but there are no spacing tokens. Use the values already in nearby rules (0.5 / 0.75 / 1 / 1.5 / 2 / 3rem) rather than new ones. If a new token is really needed (for example an expense-category color), add it to `:root` in `style.css` with a clear name.

Breakpoints are desktop-first `max-width`: **900px** and **600px** in `style.css`, and **720px** in `landing.css`. Reuse these instead of adding new ones. On narrow screens, `.nav-links a` are hidden except `.nav-cta` and `.nav-signout`, so check that any new nav item stays reachable.

Existing classes to reuse: `.auth-section`, `.auth-container`, `.auth-card`, `.auth-header`, `.auth-title`, `.auth-subtitle`, `.form-group`, `.form-input`, `.btn-submit`, `.auth-error`, `.auth-success`, `.auth-switch`, and the `lp-*` landing classes. Check `style.css` before writing a new button or input style.

## Conventions that catch people out

- Every internal link, form action and redirect uses `url_for()`. Never hard-code paths.
- Routes do one thing: read input, call a `db.py` function, render or redirect. No SQL in routes.
- Validation errors re-render the template with `error=` and refill the safe fields (never the password). HTTP errors use `abort()`.
- Flash messages are filtered by category (`get_flashed_messages(category_filter=["success"])`).
- Stub routes (`/profile`, `/expenses/add`, `/expenses/<id>/edit`, `/expenses/<id>/delete`) stay as stubs unless the task explicitly targets that step.
- Money is Indian rupees (₹). Amounts are `REAL`. Categories are a fixed list: Food, Transport, Bills, Health, Entertainment, Shopping, Other.
- Dates are stored as `YYYY-MM-DD` strings.
- Work is planned as numbered specs in `.claude/specs/` (template: `.claude/commands/spec_file.md`). If the task is a numbered step, read its spec and meet its "Definition of done".
- `CLAUDE.md` asks for an explore subagent before implementing, and a subagent to verify tests afterwards. Follow that when subagents are available.

## Known gaps to fix when you touch them

- `.form-input` sets `outline: none` and only changes the border color on focus. That's a weak focus indicator. When editing forms, add a visible `:focus-visible` ring, such as `box-shadow: 0 0 0 3px var(--accent-light)` plus the accent border.
- No `prefers-reduced-motion` handling. Add it when introducing animation.
- Delete actions are planned as `GET /expenses/<id>/delete`. When implementing that step, use a `POST` form with a confirmation, because a GET that deletes can be triggered by link prefetching or crawlers. Raise this with the user if the spec says GET.
- CSRF protection is out of scope in the current specs. Mention it when adding state-changing forms, but don't add packages for it.

## Validating here

1. `pip install -r requirements.txt`, then `python app.py`. The app should start on http://localhost:5001 with no errors.
2. Request each changed route: `curl -s -o /dev/null -w "%{http_code}" localhost:5001/<path>`. Or use the Flask test client:
   ```python
   from app import app
   c = app.test_client(); r = c.get("/login"); assert r.status_code == 200
   ```
3. For flows, `POST` the form through the test client and check the redirect, flash message and database state. Sign in as the demo user (`demo@spendly.com` / `demo123`).
4. If you add tests, put them in `tests/` with pytest-flask.
5. Visual check when a browser is available: 375px and 1280px wide, signed in and signed out.
