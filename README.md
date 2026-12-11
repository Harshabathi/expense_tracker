# Spendly

Spendly is a lightweight personal expense tracker built with Flask and SQLite. You can register, log expenses, filter your spending by date, and edit or delete your own entries. Each user sees only their own data.

**Live demo:** https://spendly-production-c7ee435f.up.railway.app

## Features

- **Accounts:** registration, login and logout, with passwords stored as hashes (Werkzeug).
- **Profile dashboard:** total spent, number of transactions, top category, a per-category breakdown and a list of recent expenses.
- **Date filter:** narrow the dashboard to a `from` / `to` range. Invalid or reversed dates are ignored with a message instead of breaking the page.
- **Add, edit and delete expenses:** with server-side validation (see [Validation rules](#validation-rules)).
- **Owner-only access:** you can't view, edit or delete another user's expense. Requests for someone else's expense get a `403`, and ones for an expense that doesn't exist get a `404`.
- **Analytics page:** currently a preview that draws a chart from illustrative sample values, not your real spending.
- **Seed data:** an empty database gets a demo user and sample expenses on first start.

## Tech stack

| Layer    | Choice                                  |
|----------|-----------------------------------------|
| Backend  | Flask 3.1                               |
| Database | SQLite (standard library `sqlite3`)     |
| Frontend | Jinja2 templates, plain CSS, vanilla JS |
| Tests    | pytest, pytest-flask                    |
| Server   | gunicorn (production)                   |

There is deliberately no ORM, no JS framework and no build step.

## Project structure

```
expense-tracker/
├── app.py                 # All routes, form validation, view helpers
├── database/
│   ├── __init__.py
│   └── db.py              # All SQL: connection, schema, queries, seed data
├── templates/             # Jinja2 pages, all extending base.html
├── static/
│   ├── css/               # style.css (shared) plus one stylesheet per page
│   ├── js/                # main.js, analytics.js
│   └── images/analytics/  # SVG assets for the analytics page
├── tests/                 # pytest suites, one file per feature
├── Procfile               # Production start command
├── requirements.txt
└── CLAUDE.md              # Conventions for working on this codebase
```

## Getting started

### Prerequisites

- Python 3.10 or newer

### Install and run

```bash
# 1. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate        # Windows PowerShell: venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start the app
python app.py
```

Open http://localhost:5001. The app runs on **port 5001**, not Flask's default 5000.

The database file `expense_tracker.db` is created in the project root on first start. A demo account is seeded when the database is empty:

| Email              | Password  |
|--------------------|-----------|
| `demo@spendly.com` | `demo123` |

### Configuration

| Variable     | Purpose                                                              | Default                          |
|--------------|----------------------------------------------------------------------|----------------------------------|
| `SECRET_KEY` | Signs session cookies. **Set this in any non-local environment.**    | An insecure development fallback |
| `DB_PATH`    | Location of the SQLite file, for example a mounted volume            | `expense_tracker.db` in the root |

## Routes

| Route                    | Methods   | Auth | Description                                   |
|--------------------------|-----------|------|-----------------------------------------------|
| `/`                      | GET       | No   | Landing page                                  |
| `/register`              | GET, POST | No   | Create an account                             |
| `/login`                 | GET, POST | No   | Log in                                        |
| `/logout`                | GET       | Yes  | Clear the session                             |
| `/terms`, `/privacy`     | GET       | No   | Static pages                                  |
| `/profile`               | GET       | Yes  | Dashboard. Accepts `?from=YYYY-MM-DD&to=YYYY-MM-DD` |
| `/analytics`             | GET       | Yes  | Analytics preview                             |
| `/expenses/add`          | GET, POST | Yes  | Add an expense                                |
| `/expenses/<id>/edit`    | GET, POST | Yes  | Edit your expense (`403` if it isn't yours)   |
| `/expenses/<id>/delete`  | GET, POST | Yes  | Confirm and delete your expense               |

Protected routes redirect to `/login` when there is no valid session.

## Database

Two tables, created by `init_db()` with `CREATE TABLE IF NOT EXISTS`:

```
users     id, name, email (unique), password_hash, created_at
expenses  id, user_id → users.id, amount, category, date, description, created_at
```

Notes:

- Every query is parameterized (`?` placeholders). No SQL is built with f-strings.
- SQLite doesn't enforce foreign keys by default, so `get_db()` runs `PRAGMA foreign_keys = ON` on every connection.
- Categories: Food, Transport, Bills, Health, Entertainment, Shopping, Other.
- Dates are stored as ISO `YYYY-MM-DD` strings.

## Validation rules

Expense forms are validated on the server in `_expense_form()`:

- **Amount:** greater than 0, at most 10,000,000, with no more than 2 decimal places. `nan`, `inf` and underscore forms like `1_000` are rejected.
- **Category:** must be one of the listed categories.
- **Date:** strict `YYYY-MM-DD`, and not in the future.
- **Description:** optional, at most 200 characters.

## Testing

```bash
pytest
```

Tests are in `tests/`, one file per feature: date filtering, adding, editing and deleting expenses, including the authorization cases.

## Deployment (Railway)

The live demo runs on [Railway](https://railway.com).

- **Start command:** the `Procfile` runs `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1`. One worker is used because SQLite handles concurrent writes poorly.
- **Persistence:** attach a volume (for example at `/data`) and set `DB_PATH=/data/expense_tracker.db`. Without a volume the database is wiped on each deploy.
- **Secrets:** set `SECRET_KEY` to a long random value, for example `python -c "import secrets; print(secrets.token_hex(32))"`.

With the Railway CLI:

```bash
railway up
```

If you set these from Git Bash on Windows, run the command with `MSYS_NO_PATHCONV=1`. Otherwise `/data/...` is rewritten into a Windows path.

> **Note:** the seeded demo account has a publicly known password. For anything beyond a demo, remove the `seed_db()` call in `app.py` or change the credentials.

## Contributing and conventions

The rules for working on this codebase are in [`CLAUDE.md`](CLAUDE.md). The main ones:

- New routes go in `app.py` (no blueprints). SQL goes only in `database/db.py`.
- New pages are new templates extending `base.html`, with page styles in their own `.css` file, not inline.
- Use `url_for()` for every internal link, never hardcoded URLs.
- Use `abort()` for HTTP errors, not bare string returns.
- Flask and SQLite only. Vanilla JS only. No new pip packages without flagging them.
- Python follows PEP 8.

## Known limitations

- Analytics shows sample data, not real totals.
- `/logout` is a GET request, so it has no CSRF protection, and the forms don't use CSRF tokens either.
- SQLite on a single volume suits one instance only and can't be scaled horizontally.
