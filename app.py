import os

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_db,
    get_user_by_email,
    init_db,
    seed_db,
)

app = Flask(__name__)
# The fallback is for development only. Set SECRET_KEY anywhere else.
app.secret_key = os.environ.get("SECRET_KEY") or "dev-only-secret-key"

with app.app_context():
    init_db()
    seed_db()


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
    return redirect(url_for("landing"))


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
    if not session.get("user_id"):
        return redirect(url_for("login"))

    # Hardcoded sample data. Step 5 replaces it with database queries.
    user = {
        "name": "Demo User",
        "email": "demo@spendly.com",
        "initials": "DU",
        "member_since": "December 2026",
    }
    stats = {
        "total_spent": 5170.00,
        "transaction_count": 8,
        "top_category": "Shopping",
    }
    transactions = [
        {"date": "2026-12-10", "date_label": "10 Dec 2026",
         "description": "Weekly groceries", "category": "Food", "amount": 850.00},
        {"date": "2026-12-08", "date_label": "8 Dec 2026",
         "description": "Birthday card and wrapping", "category": "Other", "amount": 200.00},
        {"date": "2026-12-07", "date_label": "7 Dec 2026",
         "description": "New shoes", "category": "Shopping", "amount": 1500.00},
        {"date": "2026-12-06", "date_label": "6 Dec 2026",
         "description": "Movie tickets", "category": "Entertainment", "amount": 600.00},
        {"date": "2026-12-04", "date_label": "4 Dec 2026",
         "description": "Pharmacy", "category": "Health", "amount": 450.00},
        {"date": "2026-12-03", "date_label": "3 Dec 2026",
         "description": "Electricity bill", "category": "Bills", "amount": 1200.00},
        {"date": "2026-12-02", "date_label": "2 Dec 2026",
         "description": "Metro card recharge", "category": "Transport", "amount": 120.00},
        {"date": "2026-12-01", "date_label": "1 Dec 2026",
         "description": "Lunch with friends", "category": "Food", "amount": 250.00},
    ]
    categories = [
        {"name": "Shopping", "total": 1500.00, "percent": 29},
        {"name": "Bills", "total": 1200.00, "percent": 23},
        {"name": "Food", "total": 1100.00, "percent": 21},
        {"name": "Entertainment", "total": 600.00, "percent": 12},
        {"name": "Health", "total": 450.00, "percent": 9},
        {"name": "Other", "total": 200.00, "percent": 4},
        {"name": "Transport", "total": 120.00, "percent": 2},
    ]

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
