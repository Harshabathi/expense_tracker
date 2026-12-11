# Spec: Backend Connection

## Overview
Step 4 built the `/profile` page from hardcoded sample data in `app.py`. This
step connects it to the database so a signed-in user sees their own name,
email, join date, expense totals, recent transactions and category breakdown.
The layout stays the same; only the source of the data changes. It comes before
the add, edit and delete expense steps so that their results have a real page to
show up on.

## Depends on
- **Step 1, database setup:** `users` and `expenses` tables, `get_db()`,
  `seed_db()`
- **Step 2, registration:** `create_user()`, so there are accounts with no
  expenses to test against
- **Step 3, login and logout:** `session["user_id"]`
- **Step 4, profile page:** `templates/profile.html`, `static/css/profile.css`
  and the `/profile` route

## Routes
No new routes. One existing route changes:
- `GET /profile` — render the signed-in user's data from the database —
  logged-in only (redirect to `/login` otherwise)

## Database changes
No database changes. `users` and `expenses` in `database/db.py` already have
every column needed.

New read-only functions in `database/db.py`, each closing its connection before
returning:
- `get_user_by_id(user_id)` — `name`, `email` and `created_at`, or `None`. Does
  not select `password_hash`.
- `get_expense_stats(user_id)` — total amount and number of expenses; `0` and
  `0` when there are none
- `get_recent_expenses(user_id, limit=10)` — `date`, `description`, `category`
  and `amount`, newest first (`date DESC, id DESC`)
- `get_category_totals(user_id)` — one row per category with its total, largest
  first, ties ordered by category name

## Templates
- **Create:** none
- **Modify:** none. `templates/profile.html` already takes `user`, `stats`,
  `transactions` and `categories`, and has the empty states.

## Files to change
- `app.py` — replace the hardcoded data in `profile()` with calls to the new
  functions, shaped into the same context the template uses now
- `database/db.py` — add the four functions above

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (auth does not change in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL lives in `database/db.py`, never in the route
- Every expense query filters by the `user_id` from the session; never take a
  user id from the URL or the request
- If the session's user no longer exists, clear the session and redirect to
  `url_for('login')`
- Keep the context keys and shapes the template expects:
  - `user`: `name`, `email`, `initials`, `member_since` (such as
    "December 2026", from `created_at`)
  - `stats`: `total_spent`, `transaction_count`, `top_category` (`None` when
    there are no expenses)
  - `transactions`: `date` (ISO), `date_label` (such as "8 Dec 2026"),
    `description`, `category`, `amount`
  - `categories`: `name`, `total`, `percent`
- Initials are the first letters of the first and last words of the name,
  uppercased; a one-word name gives one letter
- Do not use `%-d` in `strftime`; it fails on Windows
- Show an empty or `NULL` description as "—", not "None"
- `percent` is a whole number, and the percentages add up to exactly 100 when
  there are expenses (largest remainder rounding)
- Stats and categories cover all of the user's expenses; only the transaction
  list is limited to 10
- Do not implement any stub route

## Definition of done
- [ ] Visiting `/profile` while signed out redirects to `/login`
- [ ] Signing in as `demo@spendly.com` / `demo123` shows that account's name,
      email, initials and join month from the `users` table
- [ ] The total and transaction count match the demo user's rows in
      `expenses` (₹5,170.00 and 8 on a freshly seeded database)
- [ ] The top category matches the largest category total (Shopping on a fresh
      seed)
- [ ] Transactions are listed newest first, with no more than 10 rows
- [ ] The category breakdown is ordered largest first and its percentages add up
      to 100
- [ ] A newly registered user sees ₹0.00, 0 transactions, "—" as top category
      and "No expenses yet." in both lists, with no error
- [ ] A user never sees another user's expenses
- [ ] Inserting an expense directly into the database and reloading `/profile`
      updates the stats, list and breakdown
- [ ] No hardcoded sample data remains in `app.py`
- [ ] `app.py` starts on port 5001 with no errors
