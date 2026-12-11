import os
import sqlite3
from datetime import date

from werkzeug.security import generate_password_hash

# DB_PATH can be overridden (e.g. to a mounted volume in production).
DB_PATH = os.environ.get("DB_PATH") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "expense_tracker.db",
)

CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]


def get_db():
    """Return a new connection. The caller is responsible for closing it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables if they do not already exist."""
    conn = get_db()
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    name          TEXT NOT NULL,
                    email         TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at    TEXT DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS expenses (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id     INTEGER NOT NULL,
                    amount      REAL NOT NULL,
                    category    TEXT NOT NULL,
                    date        TEXT NOT NULL,
                    description TEXT,
                    created_at  TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (user_id) REFERENCES users (id)
                )
                """
            )
    finally:
        conn.close()


def create_user(name, email, password):
    """Insert a user and return the new id, or None if the email is taken."""
    password_hash = generate_password_hash(password)
    conn = get_db()
    try:
        with conn:
            cursor = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, password_hash),
            )
        return cursor.lastrowid
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def create_expense(user_id, amount, category, date, description):
    """Insert an expense and return the new id.

    date is an ISO string; description may be None.
    """
    conn = get_db()
    try:
        with conn:
            cursor = conn.execute(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, date, description),
            )
        return cursor.lastrowid
    finally:
        conn.close()


def get_expense_by_id(expense_id, user_id):
    """Return the user's expense row with this id, or None if there is none.

    Another user's expense also gives None.
    """
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    except OverflowError:  # too large for a SQLite integer, so no such row
        return None
    finally:
        conn.close()


def expense_exists(expense_id):
    """Return whether any user has an expense with this id.

    It returns no expense data; use get_expense_by_id() to read a row.
    """
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT 1 FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        return row is not None
    except OverflowError:  # too large for a SQLite integer, so no such row
        return False
    finally:
        conn.close()


def update_expense(expense_id, user_id, amount, category, date, description):
    """Update one of the user's expenses and return whether a row changed.

    date is an ISO string; description may be None.
    """
    conn = get_db()
    try:
        with conn:
            cursor = conn.execute(
                "UPDATE expenses "
                "SET amount = ?, category = ?, date = ?, description = ? "
                "WHERE id = ? AND user_id = ?",
                (amount, category, date, description, expense_id, user_id),
            )
        return cursor.rowcount > 0
    finally:
        conn.close()


def delete_expense(expense_id, user_id):
    """Delete one of the user's expenses and return whether a row was removed."""
    conn = get_db()
    try:
        with conn:
            cursor = conn.execute(
                "DELETE FROM expenses WHERE id = ? AND user_id = ?",
                (expense_id, user_id),
            )
        return cursor.rowcount > 0
    except OverflowError:  # too large for a SQLite integer, so no such row
        return False
    finally:
        conn.close()


def get_user_by_email(email):
    """Return the user row for this email, or None if there is none."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return name, email and created_at for this id, or None if there is none."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()


def get_expense_stats(user_id, start_date=None, end_date=None):
    """Return one row with total_spent and transaction_count (0 and 0 if none).

    Dates are inclusive ISO strings; None leaves that side open.
    """
    conn = get_db()
    try:
        return conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_spent, "
            "COUNT(*) AS transaction_count "
            "FROM expenses WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) "
            "AND (? IS NULL OR date <= ?)",
            (user_id, start_date, start_date, end_date, end_date),
        ).fetchone()
    finally:
        conn.close()


def get_recent_expenses(user_id, limit=10, start_date=None, end_date=None):
    """Return the user's latest expenses in the date range, newest first."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) "
            "AND (? IS NULL OR date <= ?) "
            "ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, start_date, start_date, end_date, end_date, limit),
        ).fetchall()
    finally:
        conn.close()


def get_category_totals(user_id, start_date=None, end_date=None):
    """Return (category, total) rows, largest first, ties ordered by name."""
    conn = get_db()
    try:
        # ROUND stops float noise from overriding the name tie-break.
        return conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) "
            "AND (? IS NULL OR date <= ?) "
            "GROUP BY category "
            "ORDER BY ROUND(SUM(amount), 2) DESC, category",
            (user_id, start_date, start_date, end_date, end_date),
        ).fetchall()
    finally:
        conn.close()


def seed_db():
    """Insert a demo user and sample expenses, only into an empty database."""
    conn = get_db()
    try:
        # One transaction, so a failure never leaves a user without expenses.
        with conn:
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
                return

            cursor = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (
                    "Demo User",
                    "demo@spendly.com",
                    generate_password_hash("demo123"),
                ),
            )
            user_id = cursor.lastrowid

            samples = [
                (250.0, "Food", "Lunch with friends"),
                (120.0, "Transport", "Metro card recharge"),
                (1200.0, "Bills", "Electricity bill"),
                (450.0, "Health", "Pharmacy"),
                (600.0, "Entertainment", "Movie tickets"),
                (1500.0, "Shopping", "New shoes"),
                (200.0, "Other", "Birthday card and wrapping"),
                (850.0, "Food", "Weekly groceries"),
            ]

            # Spread dates from the 1st of this month up to today.
            today = date.today()
            expenses = []
            for i, (amount, category, description) in enumerate(samples):
                day = 1 + i * (today.day - 1) // (len(samples) - 1)
                expenses.append(
                    (
                        user_id,
                        amount,
                        category,
                        today.replace(day=day).isoformat(),
                        description,
                    )
                )

            conn.executemany(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                expenses,
            )
    finally:
        conn.close()
