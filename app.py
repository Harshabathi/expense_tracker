import math
import os
from datetime import date, datetime

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    delete_expense as delete_expense_row,
    expense_exists,
    get_category_totals,
    get_db,
    get_expense_by_id,
    get_expense_stats,
    get_recent_expenses,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    update_expense,
)

app = Flask(__name__)
# The fallback is for development only. Set SECRET_KEY anywhere else.
app.secret_key = os.environ.get("SECRET_KEY") or "dev-only-secret-key"

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Profile formatting                                                  #
# ------------------------------------------------------------------ #

def _initials(name):
    """Return the first letters of the first and last words, uppercased."""
    words = name.split()
    ends = words[:1] + words[1:][-1:]
    return "".join(word[0] for word in ends).upper()


def _member_since(created_at):
    """Turn a stored timestamp into a label such as 'December 2026'."""
    try:
        return f"{datetime.fromisoformat(created_at):%B %Y}"
    except (TypeError, ValueError):  # NULL or not a date
        return "—"


def _date_label(value):
    """Turn '2026-12-08' into '8 Dec 2026'; other text is returned unchanged."""
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        return value
    return f"{parsed.day} {parsed:%b %Y}"  # no %-d: it fails on Windows


def _transaction(row):
    """Shape an expense row for display."""
    return {
        "id": row["id"],
        "date": row["date"],
        "date_label": _date_label(row["date"]),
        "description": row["description"] or "—",
        "category": row["category"],
        "amount": row["amount"],
    }


def _category_breakdown(rows):
    """Add whole percentages that total 100 (largest remainder, on paise)."""
    paise = [round(row["total"] * 100) for row in rows]
    total = sum(paise)
    percents = [0] * len(rows)
    if total > 0:
        percents = [p * 100 // total for p in paise]
        # Stable sort: equal remainders keep the query's order.
        order = sorted(range(len(rows)), key=lambda i: -(paise[i] * 100 % total))
        for i in order[: 100 - sum(percents)]:
            percents[i] += 1
    return [
        {"name": row["category"], "total": row["total"], "percent": percent}
        for row, percent in zip(rows, percents)
    ]


def _date_filter(args):
    """Read 'from' and 'to' and return (start_date, end_date, error).

    The dates are ISO strings or None; error is a message or None.
    """
    dates = {"from": None, "to": None}
    invalid = []
    for key, label in (("from", "From"), ("to", "To")):
        raw = args.get(key, "").strip()
        if raw:
            try:
                dates[key] = date.fromisoformat(raw).isoformat()
            except ValueError:
                invalid.append(label)

    start_date, end_date = dates["from"], dates["to"]
    if start_date and end_date and start_date > end_date:
        return None, None, "From is later than To, so both dates were ignored."

    error = None
    if invalid:
        error = f"Ignored an invalid date in: {' and '.join(invalid)}."
    return start_date, end_date, error


def _parse_amount(raw):
    """Return the amount as a float, or None if it is not acceptable."""
    raw = raw.strip()
    if "_" in raw:  # float() would read '1_000' as 1000
        return None
    try:
        amount = float(raw)
    except ValueError:
        return None
    # isfinite: float() also accepts 'nan' and 'inf'
    if not math.isfinite(amount) or not 0 < amount <= 10_000_000:
        return None
    return amount if round(amount, 2) == amount else None


def _parse_expense_date(raw):
    """Return a YYYY-MM-DD string that is not in the future, or None."""
    raw = raw.strip()
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    # fromisoformat() also reads '20261201', which is not the format we want
    if parsed.isoformat() != raw or parsed > date.today():
        return None
    return raw


def _expense_form(form):
    """Validate the add or edit expense form and return (expense, error).

    Exactly one of the two is None.
    """
    amount = _parse_amount(form.get("amount", ""))
    category = form.get("category", "")
    expense_date = _parse_expense_date(form.get("date", ""))
    # A browser sends a line break as two characters; count it as one.
    description = form.get("description", "").replace("\r\n", "\n").strip()

    if amount is None:
        error = (
            "Enter an amount above 0 and up to 10,000,000, "
            "with no more than 2 decimal places."
        )
    elif category not in CATEGORIES:
        error = "Choose a category."
    elif expense_date is None:
        error = "Enter a valid date, today or earlier."
    elif len(description) > 200:
        error = "Description must be 200 characters or fewer."
    else:
        expense = {
            "amount": amount,
            "category": category,
            "date": expense_date,
            "description": description or None,
        }
        return expense, None

    return None, error


# ------------------------------------------------------------------ #
# Error pages                                                         #
# ------------------------------------------------------------------ #

@app.errorhandler(403)
def forbidden(error):
    return render_template("403.html"), 403


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("landing"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")  # never stripped

    if not name or not email or not password:
        error = "Name, email and password are all required."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif create_user(name, email, password) is None:
        error = "Email already registered."
    else:
        flash("Account created. Please sign in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html", error=error, name=name, email=email)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if "user_id" in session:
            return redirect(url_for("landing"))
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")  # never stripped

    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        error = "Invalid email or password."
        return render_template("login.html", error=error, email=email)

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()  # otherwise /login would bounce a stale session away
        return redirect(url_for("login"))

    start_date, end_date, filter_error = _date_filter(request.args)
    period = {"start_date": start_date, "end_date": end_date}
    totals = get_expense_stats(user_id, **period)
    categories = _category_breakdown(get_category_totals(user_id, **period))
    recent = get_recent_expenses(user_id, **period)

    return render_template(
        "profile.html",
        user={
            "name": user["name"],
            "email": user["email"],
            "initials": _initials(user["name"]),
            "member_since": _member_since(user["created_at"]),
        },
        stats={
            "total_spent": totals["total_spent"],
            "transaction_count": totals["transaction_count"],
            "top_category": categories[0]["name"] if categories else None,
        },
        transactions=[_transaction(row) for row in recent],
        categories=categories,
        filters={
            "start": start_date or "",
            "end": end_date or "",
            "active": bool(start_date or end_date),
        },
        filter_error=filter_error,
    )


@app.route("/analytics")
def analytics():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("analytics.html")


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if get_user_by_id(user_id) is None:
        session.clear()  # otherwise /login would bounce a stale session away
        return redirect(url_for("login"))

    today = date.today().isoformat()
    form, error = {"date": today}, None

    if request.method == "POST":
        form = request.form
        expense, error = _expense_form(form)
        if expense:
            create_expense(user_id, **expense)
            flash("Expense added.", "success")
            return redirect(url_for("profile"))

    return render_template(
        "add_expense.html",
        form=form,
        error=error,
        categories=CATEGORIES,
        today=today,
    )


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if get_user_by_id(user_id) is None:
        session.clear()  # otherwise /login would bounce a stale session away
        return redirect(url_for("login"))

    row = get_expense_by_id(id, user_id)
    if row is None:
        abort(403 if expense_exists(id) else 404)

    error = None
    if request.method == "POST":
        form = request.form
        expense, error = _expense_form(form)
        if expense:
            if not update_expense(id, user_id, **expense):
                abort(404)
            flash("Expense updated.", "success")
            return redirect(url_for("profile"))
    else:
        form = {
            "amount": f"{row['amount']:.2f}",
            "category": row["category"],
            "date": row["date"],
            "description": row["description"] or "",
        }

    return render_template(
        "edit_expense.html",
        expense_id=id,
        form=form,
        error=error,
        categories=CATEGORIES,
        today=date.today().isoformat(),
    )


@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])
def delete_expense(id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if get_user_by_id(user_id) is None:
        session.clear()  # otherwise /login would bounce a stale session away
        return redirect(url_for("login"))

    row = get_expense_by_id(id, user_id)
    if row is None:
        abort(403 if expense_exists(id) else 404)

    if request.method == "POST":
        if not delete_expense_row(id, user_id):
            abort(404)
        flash("Expense deleted.", "success")
        return redirect(url_for("profile"))

    return render_template("delete_expense.html", expense=_transaction(row))


if __name__ == "__main__":
    app.run(debug=True, port=5001)
