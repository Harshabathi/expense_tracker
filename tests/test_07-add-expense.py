"""Tests for adding an expense.

Spec: .claude/specs/07-add-expense.md

`app` is never imported at module level: importing it creates and seeds the
database at database.db.DB_PATH, so DB_PATH is patched to a temporary file first.

Choices the spec does not spell out, fixed by these tests:
- "1e3" and "12.340" are accepted amounts; "1_000", "1,000", "nan" and "inf"
  are rejected.
- Dates must be written as YYYY-MM-DD, so "20261201" is rejected.
- A description is measured after stripping, with CRLF counted as one character.
- A POST with missing fields gives 200 with an error, not 400.
"""

import re
import sqlite3
import sys
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import database.db as db  # noqa: E402

EMAIL = "adder@example.com"
PASSWORD = "testpass123"
ADD_URL = "/expenses/add"
SUCCESS = "Expense added."
CATEGORIES = [
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
]
VALID = {
    "amount": "250.50",
    "category": "Food",
    "date": "2026-01-15",
    "description": "team lunch",
}


# ------------------------------------------------------------------ #
# Fixtures and data helpers                                           #
# ------------------------------------------------------------------ #

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))

    from app import app as flask_app  # only after DB_PATH is patched

    flask_app.config.update({"TESTING": True, "SECRET_KEY": "test-secret"})
    db.init_db()  # app is imported once per run, so set up each database here
    yield flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(client):
    """A logged-in user with no expenses."""
    client.post(
        "/register",
        data={"name": "Expense Adder", "email": EMAIL, "password": PASSWORD},
    )
    response = client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 302, "Fixture login failed"
    return client


@pytest.fixture
def user_id(auth_client):
    return db.get_user_by_email(EMAIL)["id"]


@pytest.fixture
def other_user_id(app):
    return db.create_user("Other Person", "other@example.com", "otherpass123")


def expense_rows():
    """Every expense as a dict, read through a fresh connection."""
    conn = db.get_db()
    try:
        return [
            dict(row)
            for row in conn.execute("SELECT * FROM expenses ORDER BY id")
        ]
    finally:
        conn.close()


def only_expense():
    rows = expense_rows()
    assert len(rows) == 1, f"Expected exactly one saved expense, found {len(rows)}"
    return rows[0]


def form_data(**changes):
    """VALID with the given fields replaced; a value of None omits the field."""
    data = {**VALID, **changes}
    return {name: value for name, value in data.items() if value is not None}


# ------------------------------------------------------------------ #
# HTML helpers                                                        #
# ------------------------------------------------------------------ #

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
             "link", "meta", "source", "track", "wbr"}


class Node:
    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.parent = parent
        self.children = []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def find_all(self, tag=None):
        return [n for n in self.walk() if tag is None or n.tag == tag]

    @property
    def raw_text(self):
        return "".join(
            c if isinstance(c, str) else c.raw_text for c in self.children
        )

    @property
    def text(self):
        parts = [c if isinstance(c, str) else c.text for c in self.children]
        return " ".join(" ".join(parts).split())


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = Node("root")
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        node = self.current
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.current = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


class Page:
    def __init__(self, response):
        self.status = response.status_code
        self.html = response.get_data(as_text=True)
        builder = TreeBuilder()
        builder.feed(self.html)
        self.root = builder.root

    @property
    def alerts(self):
        return [n.text for n in self.root.walk() if n.attrs.get("role") == "alert"]

    def control(self, name):
        found = [
            n for n in self.root.walk()
            if n.tag in ("input", "select", "textarea")
            and n.attrs.get("name") == name
        ]
        assert len(found) == 1, f"Expected exactly one control named {name!r}"
        return found[0]

    def value(self, name):
        """What the browser would show in the named control."""
        control = self.control(name)
        if control.tag == "textarea":
            return control.raw_text.replace("\r\n", "\n")
        if control.tag == "select":
            selected = [
                o for o in control.find_all("option") if "selected" in o.attrs
            ]
            if not selected:
                return ""
            return selected[0].attrs.get("value", selected[0].text)
        return control.attrs.get("value") or ""

    def links(self, text):
        return [a for a in self.root.find_all("a") if a.text == text]

    # Profile page -------------------------------------------------- #

    def _stat(self, label):
        nodes = [n for n in self.root.walk() if n.tag in ("dt", "dd")]
        for term, value in zip(nodes, nodes[1:]):
            if term.tag == "dt" and term.text.lower() == label.lower():
                return value.text
        raise AssertionError(f"Stat {label!r} not found on the page")

    @property
    def stats(self):
        """(total spent, transaction count, top category) as displayed."""
        return (
            self._stat("Total spent"),
            self._stat("Transactions"),
            self._stat("Top category"),
        )

    def _section(self, heading):
        for h2 in self.root.find_all("h2"):
            if h2.text == heading:
                return h2.parent
        raise AssertionError(f"Section {heading!r} not found on the page")

    @property
    def rows(self):
        """Transaction rows as (date, description, category, amount)."""
        body = self._section("Recent transactions").find_all("tbody")[0]
        cells_by_row = [tr.find_all("td") for tr in body.find_all("tr")]
        return [
            (
                cells[0].find_all("time")[0].attrs["datetime"],
                cells[1].text,
                cells[2].text,
                cells[3].text,
            )
            for cells in cells_by_row
            if len(cells) == 4
        ]

    @property
    def categories(self):
        """{name: amount text} from the category breakdown."""
        result = {}
        for item in self._section("Spending by category").find_all("li"):
            match = re.search(r"₹[\d,]+\.\d{2}", item.text)
            if match:
                result[item.text.split()[0]] = match[0]
        return result


def get_page(client, url):
    response = client.get(url)
    assert response.status_code == 200, (
        f"Expected 200 from {url}, got {response.status_code}"
    )
    return Page(response)


def assert_redirects_to(response, path):
    assert response.status_code in (302, 303), (
        f"Expected a redirect, got {response.status_code}"
    )
    assert urlsplit(response.headers["Location"]).path == path


def assert_saved(response):
    assert_redirects_to(response, "/profile")


def assert_rejected(response):
    """The form comes back with a message and nothing is stored."""
    assert response.status_code == 200, (
        f"Invalid input must give 200, got {response.status_code}"
    )
    page = Page(response)
    assert len(page.alerts) == 1 and page.alerts[0], "Expected one error message"
    assert expense_rows() == [], "Invalid input must save nothing"
    return page


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_add_expense_get_logged_out_redirects_to_login(self, client):
        response = client.get(ADD_URL)

        assert_redirects_to(response, "/login")

    @pytest.mark.parametrize("data", [
        VALID,
        {},
        {**VALID, "amount": "abc"},
    ], ids=["valid", "empty", "invalid"])
    def test_add_expense_post_logged_out_redirects_and_saves_nothing(
        self, client, data
    ):
        response = client.post(ADD_URL, data=data)

        assert_redirects_to(response, "/login")
        assert expense_rows() == [], "A signed-out POST must save nothing"

    def test_add_expense_post_logged_out_ignores_submitted_user_id(
        self, client, other_user_id
    ):
        response = client.post(
            ADD_URL, data=form_data(user_id=str(other_user_id))
        )

        assert_redirects_to(response, "/login")
        assert expense_rows() == []

    def test_add_expense_after_logout_redirects_to_login(self, auth_client):
        auth_client.get("/logout")

        assert_redirects_to(auth_client.get(ADD_URL), "/login")
        assert_redirects_to(auth_client.post(ADD_URL, data=VALID), "/login")
        assert expense_rows() == []

    @pytest.mark.parametrize("method, data", [
        ("GET", None),
        ("POST", VALID),
        ("POST", {}),
    ], ids=["get", "valid-post", "empty-post"])
    def test_add_expense_session_user_missing_clears_session_and_redirects(
        self, client, method, data
    ):
        with client.session_transaction() as session:
            session["user_id"] = 999999

        response = client.open(ADD_URL, method=method, data=data)

        assert_redirects_to(response, "/login")
        assert expense_rows() == []
        with client.session_transaction() as session:
            assert "user_id" not in session, "The stale session must be cleared"

    @pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
    def test_add_expense_unsupported_method_returns_405(
        self, auth_client, method
    ):
        response = auth_client.open(ADD_URL, method=method, data=VALID)

        assert response.status_code == 405
        assert expense_rows() == []


# ------------------------------------------------------------------ #
# The form                                                            #
# ------------------------------------------------------------------ #

class TestForm:
    def test_add_expense_form_posts_to_add_expense(self, auth_client):
        page = get_page(auth_client, ADD_URL)

        form = page.control("amount").parent
        while form.tag != "form":
            assert form.parent is not None, "Amount must be inside a form"
            form = form.parent

        assert form.attrs.get("method", "").lower() == "post"
        assert form.attrs.get("action") == ADD_URL
        for name in ("category", "date", "description"):
            assert page.control(name) in list(form.walk()), f"{name} not in form"
        assert [b.text for b in form.find_all("button")] == ["Save expense"]

    def test_add_expense_form_has_cancel_link_to_profile(self, auth_client):
        links = get_page(auth_client, ADD_URL).links("Cancel")

        assert len(links) == 1, "Expected one Cancel link"
        assert links[0].attrs.get("href") == "/profile"

    def test_add_expense_form_opens_with_today_and_other_fields_empty(
        self, auth_client
    ):
        before = date.today().isoformat()
        page = get_page(auth_client, ADD_URL)
        after = date.today().isoformat()

        assert page.value("date") in (before, after), "Date must default to today"
        assert page.value("amount") == ""
        assert page.value("category") == ""
        assert page.value("description").strip() == ""
        assert page.alerts == [], "A fresh form has no error"

    def test_add_expense_form_lists_placeholder_then_seven_categories(
        self, auth_client
    ):
        select = get_page(auth_client, ADD_URL).control("category")
        options = select.find_all("option")

        assert select.tag == "select"
        assert options[0].attrs.get("value") == ""
        assert options[0].text == "Choose a category"
        assert [o.attrs.get("value", o.text) for o in options[1:]] == CATEGORIES
        assert [o.text for o in options[1:]] == CATEGORIES

    def test_add_expense_form_inputs_carry_browser_constraints(
        self, auth_client
    ):
        before = date.today().isoformat()
        page = get_page(auth_client, ADD_URL)
        after = date.today().isoformat()

        amount = page.control("amount").attrs
        assert amount.get("type") == "number"
        assert amount.get("step") == "0.01"
        assert amount.get("min") == "0.01"
        assert amount.get("max") == "10000000"
        assert page.control("date").attrs.get("type") == "date"
        assert page.control("date").attrs.get("max") in (before, after)
        assert page.control("description").attrs.get("maxlength") == "200"

    @pytest.mark.parametrize("name", ["amount", "category", "date", "description"])
    def test_add_expense_form_controls_have_visible_labels(
        self, auth_client, name
    ):
        page = get_page(auth_client, ADD_URL)
        control = page.control(name)

        labels = [
            label for label in page.root.find_all("label")
            if (control.attrs.get("id")
                and label.attrs.get("for") == control.attrs.get("id"))
            or control in list(label.walk())
        ]

        assert len(labels) == 1, f"Expected one label for {name}"
        assert labels[0].text, f"The {name} label must have text"
        assert "hidden" not in labels[0].attrs

    @pytest.mark.parametrize("data", [None, {"amount": "abc"}],
                             ids=["fresh", "with-error"])
    def test_add_expense_page_extends_base_without_inline_styles(
        self, auth_client, data
    ):
        if data is None:
            page = get_page(auth_client, ADD_URL)
        else:
            page = Page(auth_client.post(ADD_URL, data=data))

        hrefs = [n.attrs.get("href", "") for n in page.root.find_all("link")]
        assert "/static/css/style.css" in hrefs, "Expected base.html stylesheet"
        assert "/static/css/add_expense.css" in hrefs
        assert page.root.find_all("style") == []
        assert [n.tag for n in page.root.walk() if "style" in n.attrs] == []

    def test_add_expense_get_saves_nothing(self, auth_client):
        auth_client.get(ADD_URL, query_string=VALID)

        assert expense_rows() == [], "GET must never save an expense"

    @pytest.mark.parametrize("filename", ["add_expense.css", "profile.css"])
    def test_stylesheet_has_no_hardcoded_hex_colours(self, filename):
        css = (PROJECT_ROOT / "static" / "css" / filename).read_text(
            encoding="utf-8"
        )

        found = re.findall(r":[^;{}]*?(#[0-9a-fA-F]{3,8})\b", css)

        assert found == [], f"Use CSS variables instead of {found}"


# ------------------------------------------------------------------ #
# Saving                                                              #
# ------------------------------------------------------------------ #

class TestSave:
    def test_add_expense_valid_post_saves_row_for_session_user(
        self, auth_client, user_id
    ):
        response = auth_client.post(ADD_URL, data=VALID)

        assert_saved(response)
        row = only_expense()
        assert row["user_id"] == user_id
        assert row["amount"] == pytest.approx(250.50)
        assert row["category"] == "Food"
        assert row["date"] == "2026-01-15"
        assert row["description"] == "team lunch"

    def test_add_expense_valid_post_flashes_success(self, auth_client):
        auth_client.post(ADD_URL, data=VALID)

        with auth_client.session_transaction() as session:
            assert session.get("_flashes") == [("success", SUCCESS)]

    def test_add_expense_success_message_shows_above_summary_without_alert(
        self, auth_client
    ):
        response = auth_client.post(ADD_URL, data=VALID, follow_redirects=True)
        page = Page(response)

        assert response.status_code == 200
        assert response.request.path == "/profile"
        assert page.html.count(SUCCESS) == 1
        assert page.alerts == [], "Success is not announced as an alert"
        order = list(page.root.walk())
        message = next(
            n for n in order
            if any(isinstance(c, str) and SUCCESS in c for c in n.children)
        )
        first_stat = next(n for n in order if n.tag == "dt")
        assert order.index(message) < order.index(first_stat)

    def test_add_expense_refreshing_profile_does_not_add_again(
        self, auth_client
    ):
        assert_saved(auth_client.post(ADD_URL, data=VALID))

        first = get_page(auth_client, "/profile")
        second = get_page(auth_client, "/profile")

        assert SUCCESS in first.html
        assert SUCCESS not in second.html, "The message is shown only once"
        assert second.stats[:2] == ("₹250.50", "1")
        assert len(expense_rows()) == 1

    def test_add_expense_updates_total_count_list_and_breakdown(
        self, auth_client
    ):
        assert get_page(auth_client, "/profile").stats == ("₹0.00", "0", "—")

        auth_client.post(ADD_URL, data=form_data(
            amount="100", category="Bills", date="2026-01-10",
            description="power",
        ))
        auth_client.post(ADD_URL, data=form_data(
            amount="50.25", category="Food", date="2026-01-12",
            description="dinner",
        ))
        page = get_page(auth_client, "/profile")

        assert page.stats == ("₹150.25", "2", "Bills")
        assert page.rows == [
            ("2026-01-12", "dinner", "Food", "₹50.25"),
            ("2026-01-10", "power", "Bills", "₹100.00"),
        ]
        assert page.categories == {"Bills": "₹100.00", "Food": "₹50.25"}

    @pytest.mark.parametrize("description", [None, "", "   ", " \r\n\t "],
                             ids=["omitted", "empty", "spaces", "whitespace"])
    def test_add_expense_without_description_stores_null_and_shows_dash(
        self, auth_client, description
    ):
        response = auth_client.post(
            ADD_URL, data=form_data(description=description)
        )

        assert_saved(response)
        assert only_expense()["description"] is None
        assert get_page(auth_client, "/profile").rows[0][1] == "—"

    @pytest.mark.parametrize("raw, stored", [
        ("0.01", 0.01),
        ("5", 5.0),
        ("12.5", 12.5),
        ("12.34", 12.34),
        ("12.340", 12.34),
        ("1e3", 1000.0),
        ("9999999.99", 9999999.99),
        ("10000000", 10_000_000.0),
        ("10000000.00", 10_000_000.0),
    ])
    def test_add_expense_accepted_amount_is_saved(self, auth_client, raw, stored):
        response = auth_client.post(ADD_URL, data=form_data(amount=raw))

        assert_saved(response)
        assert only_expense()["amount"] == pytest.approx(stored, abs=0.001)

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_add_expense_each_listed_category_is_saved(
        self, auth_client, category
    ):
        response = auth_client.post(ADD_URL, data=form_data(category=category))

        assert_saved(response)
        assert only_expense()["category"] == category

    @pytest.mark.parametrize("days_ago", [0, 1, 365 * 20],
                             ids=["today", "yesterday", "long-ago"])
    def test_add_expense_today_or_past_date_is_saved(
        self, auth_client, days_ago
    ):
        chosen = (date.today() - timedelta(days=days_ago)).isoformat()

        response = auth_client.post(ADD_URL, data=form_data(date=chosen))

        assert_saved(response)
        assert only_expense()["date"] == chosen

    def test_add_expense_leap_day_is_saved(self, auth_client):
        response = auth_client.post(ADD_URL, data=form_data(date="2024-02-29"))

        assert_saved(response)
        assert only_expense()["date"] == "2024-02-29"

    @pytest.mark.parametrize("sent, stored", [
        ("  padded note  ", "padded note"),
        ("a" * 200, "a" * 200),
        ("   " + "a" * 200 + "   ", "a" * 200),
        ("₹" * 200, "₹" * 200),
        ("a" * 99 + "\r\n" + "b" * 100, "a" * 99 + "\n" + "b" * 100),
        ("a\r\n" * 100, "a\n" * 99 + "a"),
    ], ids=["stripped", "200-chars", "200-after-strip", "200-non-ascii",
            "200-with-crlf", "many-crlf"])
    def test_add_expense_description_within_limit_is_saved(
        self, auth_client, sent, stored
    ):
        response = auth_client.post(ADD_URL, data=form_data(description=sent))

        assert_saved(response)
        saved = only_expense()["description"].replace("\r\n", "\n")
        assert saved == stored

    def test_add_expense_sql_in_description_is_stored_literally(
        self, auth_client
    ):
        payload = "x'); DROP TABLE expenses;--"

        response = auth_client.post(
            ADD_URL, data=form_data(description=payload)
        )

        assert_saved(response)
        assert only_expense()["description"] == payload

    def test_add_expense_html_description_is_shown_as_plain_text(
        self, auth_client
    ):
        payload = "<script>alert('x')</script><b>bold</b>"

        auth_client.post(ADD_URL, data=form_data(description=payload))
        page = get_page(auth_client, "/profile")

        assert payload not in page.html, "Description must be escaped"
        assert page.rows[0][1] == payload


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

BAD_AMOUNTS = [
    "", "   ", "0", "0.00", "-0", "-5", "-0.01", "abc", "12abc", "₹100",
    "nan", "NaN", "inf", "-inf", "Infinity", "1e309", "10000000.01",
    "10000001", "1e8", "12.345", "0.001", "1e-3", "1_000", "1,000",
    "1' OR '1'='1", "9" * 5000,
]
BAD_CATEGORIES = [
    "", "Travel", "food", "FOOD", "Choose a category",
    "Food'; DROP TABLE expenses;--", "x" * 5000,
]
BAD_DATES = [
    "", "abc", "2026-02-30", "2026-02-29", "2026-13-01", "2026-00-10",
    "20261201", "20260115", "2026-W03-4", "15-01-2026", "2026/01/15",
    "2026-1-5", "2026-01-15T10:00:00", "2026-01-15' OR '1'='1", "9999-12-31",
]


def short_id(value):
    return repr(value) if len(value) < 40 else "very-long"


class TestValidation:
    @pytest.mark.parametrize("bad", BAD_AMOUNTS, ids=short_id)
    def test_add_expense_invalid_amount_shows_error_and_saves_nothing(
        self, auth_client, bad
    ):
        assert_rejected(auth_client.post(ADD_URL, data=form_data(amount=bad)))

    @pytest.mark.parametrize("bad", BAD_CATEGORIES, ids=short_id)
    def test_add_expense_invalid_category_shows_error_and_saves_nothing(
        self, auth_client, bad
    ):
        assert_rejected(auth_client.post(ADD_URL, data=form_data(category=bad)))

    @pytest.mark.parametrize("bad", BAD_DATES, ids=short_id)
    def test_add_expense_invalid_date_shows_error_and_saves_nothing(
        self, auth_client, bad
    ):
        assert_rejected(auth_client.post(ADD_URL, data=form_data(date=bad)))

    @pytest.mark.parametrize("days_ahead", [1, 30, 3650])
    def test_add_expense_future_date_shows_error_and_saves_nothing(
        self, auth_client, days_ahead
    ):
        future = (date.today() + timedelta(days=days_ahead)).isoformat()

        assert_rejected(auth_client.post(ADD_URL, data=form_data(date=future)))

    @pytest.mark.parametrize("bad", [
        "a" * 201,
        "a" * 100 + "\r\n" + "b" * 100,
        "a" * 10000,
    ], ids=["201-chars", "201-with-crlf", "very-long"])
    def test_add_expense_long_description_shows_error_and_saves_nothing(
        self, auth_client, bad
    ):
        assert_rejected(
            auth_client.post(ADD_URL, data=form_data(description=bad))
        )

    @pytest.mark.parametrize("field", ["amount", "category", "date"])
    def test_add_expense_missing_required_field_returns_200_with_error(
        self, auth_client, field
    ):
        data = form_data(**{field: None})

        assert_rejected(auth_client.post(ADD_URL, data=data))

    def test_add_expense_post_with_no_fields_returns_200_with_error(
        self, auth_client
    ):
        assert_rejected(auth_client.post(ADD_URL, data={}))

    @pytest.mark.parametrize("field, bad", [
        ("amount", "abc"),
        ("amount", "-5"),
        ("amount", "12.345"),
        ("amount", "1,000"),
        ("category", ""),
        ("date", "2026-02-30"),
        ("date", "20261201"),
        ("description", "a" * 201),
    ], ids=["amount-text", "amount-negative", "amount-3dp", "amount-comma",
            "no-category", "date-impossible", "date-compact",
            "description-long"])
    def test_add_expense_error_keeps_typed_values(
        self, auth_client, field, bad
    ):
        data = form_data(**{field: bad})

        page = assert_rejected(auth_client.post(ADD_URL, data=data))

        for name, typed in data.items():
            assert page.value(name) == typed, f"{name} was not kept"

    @pytest.mark.parametrize("field, payload", [
        ("amount", '"><script>alert(1)</script>'),
        ("date", '"><script>alert(1)</script>'),
        ("description",
         '"></textarea><script>alert(1)</script>' + "a" * 201),
    ], ids=["amount", "date", "description"])
    def test_add_expense_error_page_escapes_typed_markup(
        self, auth_client, field, payload
    ):
        data = form_data(**{field: payload})

        page = assert_rejected(auth_client.post(ADD_URL, data=data))

        assert "<script>alert(1)</script>" not in page.html
        assert page.value(field) == payload

    def test_add_expense_rejected_post_flashes_no_success(self, auth_client):
        page = assert_rejected(
            auth_client.post(ADD_URL, data=form_data(amount="0"))
        )

        assert SUCCESS not in page.html
        assert SUCCESS not in get_page(auth_client, "/profile").html


# ------------------------------------------------------------------ #
# Data isolation                                                      #
# ------------------------------------------------------------------ #

class TestIsolation:
    @pytest.mark.parametrize("where", ["form", "query"])
    def test_add_expense_submitted_user_id_is_ignored(
        self, auth_client, user_id, other_user_id, where
    ):
        if where == "form":
            response = auth_client.post(
                ADD_URL, data=form_data(user_id=str(other_user_id))
            )
        else:
            response = auth_client.post(
                ADD_URL, query_string={"user_id": other_user_id}, data=VALID
            )

        assert_saved(response)
        assert only_expense()["user_id"] == user_id

    def test_add_expense_appears_only_on_owners_profile(
        self, app, auth_client, other_user_id
    ):
        other_client = app.test_client()
        other_client.post(
            "/login",
            data={"email": "other@example.com", "password": "otherpass123"},
        )

        auth_client.post(ADD_URL, data=form_data(description="only-mine"))
        mine = get_page(auth_client, "/profile")
        theirs = get_page(other_client, "/profile")

        assert [row[1] for row in mine.rows] == ["only-mine"]
        assert theirs.rows == []
        assert theirs.stats == ("₹0.00", "0", "—")
        assert "only-mine" not in theirs.html


# ------------------------------------------------------------------ #
# Profile page link                                                   #
# ------------------------------------------------------------------ #

class TestProfileLink:
    def test_profile_has_add_expense_link_in_user_card(self, auth_client):
        page = get_page(auth_client, "/profile")
        links = page.links("Add expense")

        assert len(links) == 1, "Expected one 'Add expense' link"
        assert links[0].attrs.get("href") == ADD_URL
        order = list(page.root.walk())
        heading = next(n for n in order if n.tag == "h1")
        first_form = next(n for n in order if n.tag == "form")
        assert order.index(heading) < order.index(links[0]), (
            "The link belongs in the user card, after the name heading"
        )
        assert order.index(links[0]) < order.index(first_form), (
            "The link belongs in the user card, above the date filter"
        )

    def test_profile_add_expense_link_opens_the_form(self, auth_client):
        href = get_page(auth_client, "/profile").links("Add expense")[0].attrs[
            "href"
        ]

        page = get_page(auth_client, href)

        assert page.control("amount").tag == "input"


# ------------------------------------------------------------------ #
# Database helpers                                                    #
# ------------------------------------------------------------------ #

class TestDatabaseHelpers:
    def test_categories_are_the_seven_names_in_order(self):
        assert list(db.CATEGORIES) == CATEGORIES

    def test_create_expense_inserts_one_row_and_returns_its_id(
        self, other_user_id
    ):
        new_id = db.create_expense(
            other_user_id, 42.5, "Health", "2026-01-15", "vitamins"
        )

        assert only_expense() == {
            **only_expense(),
            "id": new_id,
            "user_id": other_user_id,
            "amount": 42.5,
            "category": "Health",
            "date": "2026-01-15",
            "description": "vitamins",
        }

    def test_create_expense_returns_a_distinct_id_each_time(
        self, other_user_id
    ):
        args = (other_user_id, 1.0, "Other", "2026-01-15", "same")

        ids = [db.create_expense(*args), db.create_expense(*args)]

        assert ids == [row["id"] for row in expense_rows()]
        assert ids[0] != ids[1]

    def test_create_expense_none_description_is_stored_as_null(
        self, other_user_id
    ):
        db.create_expense(other_user_id, 1.0, "Other", "2026-01-15", None)

        assert only_expense()["description"] is None

    def test_create_expense_treats_sql_as_plain_text(self, other_user_id):
        payload = "x'); DROP TABLE expenses;--"

        db.create_expense(other_user_id, 1.0, "Other", "2026-01-15", payload)

        assert only_expense()["description"] == payload

    def test_create_expense_unknown_user_raises_and_saves_nothing(self, app):
        with pytest.raises(sqlite3.IntegrityError):
            db.create_expense(999999, 1.0, "Other", "2026-01-15", None)

        assert expense_rows() == []

    def test_create_expense_closes_its_connection(
        self, other_user_id, monkeypatch
    ):
        opened = []
        real_get_db = db.get_db

        def tracking_get_db():
            conn = real_get_db()
            opened.append(conn)
            return conn

        monkeypatch.setattr(db, "get_db", tracking_get_db)

        db.create_expense(other_user_id, 1.0, "Other", "2026-01-15", None)

        assert opened, "create_expense must connect through get_db()"
        for conn in opened:
            with pytest.raises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")
