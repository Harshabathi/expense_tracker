# Spec: Edit Expense and Authorization

## Overview
A saved expense cannot currently be corrected, so a typo in an amount or date
stays in the totals for good. This step replaces the `/expenses/<id>/edit` stub
with a pre-filled form that updates one expense. It is also the first route that
takes a record id from the URL, so it introduces authorization: being signed in
is not enough, and a user may only view or change expenses they own. It follows
the add-expense step and comes before delete, which will need the same ownership
check.

## Depends on
- **Step 1, database setup:** `expenses` table, `get_db()`
- **Step 3, login and logout:** `session["user_id"]`
- **Step 4, profile page:** `templates/profile.html` and
  `static/css/profile.css`
- **Step 5, backend connection:** `get_recent_expenses()` and `get_user_by_id()`
- **Step 7, add expense:** `CATEGORIES`, `_expense_form()` and
  `static/css/add_expense.css`

## Routes
One stub route is implemented:
- `GET /expenses/<int:id>/edit` — show the form filled with the saved values —
  logged-in, owner only
- `POST /expenses/<int:id>/edit` — validate and update the expense, then
  redirect to `/profile` — logged-in, owner only

Access rules, checked in this order for both methods:

| Situation | Response |
|---|---|
| Signed out | Redirect to `/login` |
| Session user no longer exists | Clear the session, redirect to `/login` |
| No expense with this id | `abort(404)` |
| Expense belongs to another user | `abort(403)` |

The 403 page says "You don't have access to this action." and shows nothing
about the expense. The ownership check runs before the form is validated.

Form fields and accepted values are the same as in Step 7 (`amount`,
`category`, `date`, `description`). Invalid input changes nothing. The form is
shown again with HTTP 200, an error message and the values the user typed.

## Database changes
No database changes. The `expenses` table in `database/db.py` already has `id`
and `user_id`.

Changes to `database/db.py`:
- `get_expense_by_id(expense_id, user_id)` — return `id`, `amount`,
  `category`, `date` and `description`, or `None` if no row matches both ids
- `update_expense(expense_id, user_id, amount, category, date, description)` —
  update one row `WHERE id = ? AND user_id = ?`, commit, close the connection
  and return whether a row changed
- `get_recent_expenses()` — also select `id`, so the profile page can build
  edit links
- `expense_exists(expense_id)` — return only whether the id exists, to tell a
  403 from a 404

## Templates
- **Create:** `templates/edit_expense.html`
  - Extends `base.html` and links `css/add_expense.css`, reusing the add form's
    classes
  - Form with `method="post"` and
    `action="{{ url_for('edit_expense', id=expense_id) }}"`
  - The same four labelled fields and HTML attributes as
    `templates/add_expense.html`, filled with the saved values
  - A "Save changes" button and a "Cancel" link to `url_for('profile')`
  - The error message in an element with `role="alert"`
- **Create:** `templates/403.html` — extends `base.html`, shows the access
  message and a link to `url_for('profile')`
- **Modify:** `templates/profile.html`
  - An actions column in the transactions table with an "Edit" link per row,
    using `url_for('edit_expense', id=t.id)`
  - Each link has an accessible name that tells the rows apart, such as
    "Edit Food expense of ₹250.00 on 8 Dec 2026"
  - The empty-state row spans all five columns

## Files to change
- `app.py` — replace the stub with a `GET`/`POST` route, pass `id` through
  `_transaction()`, import `abort` and the new helpers, and update the
  `_expense_form()` docstring now that both forms use it
- `database/db.py` — add `get_expense_by_id()` and `update_expense()`; extend
  `get_recent_expenses()`
- `templates/profile.html` — the actions column
- `static/css/profile.css` — style the link, and place it in the mobile grid
  layout (`max-width: 600px`)

## Files to create
- `templates/edit_expense.html`

No new CSS file: the edit page needs no styles beyond `add_expense.css`.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no password handling changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py`
- Both the read and the update filter on `id` and `user_id` in SQL
- The user id comes only from the session, and the expense id only from the URL;
  ignore any `id` or `user_id` sent in the form
- Reuse `_expense_form()` for validation; do not write a second validator
- If `update_expense()` changes no row, `abort(404)`
- An id too large for SQLite (above 9223372036854775807) must give a 404, not a
  500 from `OverflowError`
- Pre-fill the amount with two decimal places and no thousands separator, so the
  number input accepts it
- Pre-fill a `NULL` description as an empty field, and store an empty
  description as `NULL`
- Do not change `created_at`
- Redirect after a successful save, and flash "Expense updated."
- Do not use `| safe` on user input
- No inline styles, and no JavaScript is needed
- Keep a visible keyboard focus style on every control and link
- Leave the delete stub unchanged
- Out of scope: deleting expenses, CSRF protection (no form in the app has it
  yet), roles or shared expenses, edit history, keeping the date filter after
  saving, and listing more than the 10 most recent transactions

## Definition of done
- [ ] Visiting `/expenses/<id>/edit` while signed out redirects to `/login`, and
      a signed-out `POST` changes nothing
- [ ] Each transaction on the profile page has an "Edit" link that opens the
      form for that expense
- [ ] The form opens with the saved amount, category, date and description
- [ ] Saving valid changes returns to `/profile`, shows "Expense updated." and
      updates the total, transaction list and category breakdown
- [ ] Editing does not change the number of transactions
- [ ] Clearing the description works and the list shows "—"
- [ ] "Cancel" returns to `/profile` with nothing changed
- [ ] An invalid amount, category, date or description shows an error, keeps the
      typed values and changes nothing
- [ ] Signed in as a second user, visiting the first user's edit URL returns 403
      with "You don't have access to this action."
- [ ] A `POST` from the second user to that URL returns 403, and the expense is
      unchanged
- [ ] `/expenses/999999/edit` and `/expenses/99999999999999999999/edit` return
      404
- [ ] A forged `user_id` or `id` field in the form has no effect
- [ ] A description containing HTML or quotes is shown as plain text in the form
- [ ] The profile table and edit form are usable on a narrow screen with no
      horizontal scrolling
