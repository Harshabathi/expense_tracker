# Spec: Date Filter for Profile Page

## Overview
The `/profile` page shows totals, transactions and a category breakdown across
every expense the user has ever recorded. This step adds a "From" and "To" date
filter so the user can see their spending for a chosen period. It builds on the
database connection from Step 5 and comes before the add, edit and delete
expense steps, so the filter is already in place as real data grows.

## Depends on
- **Step 1, database setup:** `expenses.date` is stored as `YYYY-MM-DD` text
- **Step 3, login and logout:** `session["user_id"]`
- **Step 4, profile page:** `templates/profile.html` and
  `static/css/profile.css`
- **Step 5, backend connection:** `get_expense_stats()`,
  `get_recent_expenses()` and `get_category_totals()`

## Routes
No new routes. One existing route changes:
- `GET /profile?from=YYYY-MM-DD&to=YYYY-MM-DD` — show the signed-in user's
  spending between the two dates — logged-in only (redirect to `/login`
  otherwise)

Both parameters are optional:

| Input | Result |
|---|---|
| Neither, or both empty | All expenses, as the page behaves today |
| Only `from` | Expenses on or after that date |
| Only `to` | Expenses on or before that date |
| Both | Expenses in the range, including both end dates |
| A value that is not a real date | That value is ignored and a message is shown |
| `from` later than `to` | Both are ignored and a message is shown |

Bad input never returns an error status; the page still renders with HTTP 200.

## Database changes
No database changes. `expenses.date` is ISO text, so `>=` and `<=` compare it
correctly.

`get_expense_stats()`, `get_recent_expenses()` and `get_category_totals()` in
`database/db.py` each take optional `start_date=None` and `end_date=None`
arguments (ISO strings). Keep the SQL fixed, for example
`AND (? IS NULL OR date >= ?)`, instead of assembling it from strings. For
`get_recent_expenses()`, the new arguments go after `limit`.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter form between the user card and the summary stats:
    `method="get"`, `action="{{ url_for('profile') }}"`, two
    `<input type="date">` fields named `from` and `to`, each with a visible
    label, and an "Apply" button
  - Keep the applied dates filled in after submitting
  - Show a "Clear" link to `url_for('profile')` when a filter is applied
  - Show the validation message in an element with `role="alert"`
  - When a filter matches nothing, both lists read "No expenses in this date
    range." A user with no filter applied still sees "No expenses yet."

## Files to change
- `app.py` — read and validate `from` and `to` in a small helper, pass the
  dates to the three queries, and pass the filter state and any message to the
  template
- `database/db.py` — add the optional date arguments to the three functions
- `templates/profile.html` — filter form, message and empty states
- `static/css/profile.css` — filter form styles, including narrow screens

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py`
- The user id comes only from the session; `from` and `to` are the only new
  values read from the request
- The filter applies to total spent, transaction count, top category,
  transactions and the category breakdown. The user card does not change.
- The transaction list keeps its 10-row limit. Total, count and breakdown cover
  every expense in the range, so the count can be higher than the rows shown.
- Check dates with `date.fromisoformat()` and pass its `isoformat()` result to
  the queries
- No inline styles. JavaScript is not needed; the form works without it.
- Keep a visible keyboard focus style on the inputs, button and link
  (`.form-input` removes the outline, so do not rely on it alone)
- Out of scope: preset ranges such as "This month", category filters and
  pagination

## Definition of done
The seed data falls in the current month only, so add an expense dated in an
earlier month directly to the database before checking the ranges.

- [ ] `/profile` with no parameters shows the same figures as before this step
- [ ] A range covering only the earlier month shows only that expense, and the
      total, count, top category and breakdown all match it
- [ ] An expense dated exactly on `from` or on `to` is included
- [ ] Setting only `from`, or only `to`, filters from that side
- [ ] The chosen dates stay in the inputs after applying, and appear in the URL
- [ ] "Clear" returns to `/profile` with all expenses and empty inputs
- [ ] A range with no expenses shows ₹0.00, 0 transactions, "—" as top category
      and "No expenses in this date range." in both lists
- [ ] `/profile?from=abc` and `/profile?from=2026-02-30` return 200 with a
      message and ignore the bad value
- [ ] `from` later than `to` shows a message and all expenses
- [ ] The category percentages add up to 100 for any range with expenses
- [ ] A filtered view never shows another user's expenses
- [ ] Visiting `/profile?from=2026-01-01` while logged out redirects to `/login`
- [ ] The form is usable on a narrow screen with no horizontal scrolling
- [ ] `app.py` starts on port 5001 with no errors
