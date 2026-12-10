# Spec: Login and Logout

## Overview
This step lets an existing user sign in with email and password, stay signed in
across requests and sign out again. `/login` currently only renders its form
(submitting it returns 405) and `/logout` is a stub. Session handling added here
is the foundation for the profile and expense steps, which all need to know who
the current user is.

## Depends on
- **Step 1, database setup:** complete. Provides the `users` table, `get_db()`
  and the demo user (`demo@spendly.com` / `demo123`).
- **Step 2, registration:** complete. Provides `create_user()`,
  `app.secret_key`, the flash message block in `login.html` and the
  `.auth-success` style. Reuse them rather than adding them twice.

## Routes
No new URLs. Existing routes change:
- `GET /login` — show the sign-in form; a signed-in user is redirected to the
  landing page — public
- `POST /login` — check the credentials, start the session and redirect to the
  landing page; on failure re-render the form with an error — public
- `GET /logout` — clear the session and redirect to the landing page; harmless
  if nobody is signed in — public
- `GET /register` and `POST /register` — a signed-in user is redirected to the
  landing page; no account is created — public

`/profile` and the expense routes stay as stubs. Protecting them belongs to the
steps that implement them.

## Database changes
No database changes. The existing `users` table has `email` (unique) and
`password_hash`.

One new function in `database/db.py`:
- `get_user_by_email(email)` — return the matching row, or `None`. Close the
  connection before returning.

## Templates
- **Create:** none
- **Modify:**
  - `templates/login.html` — replace the hardcoded `action="/login"` with
    `url_for('login')`; refill the email field after a failed attempt (never the
    password). The `error` block already exists.
  - `templates/base.html` — when signed in, the navbar shows the user's name and
    a "Sign out" link instead of "Sign in" and "Get started". "Sign out" must
    stay visible on narrow screens: `style.css` hides every `.nav-links a`
    except `.nav-cta` there.

## Files to change
- `app.py`
- `database/db.py`
- `templates/login.html`
- `templates/base.html`
- `static/css/style.css` (only if the signed-in navbar needs a new style)

## Files to create
None.

## New dependencies
No new dependencies. Sessions come with Flask and password checking with
`werkzeug.security`.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify with `check_password_hash`
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic stays in `database/db.py`; routes in `app.py`, no blueprints
- Use `url_for()` for every internal link and redirect
- Set `app.secret_key` from the `SECRET_KEY` environment variable, with a
  fallback that is clearly marked as for development only
- Trim and lowercase the email before lookup; never trim the password
- Show the same message, "Invalid email or password.", for an unknown email and
  a wrong password
- Call `session.clear()` before storing the user on login, and again on logout
- Store only `user_id` and `user_name` in the session
- The app stays on port 5001

## Definition of done
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to the landing page
- [ ] `DEMO@spendly.com` with surrounding spaces also signs in
- [ ] A wrong password shows "Invalid email or password."
- [ ] An unknown email shows the same message
- [ ] Submitting empty fields (bypassing browser checks) shows an error, not a
      crash
- [ ] After a failed attempt the email is refilled and the password is empty
- [ ] While signed in, the navbar shows the user's name and "Sign out" on every
      page, including at phone width
- [ ] The signed-in state survives a page reload and moving between pages
- [ ] While signed in, visiting `/login` redirects to the landing page
- [ ] While signed in, visiting or submitting `/register` redirects to the
      landing page and creates no account
- [ ] "Sign out" returns to the landing page and the navbar shows "Sign in" and
      "Get started" again
- [ ] Visiting `/logout` while signed out redirects without an error
- [ ] `app.py` starts on port 5001 with no errors
