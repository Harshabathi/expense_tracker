# Spec: Add Expense

## Overview
So far expenses only reach the database through `seed_db()`, so a newly
registered user has an empty profile and no way to fill it. This step replaces
the `/expenses/add` stub with a form that saves an expense for the signed-in
user. It builds on the profile page and date filter, which already show whatever
is in the `expenses` table, and comes before the edit and delete steps.

## Depends on
- **Step 1, database setup:** `expenses` table, `get_db()`
- **Step 2, registration:** `users` rows to own the expenses
- **Step 3, login and logout:** `session["user_id"]`
- **Step 4, profile page:** `templates/profile.html` and
  `static/css/profile.css`
- **Step 5, backend connection:** `/profile` reads its figures from the
  database, and `get_user_by_id()`

## Routes
One stub route is implemented:
- `GET /expenses/add` — show the empty form, with the date set to today —
  logged-in only (redirect to `/login` otherwise)
- `POST /expenses/add` — validate and save the expense, then redirect to
  `/profile` — logged-in only (redirect to `/login` otherwise)

Form fields:

| Field | Required | Accepted values |
|---|---|---|
| `amount` | Yes | A finite number greater than 0, at most 10,000,000, with no more than 2 decimal places |
| `category` | Yes | One of Food, Transport, Bills, Health, Entertainment, Shopping, Other |
| `date` | Yes | A real date as `YYYY-MM-DD`, not later than today |
| `description` | No | Up to 200 characters; surrounding spaces are removed |

Invalid input saves nothing. The form is shown again with HTTP 200, an error
message and the values the user typed.

## Database changes
No database changes. The `expenses` table in `database/db.py` already has
`user_id`, `amount`, `category`, `date` and `description`.

Additions to `database/db.py`:
- `CATEGORIES` — the fixed list of seven category names, in the order above
- `create_expense(user_id, amount, category, date, description)` — insert one
  row, commit, close the connection and return the new id

## Templates
- **Create:** `templates/add_expense.html`
  - Extends `base.html` and links `css/add_expense.css`
  - Form with `method="post"` and `action="{{ url_for('add_expense') }}"`
  - Amount (`type="number"`, `step="0.01"`, `min="0.01"`,
    `max="10000000"`), category (`<select>` built from `CATEGORIES`, starting
    on an empty "Choose a category" option), date (`type="date"`, `max` set to
    today) and description (`maxlength="200"`), each with a visible label
  - A "Save expense" button and a "Cancel" link to `url_for('profile')`
  - The error message in an element with `role="alert"`
- **Modify:** `templates/profile.html`
  - An "Add expense" link to `url_for('add_expense')` in the user card
  - Show flashed `success` messages above the summary

## Files to change
- `app.py` — replace the stub with a `GET`/`POST` route, and add a small helper
  that validates the form, in the same style as `_date_filter()`
- `database/db.py` — add `CATEGORIES` and `create_expense()`
- `templates/profile.html` — the link and the success message
- `static/css/profile.css` — styles for the link and the message

## Files to create
- `templates/add_expense.html`
- `static/css/add_expense.css`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py`
- The user id comes only from the session; ignore any `user_id` sent in the form
- If the session's user no longer exists, clear the session and redirect to
  `url_for('login')`
- Validate every field on the server; the HTML attributes are only a
  convenience
- Check amounts with `math.isfinite()`, because `float()` accepts "nan" and
  "inf"
- Check dates with `date.fromisoformat()` and store its `isoformat()` result
- Store an empty description as `NULL`
- Redirect after a successful save, so that refreshing does not add the expense
  twice; flash "Expense added."
- Do not use `| safe` on user input
- No inline styles, and no JavaScript is needed
- Keep a visible keyboard focus style on every control (`.form-input` removes
  the outline)
- Leave the edit and delete stubs unchanged
- Out of scope: CSRF protection (no form in the app has it yet), custom
  categories, recurring expenses and receipt uploads

## Definition of done
- [ ] Visiting `/expenses/add` while signed out redirects to `/login`, and a
      signed-out `POST` saves nothing
- [ ] The profile page has an "Add expense" link that opens the form
- [ ] The form opens with today's date and all seven categories
- [ ] Saving a valid expense returns to `/profile`, shows "Expense added." and
      updates the total, count, transaction list and category breakdown
- [ ] Saving without a description works and the list shows "—"
- [ ] Refreshing `/profile` after saving does not add the expense again
- [ ] An empty, zero, negative, non-numeric, "nan", too large or 3-decimal
      amount shows an error and saves nothing
- [ ] A missing or unknown category shows an error and saves nothing
- [ ] A missing, impossible (`2026-02-30`) or future date shows an error and
      saves nothing
- [ ] A description over 200 characters shows an error and saves nothing
- [ ] After an error, the typed values are still in the form
- [ ] A new expense appears only on its owner's profile
- [ ] A description containing HTML is shown as plain text
- [ ] The form is usable on a narrow screen with no horizontal scrolling
- [ ] `app.py` starts on port 5001 with no errors
