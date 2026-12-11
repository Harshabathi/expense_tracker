# Spec: Delete Expense with Authorization

## Overview
A mistaken or duplicate expense currently stays in the totals for good. This
step replaces the `/expenses/<id>/delete` stub with a confirmation page and a
`POST` action that removes one expense. As with editing, being signed in is not
enough: a user may only view or delete expenses they own. A `GET` request never
deletes anything, so following a link cannot destroy data. This completes
create, read, update and delete for expenses.

## Depends on
- **Step 1, database setup:** `expenses` table, `get_db()`
- **Step 3, login and logout:** `session["user_id"]`
- **Step 4, profile page:** `templates/profile.html` and
  `static/css/profile.css`
- **Step 5, backend connection:** `get_recent_expenses()` and `get_user_by_id()`
- **Step 7, add expense:** `static/css/add_expense.css`
- **Step 8, edit expense and authorization:** `get_expense_by_id()`,
  `expense_exists()`, `templates/403.html` and the actions column

## Routes
One stub route is implemented:
- `GET /expenses/<int:id>/delete` — show the expense and ask for confirmation —
  logged-in, owner only
- `POST /expenses/<int:id>/delete` — delete the expense, then redirect to
  `/profile` — logged-in, owner only

Access rules, the same as for editing, checked in this order for both methods:

| Situation | Response |
|---|---|
| Signed out | Redirect to `/login` |
| Session user no longer exists | Clear the session, redirect to `/login` |
| No expense with this id | `abort(404)` |
| Expense belongs to another user | `abort(403)` |

## Database changes
No database changes. The `expenses` table in `database/db.py` already has `id`
and `user_id`, and no other table refers to it.

Addition to `database/db.py`:
- `delete_expense(expense_id, user_id)` — delete one row
  `WHERE id = ? AND user_id = ?`, commit, close the connection and return
  whether a row was removed

## Templates
- **Create:** `templates/delete_expense.html`
  - Extends `base.html` and links `css/add_expense.css`
  - Shows the amount, category, date and description of the expense, formatted
    as on the profile page ("—" for no description)
  - Says that deleting cannot be undone
  - Form with `method="post"` and
    `action="{{ url_for('delete_expense', id=expense.id) }}"`
  - A "Delete expense" button and a "Cancel" link to `url_for('profile')`
- **Modify:** `templates/profile.html`
  - A "Delete" link beside "Edit" in each row's actions cell, using
    `url_for('delete_expense', id=t.id)`
  - Each link has an accessible name that tells the rows apart, such as
    "Delete Food expense of ₹250.00 on 8 Dec 2026"

## Files to change
- `app.py` — replace the stub with a `GET`/`POST` route, move it out of the
  placeholder section and import the database helper
- `database/db.py` — add `delete_expense()`
- `templates/profile.html` — the delete link
- `static/css/profile.css` — style the link with `--danger`, and keep both
  actions usable in the mobile layout (`max-width: 600px`)
- `static/css/add_expense.css` — styles for the confirmation details and the
  delete button

## Files to create
- `templates/delete_expense.html`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no password handling changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py`
- The route function is named `delete_expense`, so import the database helper
  under another name, for example
  `from database.db import delete_expense as delete_expense_row`; otherwise the
  route would shadow it
- Delete only on `POST`
- Both the read and the delete filter on `id` and `user_id` in SQL
- The user id comes only from the session, and the expense id only from the URL;
  ignore any `id` or `user_id` sent in the form
- Reuse `get_expense_by_id()` and `expense_exists()` for the ownership check
- If the database helper removes no row, `abort(404)`
- An id too large for SQLite (above 9223372036854775807) must give a 404, not a
  500 from `OverflowError`
- Redirect after deleting, and flash "Expense deleted." with the `success`
  category
- Do not use `| safe` on user input
- No inline styles, and no JavaScript is needed
- Keep a visible keyboard focus style on every control and link
- Out of scope: CSRF protection (no form in the app has it yet), undo or soft
  delete, deleting several expenses at once, deleting accounts and keeping the
  date filter after deleting

## Definition of done
- [ ] Visiting `/expenses/<id>/delete` while signed out redirects to `/login`,
      and a signed-out `POST` deletes nothing
- [ ] Each transaction on the profile page has a "Delete" link that opens the
      confirmation page for that expense
- [ ] The confirmation page shows the saved amount, category, date and
      description
- [ ] Opening the confirmation page, or refreshing it, deletes nothing
- [ ] "Cancel" returns to `/profile` with nothing changed
- [ ] Confirming returns to `/profile`, shows "Expense deleted." and updates the
      total, count, transaction list and category breakdown
- [ ] Only the chosen expense is removed
- [ ] Deleting the last expense shows the empty state with a total of ₹0.00
- [ ] Signed in as a second user, visiting the first user's delete URL returns
      403 and shows nothing about the expense
- [ ] A `POST` from the second user to that URL returns 403, and the expense
      still exists
- [ ] `/expenses/999999/delete` and
      `/expenses/99999999999999999999/delete` return 404
- [ ] Submitting the same delete a second time returns 404
- [ ] A forged `user_id` or `id` field in the form has no effect
- [ ] A description containing HTML is shown as plain text
- [ ] The profile table and confirmation page are usable on a narrow screen with
      no horizontal scrolling
- [ ] `app.py` starts on port 5001 with no errors
