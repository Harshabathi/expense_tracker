# Spec: Registration

## Overview
This feature lets a new visitor create a Spendly account. The `/register` page
already renders a form, but it only accepts `GET`, so submitting it returns a
405 error. This step handles the submission: validate the input, hash the
password, store the user in the `users` table and send the new user to the
sign-in page with a success message. It comes right after the database setup
because login, profile and expense features all need real user accounts.

## Depends on
- Step 1: Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `GET /register` — show the registration form (already implemented) — public
- `POST /register` — validate the form and create the account — public

No other new routes. Signing in (`POST /login`), sessions and `/logout` are not
part of this step, and the new user is not logged in automatically.

## Database changes
No database changes. The `users` table in `database/db.py` already has `name`,
`email` (UNIQUE), `password_hash` and `created_at`.

A new helper is needed in `database/db.py`:
- `create_user(name, email, password)` — hashes the password with
  `generate_password_hash`, inserts the row and returns the new user id.
  Returns `None` if the email is already registered (catch
  `sqlite3.IntegrityError`; do not rely on a separate lookup first). Closes the
  connection in a `finally` block.

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html`
    - Replace the hardcoded `action="/register"` with `url_for('register')`
    - Keep the entered name and email after a validation error (`value="..."`);
      never refill the password
    - Add `minlength="8"` to the password input
  - `templates/login.html` — show flashed success messages above the form

## Files to change
- `app.py`
  - Allow `GET` and `POST` on `/register`
  - Set `app.secret_key` (required by `flash`), read from the `SECRET_KEY`
    environment variable with a development-only fallback
  - On success, flash a message and redirect to `url_for('login')`
  - On failure, re-render `register.html` with an `error` message
- `database/db.py` — add `create_user()`
- `templates/register.html`
- `templates/login.html`
- `static/css/style.css` — add an `.auth-success` class next to `.auth-error`,
  using `--accent` and `--accent-light`

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL lives in `database/db.py`, never in the route
- Use `url_for()` for every internal link and form action
- Validate on the server, not only in the browser:
  - Name, email and password are all required
  - Strip whitespace from name and email; do not strip the password
  - Lowercase the email before saving, because SQLite's UNIQUE check is
    case-sensitive
  - Password is at least 8 characters
- Validation errors re-render the form with a message; they do not use `abort()`
- CSRF protection is out of scope for this step
- Do not implement any stub route

## Definition of done
- [ ] `GET /register` still shows the form
- [ ] Submitting a valid name, email and password redirects to `/login` and
      shows a success message
- [ ] The new user is in the `users` table with a lowercase email and a hashed
      password (no plain text)
- [ ] Registering `demo@spendly.com` again shows "email already registered" and
      adds no row
- [ ] Registering `DEMO@spendly.com` is also rejected as a duplicate
- [ ] A password shorter than 8 characters is rejected by the server, even with
      browser validation bypassed
- [ ] A name or email made only of spaces is rejected
- [ ] After a rejected submission, the name and email fields keep their values
      and the password field is empty
- [ ] The app still starts on port 5001 and the other pages load as before
