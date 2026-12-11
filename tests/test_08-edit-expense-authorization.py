"""Tests for editing an expense and the ownership check.

Spec: .claude/specs/08-edit-expense-authorization.md

`app` is never imported at module level: importing it creates and seeds the
database at database.db.DB_PATH, so DB_PATH is patched to a temporary file first.

Choices the spec does not spell out, fixed by these tests:
- A POST with missing fields gives 200 with an error, not 400.
- An Edit link's accessible name starts with "Edit" and holds the category, the
  amount as the table shows it and the date label; the rest of the wording is free.

Not covered here, check by hand: no horizontal scrolling on a narrow screen and
a visible keyboard focus style on every control and link.
"""

import re
import sys
import sqlite3
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import database.db as db  # noqa: E402

EMAIL = "owner@example.com"
PASSWORD = "testpass123"
OTHER_EMAIL = "intruder@example.com"
OTHER_PASSWORD = "otherpass123"
SUCCESS = "Expense updated."
DENIED = "You don't have access to this action."
CREATED_AT = "2020-01-02 03:04:05"
CATEGORIES = [
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
]
FIELDS = ["amount", "category", "date", "description"]
ORIGINAL = {
    "amount": 250.0,
    "category": "Food",
    "date": "2025-12-08",
    "description": "team lunch",
}
# Every field differs from ORIGINAL.
CHANGED = {
    "amount": "99.50",
    "category": "Transport",
    "date": "2025-11-20",
    "description": "cab home",
}


# ------------------------------------------------------------------ #
# Fixtures and data helpers                                           #
# ------------------------------------------------------------------ #

def run_sql(sql, params=()):
    """Run one statement on a fresh connection and return the rows as dicts."""
    conn = db.get_db()
    try:
        with conn:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))

    from app import app as flask_app  # only after DB_PATH is patched

    flask_app.config.update({"TESTING": True, "SECRET_KEY": "test-secret"})
    db.init_db()  # app is imported once per run, so set up each database here
    # The first import of app seeds demo data; every test starts empty.
    run_sql("DELETE FROM expenses")
    run_sql("DELETE FROM users")
    yield flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(client):
    """A logged-in user with no expenses."""
    client.post(
        "/register",
        data={"name": "Expense Owner", "email": EMAIL, "password": PASSWORD},
    )
    response = client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 302, "Fixture login failed"
    return client


@pytest.fixture
def user_id(auth_client):
    return db.get_user_by_email(EMAIL)["id"]


@pytest.fixture
def other_user_id(app):
    return db.create_user("Other Person", OTHER_EMAIL, OTHER_PASSWORD)


@pytest.fixture
def other_client(app, other_user_id):
    """A second signed-in user, who owns none of the first user's expenses."""
    client = app.test_client()
    response = client.post(
        "/login", data={"email": OTHER_EMAIL, "password": OTHER_PASSWORD}
    )
    assert response.status_code == 302, "Fixture login failed"
    return client


def add_expense(owner_id, **changes):
    """Insert ORIGINAL with the given changes and a fixed created_at."""
    expense_id = db.create_expense(owner_id, **{**ORIGINAL, **changes})
    run_sql(
        "UPDATE expenses SET created_at = ? WHERE id = ?",
        (CREATED_AT, expense_id),
    )
    return expense_id


@pytest.fixture
def expense_id(user_id):
    return add_expense(user_id)


def expense_rows():
    return run_sql("SELECT * FROM expenses ORDER BY id")


def stored(expense_id):
    rows = run_sql("SELECT * FROM expenses WHERE id = ?", (expense_id,))
    assert len(rows) == 1, f"Expense {expense_id} should exist"
    return rows[0]


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


def form_data(**changes):
    """CHANGED with the given fields replaced; a value of None omits the field."""
    data = {**CHANGED, **changes}
    return {name: value for name, value in data.items() if value is not None}


def flashed(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get("_flashes", [])]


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

    @property
    def main(self):
        """The page content, without the navbar and footer."""
        found = self.root.find_all("main")
        assert len(found) == 1, "Expected the <main> element from base.html"
        return found[0]

    def main_links(self, href):
        return [a for a in self.main.find_all("a") if a.attrs.get("href") == href]

    @property
    def stylesheets(self):
        return [n.attrs.get("href", "") for n in self.root.find_all("link")]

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

    @property
    def values(self):
        return {name: self.value(name) for name in FIELDS}

    @property
    def form(self):
        node = self.control("amount").parent
        while node.tag != "form":
            assert node.parent is not None, "Amount must be inside a form"
            node = node.parent
        return node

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
    def table(self):
        return self._section("Recent transactions").find_all("table")[0]

    @property
    def cell_rows(self):
        """The cells of each transaction row (not the empty-state row)."""
        body = self.table.find_all("tbody")[0]
        rows = [tr.find_all("td") for tr in body.find_all("tr")]
        rows = [cells for cells in rows if len(cells) > 1]
        for cells in rows:
            assert len(cells) == 5, f"Expected five columns, got {len(cells)}"
        return rows

    @property
    def rows(self):
        """Transaction rows as (date, description, category, amount)."""
        return [
            (
                cells[0].find_all("time")[0].attrs["datetime"],
                cells[1].text,
                cells[2].text,
                cells[3].text,
            )
            for cells in self.cell_rows
        ]

    @property
    def edit_links(self):
        """The Edit link in the last cell of each transaction row."""
        links = []
        for cells in self.cell_rows:
            found = [
                a for a in cells[4].find_all("a")
                if urlsplit(a.attrs.get("href", "")).path.endswith("/edit")
            ]
            assert len(found) == 1, "Expected one edit link in the actions column"
            links.append(found[0])
        return links

    def accessible_name(self, node):
        ids = node.attrs.get("aria-labelledby", "").split()
        if ids:
            by_id = {
                n.attrs["id"]: n for n in self.root.walk() if "id" in n.attrs
            }
            return " ".join(by_id[i].text for i in ids if i in by_id)
        return node.attrs.get("aria-label") or node.text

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


def assert_rejected(client, expense_id, data):
    """The form comes back with a message and nothing changes."""
    before = expense_rows()

    response = client.post(edit_url(expense_id), data=data)

    assert response.status_code == 200, (
        f"Invalid input must give 200, got {response.status_code}"
    )
    page = Page(response)
    assert len(page.alerts) == 1 and page.alerts[0], "Expected one error message"
    assert expense_rows() == before, "Invalid input must change nothing"
    assert SUCCESS not in flashed(client)
    return page


def assert_forbidden(response):
    assert response.status_code == 403, (
        f"Expected 403, got {response.status_code}"
    )
    page = Page(response)
    assert DENIED in page.main.text, "Expected the access message"
    return page


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize("method, data", [
        ("GET", None),
        ("POST", CHANGED),
        ("POST", {}),
        ("POST", {**CHANGED, "amount": "abc"}),
    ], ids=["get", "valid-post", "empty-post", "invalid-post"])
    def test_edit_signed_out_redirects_to_login_and_changes_nothing(
        self, app, other_user_id, method, data
    ):
        target = add_expense(other_user_id)
        before = expense_rows()

        response = app.test_client().open(
            edit_url(target), method=method, data=data
        )

        assert_redirects_to(response, "/login")
        assert expense_rows() == before

    @pytest.mark.parametrize("missing_id", ["999999", "99999999999999999999"])
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_edit_signed_out_missing_id_redirects_instead_of_404(
        self, client, method, missing_id
    ):
        response = client.open(edit_url(missing_id), method=method)

        assert_redirects_to(response, "/login")

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_edit_after_logout_redirects_to_login(
        self, auth_client, expense_id, method
    ):
        auth_client.get("/logout")
        before = expense_rows()

        response = auth_client.open(
            edit_url(expense_id), method=method, data=CHANGED
        )

        assert_redirects_to(response, "/login")
        assert expense_rows() == before

    @pytest.mark.parametrize("exists", [True, False],
                             ids=["existing-id", "missing-id"])
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_edit_deleted_session_user_clears_session_and_redirects(
        self, client, other_user_id, method, exists
    ):
        target = add_expense(other_user_id) if exists else 999999
        before = expense_rows()
        with client.session_transaction() as session:
            session["user_id"] = 999999

        response = client.open(edit_url(target), method=method, data=CHANGED)

        assert_redirects_to(response, "/login")
        assert expense_rows() == before
        with client.session_transaction() as session:
            assert "user_id" not in session, "The stale session must be cleared"

    @pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
    def test_edit_unsupported_method_returns_405(
        self, auth_client, expense_id, method
    ):
        before = expense_rows()

        response = auth_client.open(
            edit_url(expense_id), method=method, data=CHANGED
        )

        assert response.status_code == 405
        assert expense_rows() == before


# ------------------------------------------------------------------ #
# Ownership and missing expenses                                      #
# ------------------------------------------------------------------ #

class TestOwnership:
    def test_edit_get_other_users_expense_returns_403(
        self, other_client, expense_id
    ):
        assert_forbidden(other_client.get(edit_url(expense_id)))

    @pytest.mark.parametrize("data", [
        CHANGED,
        {},
        {**CHANGED, "amount": "abc"},
        {**CHANGED, "category": "Travel"},
    ], ids=["valid", "empty", "bad-amount", "bad-category"])
    def test_edit_post_other_users_expense_returns_403_before_validating(
        self, other_client, expense_id, data
    ):
        before = expense_rows()

        page = assert_forbidden(
            other_client.post(edit_url(expense_id), data=data)
        )

        assert page.alerts == [] or page.alerts == [DENIED], (
            "No validation error may appear"
        )
        assert expense_rows() == before, "Another user's expense must not change"
        assert SUCCESS not in flashed(other_client)

    def test_edit_post_forged_owner_id_still_returns_403(
        self, other_client, user_id, expense_id
    ):
        before = expense_rows()

        response = other_client.post(
            edit_url(expense_id),
            query_string={"user_id": user_id},
            data=form_data(user_id=str(user_id), id=str(expense_id)),
        )

        assert_forbidden(response)
        assert expense_rows() == before

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_edit_403_page_reveals_nothing_about_the_expense(
        self, other_client, user_id, method
    ):
        target = add_expense(
            user_id, amount=4321.09, category="Entertainment",
            date="2025-03-17", description="zebra secret note",
        )

        page = assert_forbidden(
            other_client.open(edit_url(target), method=method, data={})
        )

        for secret in ("4321.09", "4,321.09", "Entertainment", "2025-03-17",
                       "17 Mar 2025", "zebra secret note", "Expense Owner",
                       EMAIL):
            assert secret not in page.html, f"403 page leaks {secret!r}"
        names = [n.attrs.get("name") for n in page.root.walk()]
        assert not set(names) & set(FIELDS), "403 page must not show the form"

    def test_edit_403_page_extends_base_and_links_to_profile(
        self, other_client, expense_id
    ):
        page = assert_forbidden(other_client.get(edit_url(expense_id)))

        assert "/static/css/style.css" in page.stylesheets
        assert page.main_links("/profile"), "Expected a link back to the profile"

    @pytest.mark.parametrize("missing_id", [
        "0",
        "999999",
        "9223372036854775807",
        "9223372036854775808",
        "99999999999999999999",
        "9" * 100,
    ], ids=["zero", "unused", "int64-max", "int64-max-plus-1", "20-digits",
            "100-digits"])
    @pytest.mark.parametrize("method, data", [
        ("GET", None),
        ("POST", CHANGED),
        ("POST", {}),
    ], ids=["get", "valid-post", "empty-post"])
    def test_edit_missing_expense_returns_404(
        self, auth_client, expense_id, method, data, missing_id
    ):
        before = expense_rows()

        response = auth_client.open(
            edit_url(missing_id), method=method, data=data
        )

        assert response.status_code == 404
        assert expense_rows() == before

    @pytest.mark.parametrize("bad_id", ["-1", "abc", "1.5", "1 OR 1=1"])
    def test_edit_non_integer_id_returns_404(
        self, auth_client, expense_id, bad_id
    ):
        before = expense_rows()

        response = auth_client.post(edit_url(bad_id), data=CHANGED)

        assert response.status_code == 404
        assert expense_rows() == before

    def test_edit_post_when_no_row_changes_returns_404(
        self, auth_client, expense_id
    ):
        # The trigger makes SQLite skip the update, so zero rows change.
        run_sql(
            "CREATE TRIGGER skip_update BEFORE UPDATE ON expenses "
            "BEGIN SELECT RAISE(IGNORE); END"
        )
        before = expense_rows()

        response = auth_client.post(edit_url(expense_id), data=CHANGED)

        assert response.status_code == 404
        assert expense_rows() == before
        assert SUCCESS not in flashed(auth_client)


# ------------------------------------------------------------------ #
# The form                                                            #
# ------------------------------------------------------------------ #

class TestForm:
    def test_edit_form_opens_with_saved_values(self, auth_client, expense_id):
        page = get_page(auth_client, edit_url(expense_id))

        assert page.values == {
            "amount": "250.00",
            "category": "Food",
            "date": "2025-12-08",
            "description": "team lunch",
        }
        assert page.alerts == [], "A fresh form has no error"

    @pytest.mark.parametrize("amount, shown", [
        (0.01, "0.01"),
        (5.0, "5.00"),
        (12.5, "12.50"),
        (1234.5, "1234.50"),
        (10_000_000.0, "10000000.00"),
    ])
    def test_edit_form_amount_has_two_decimals_and_no_separator(
        self, auth_client, user_id, amount, shown
    ):
        target = add_expense(user_id, amount=amount)

        page = get_page(auth_client, edit_url(target))

        assert page.value("amount") == shown

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_edit_form_selects_the_saved_category(
        self, auth_client, user_id, category
    ):
        target = add_expense(user_id, category=category)

        page = get_page(auth_client, edit_url(target))

        assert page.value("category") == category

    def test_edit_form_null_description_is_an_empty_field(
        self, auth_client, user_id
    ):
        target = add_expense(user_id, description=None)

        page = get_page(auth_client, edit_url(target))

        assert page.value("description") == ""

    def test_edit_form_shows_markup_and_quotes_as_plain_text(
        self, auth_client, user_id
    ):
        payload = (
            "\"></textarea><script>alert(1)</script> <b>'q' & \"d\"</b>"
        )
        target = add_expense(user_id, description=payload)

        page = get_page(auth_client, edit_url(target))

        assert "<script>alert(1)</script>" not in page.html
        assert "<b>" not in page.html
        assert page.value("description") == payload

    def test_edit_form_posts_to_its_own_expense(self, auth_client, expense_id):
        page = get_page(auth_client, edit_url(expense_id))
        form = page.form

        assert form.attrs.get("method", "").lower() == "post"
        assert form.attrs.get("action") == edit_url(expense_id)
        for name in FIELDS:
            assert page.control(name) in list(form.walk()), f"{name} not in form"
        assert [b.text for b in form.find_all("button")] == ["Save changes"]

    def test_edit_form_has_cancel_link_to_profile(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, edit_url(expense_id))

        links = [a for a in page.main.find_all("a") if a.text == "Cancel"]

        assert len(links) == 1, "Expected one Cancel link"
        assert links[0].attrs.get("href") == "/profile"

    def test_edit_form_controls_match_the_add_form(
        self, auth_client, expense_id
    ):
        add = get_page(auth_client, "/expenses/add")
        edit = get_page(auth_client, edit_url(expense_id))

        for name in FIELDS:
            expected, actual = add.control(name), edit.control(name)
            assert actual.tag == expected.tag, f"{name} uses a different element"
            assert (
                {k: v for k, v in actual.attrs.items() if k != "value"}
                == {k: v for k, v in expected.attrs.items() if k != "value"}
            ), f"{name} attributes differ from the add form"
        options = [
            [(o.attrs.get("value"), o.text)
             for o in page.control("category").find_all("option")]
            for page in (add, edit)
        ]
        assert options[0] == options[1]

    @pytest.mark.parametrize("name", FIELDS)
    def test_edit_form_controls_have_visible_labels(
        self, auth_client, expense_id, name
    ):
        page = get_page(auth_client, edit_url(expense_id))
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
    def test_edit_page_extends_base_and_uses_add_form_styles(
        self, auth_client, expense_id, data
    ):
        if data is None:
            page = get_page(auth_client, edit_url(expense_id))
        else:
            page = Page(auth_client.post(edit_url(expense_id), data=data))

        assert "/static/css/style.css" in page.stylesheets
        assert "/static/css/add_expense.css" in page.stylesheets
        assert page.root.find_all("style") == []
        assert [n.tag for n in page.root.walk() if "style" in n.attrs] == []

    def test_edit_get_with_query_values_changes_nothing(
        self, auth_client, expense_id
    ):
        before = expense_rows()

        response = auth_client.get(edit_url(expense_id), query_string=CHANGED)

        assert response.status_code == 200
        assert expense_rows() == before, "GET must never change an expense"
        assert Page(response).value("description") == "team lunch"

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
    def test_edit_valid_post_updates_the_row_and_redirects(
        self, auth_client, expense_id
    ):
        before = stored(expense_id)

        response = auth_client.post(edit_url(expense_id), data=CHANGED)

        assert_redirects_to(response, "/profile")
        assert stored(expense_id) == {
            **before,
            "amount": 99.5,
            "category": "Transport",
            "date": "2025-11-20",
            "description": "cab home",
        }, "Only the four form fields may change; created_at must stay"
        assert len(expense_rows()) == 1

    def test_edit_valid_post_changes_only_that_expense(
        self, auth_client, user_id, other_user_id, expense_id
    ):
        mine = add_expense(user_id)
        theirs = add_expense(other_user_id)
        untouched = [stored(mine), stored(theirs)]

        auth_client.post(edit_url(expense_id), data=CHANGED)

        assert [stored(mine), stored(theirs)] == untouched
        assert len(expense_rows()) == 3

    def test_edit_success_message_is_shown_once_on_profile(
        self, auth_client, expense_id
    ):
        response = auth_client.post(
            edit_url(expense_id), data=CHANGED, follow_redirects=True
        )
        page = Page(response)

        assert response.status_code == 200
        assert response.request.path == "/profile"
        assert page.html.count(SUCCESS) == 1
        assert SUCCESS not in get_page(auth_client, "/profile").html

    def test_edit_updates_total_list_and_category_breakdown(
        self, auth_client, user_id
    ):
        target = add_expense(
            user_id, amount=100.0, category="Food", date="2025-12-01",
            description="dinner",
        )
        add_expense(
            user_id, amount=50.0, category="Bills", date="2025-12-05",
            description="power",
        )
        assert get_page(auth_client, "/profile").stats == (
            "₹150.00", "2", "Food"
        )

        auth_client.post(edit_url(target), data={
            "amount": "20.25", "category": "Health", "date": "2025-12-09",
            "description": "vitamins",
        })
        page = get_page(auth_client, "/profile")

        assert page.stats == ("₹70.25", "2", "Bills")
        assert page.rows == [
            ("2025-12-09", "vitamins", "Health", "₹20.25"),
            ("2025-12-05", "power", "Bills", "₹50.00"),
        ]
        assert page.categories == {"Bills": "₹50.00", "Health": "₹20.25"}

    @pytest.mark.parametrize("description", ["team lunch", None],
                             ids=["with-description", "null-description"])
    def test_edit_saving_prefilled_values_unchanged_keeps_the_row(
        self, auth_client, user_id, description
    ):
        target = add_expense(user_id, amount=1234.5, description=description)
        before = stored(target)
        values = get_page(auth_client, edit_url(target)).values

        response = auth_client.post(edit_url(target), data=values)

        assert_redirects_to(response, "/profile")
        assert stored(target) == before

    @pytest.mark.parametrize("description", [None, "", "   ", " \r\n\t "],
                             ids=["omitted", "empty", "spaces", "whitespace"])
    def test_edit_clearing_description_stores_null_and_shows_dash(
        self, auth_client, expense_id, description
    ):
        response = auth_client.post(
            edit_url(expense_id), data=form_data(description=description)
        )

        assert_redirects_to(response, "/profile")
        assert stored(expense_id)["description"] is None
        assert get_page(auth_client, "/profile").rows[0][1] == "—"

    @pytest.mark.parametrize("raw, saved", [
        ("0.01", 0.01),
        ("12.340", 12.34),
        ("10000000", 10_000_000.0),
    ])
    def test_edit_boundary_amount_is_saved(
        self, auth_client, expense_id, raw, saved
    ):
        response = auth_client.post(
            edit_url(expense_id), data=form_data(amount=raw)
        )

        assert_redirects_to(response, "/profile")
        assert stored(expense_id)["amount"] == pytest.approx(saved, abs=0.001)

    def test_edit_todays_date_is_saved(self, auth_client, expense_id):
        today = date.today().isoformat()

        response = auth_client.post(
            edit_url(expense_id), data=form_data(date=today)
        )

        assert_redirects_to(response, "/profile")
        assert stored(expense_id)["date"] == today

    @pytest.mark.parametrize("sent, saved", [
        ("  padded note  ", "padded note"),
        ("a" * 200, "a" * 200),
        ("a" * 99 + "\r\n" + "b" * 100, "a" * 99 + "\n" + "b" * 100),
        ("x'); DROP TABLE expenses;--", "x'); DROP TABLE expenses;--"),
    ], ids=["stripped", "200-chars", "200-with-crlf", "sql"])
    def test_edit_description_is_saved(
        self, auth_client, expense_id, sent, saved
    ):
        response = auth_client.post(
            edit_url(expense_id), data=form_data(description=sent)
        )

        assert_redirects_to(response, "/profile")
        value = stored(expense_id)["description"]
        assert value.replace("\r\n", "\n") == saved

    @pytest.mark.parametrize("where", ["form", "query"])
    def test_edit_forged_id_and_user_id_have_no_effect(
        self, auth_client, user_id, other_user_id, expense_id, where
    ):
        victim = add_expense(other_user_id)
        victim_before = stored(victim)
        forged = {"id": str(victim), "user_id": str(other_user_id)}

        if where == "form":
            response = auth_client.post(
                edit_url(expense_id), data=form_data(**forged)
            )
        else:
            response = auth_client.post(
                edit_url(expense_id), query_string=forged, data=CHANGED
            )

        assert_redirects_to(response, "/profile")
        assert stored(victim) == victim_before
        assert stored(expense_id)["user_id"] == user_id
        assert stored(expense_id)["description"] == "cab home"
        assert len(expense_rows()) == 2


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

BAD_AMOUNTS = [
    "", "   ", "0", "-0.01", "-5", "abc", "₹100", "nan", "inf", "1e309",
    "10000000.01", "12.345", "1_000", "1,000", "1' OR '1'='1", "9" * 5000,
]
BAD_CATEGORIES = [
    "", "Travel", "food", "Food'; DROP TABLE expenses;--", "x" * 5000,
]
BAD_DATES = [
    "", "abc", "2026-02-30", "2025-13-01", "20251201", "15-01-2025",
    "2025/01/15", "2025-1-5", "2025-01-15T10:00:00", "9999-12-31",
]


def short_id(value):
    return repr(value) if len(value) < 40 else "very-long"


class TestValidation:
    @pytest.mark.parametrize("bad", BAD_AMOUNTS, ids=short_id)
    def test_edit_invalid_amount_shows_error_and_changes_nothing(
        self, auth_client, expense_id, bad
    ):
        assert_rejected(auth_client, expense_id, form_data(amount=bad))

    @pytest.mark.parametrize("bad", BAD_CATEGORIES, ids=short_id)
    def test_edit_invalid_category_shows_error_and_changes_nothing(
        self, auth_client, expense_id, bad
    ):
        assert_rejected(auth_client, expense_id, form_data(category=bad))

    @pytest.mark.parametrize("bad", BAD_DATES, ids=short_id)
    def test_edit_invalid_date_shows_error_and_changes_nothing(
        self, auth_client, expense_id, bad
    ):
        assert_rejected(auth_client, expense_id, form_data(date=bad))

    def test_edit_future_date_shows_error_and_changes_nothing(
        self, auth_client, expense_id
    ):
        future = (date.today() + timedelta(days=2)).isoformat()

        assert_rejected(auth_client, expense_id, form_data(date=future))

    @pytest.mark.parametrize("bad", [
        "a" * 201,
        "a" * 100 + "\r\n" + "b" * 100,
    ], ids=["201-chars", "201-with-crlf"])
    def test_edit_long_description_shows_error_and_changes_nothing(
        self, auth_client, expense_id, bad
    ):
        assert_rejected(auth_client, expense_id, form_data(description=bad))

    @pytest.mark.parametrize("field", ["amount", "category", "date"])
    def test_edit_missing_required_field_shows_error(
        self, auth_client, expense_id, field
    ):
        assert_rejected(auth_client, expense_id, form_data(**{field: None}))

    def test_edit_post_with_no_fields_shows_error(
        self, auth_client, expense_id
    ):
        assert_rejected(auth_client, expense_id, {})

    @pytest.mark.parametrize("field, bad", [
        ("amount", "abc"),
        ("amount", "12.345"),
        ("category", ""),
        ("date", "2026-02-30"),
        ("description", "a" * 201),
    ], ids=["amount-text", "amount-3dp", "no-category", "date-impossible",
            "description-long"])
    def test_edit_error_keeps_typed_values(
        self, auth_client, expense_id, field, bad
    ):
        data = form_data(**{field: bad})

        page = assert_rejected(auth_client, expense_id, data)

        assert page.values == data, "Show what was typed, not the saved values"
        assert page.form.attrs.get("action") == edit_url(expense_id)

    def test_edit_error_keeps_a_cleared_description_empty(
        self, auth_client, expense_id
    ):
        data = form_data(amount="0", description="")

        page = assert_rejected(auth_client, expense_id, data)

        assert page.value("description") == ""

    def test_edit_error_page_escapes_typed_markup(
        self, auth_client, expense_id
    ):
        payload = '"></textarea><script>alert(1)</script>' + "a" * 201

        page = assert_rejected(
            auth_client, expense_id, form_data(description=payload)
        )

        assert "<script>alert(1)</script>" not in page.html
        assert page.value("description") == payload


# ------------------------------------------------------------------ #
# Profile page                                                        #
# ------------------------------------------------------------------ #

class TestProfile:
    def test_profile_each_row_has_edit_link_for_its_expense(
        self, auth_client, user_id
    ):
        older = add_expense(user_id, date="2025-12-01", description="older")
        newer = add_expense(user_id, date="2025-12-05", description="newer")

        page = get_page(auth_client, "/profile")

        assert [a.attrs.get("href") for a in page.edit_links] == [
            edit_url(newer), edit_url(older),
        ]
        assert all(a.text.startswith("Edit") for a in page.edit_links)

    def test_profile_edit_link_opens_form_for_that_row(
        self, auth_client, user_id
    ):
        add_expense(user_id, date="2025-12-01", description="older")
        add_expense(user_id, date="2025-12-05", description="newer")
        profile = get_page(auth_client, "/profile")

        opened = [
            get_page(auth_client, a.attrs["href"]).value("description")
            for a in profile.edit_links
        ]

        assert opened == [row[1] for row in profile.rows]

    def test_profile_edit_links_have_distinct_descriptive_names(
        self, auth_client, user_id
    ):
        add_expense(user_id)
        add_expense(user_id, amount=1200.0, category="Bills",
                    date="2025-12-03")

        page = get_page(auth_client, "/profile")
        names = [page.accessible_name(a) for a in page.edit_links]

        assert len(set(names)) == 2, f"Names must tell rows apart: {names}"
        amounts = [row[3] for row in page.rows]  # as the table shows them
        expected = [
            ("Food", amounts[0], "8 Dec 2025"),
            ("Bills", amounts[1], "3 Dec 2025"),
        ]
        for name, parts in zip(names, expected):
            assert name.startswith("Edit"), name
            for part in parts:
                assert part in name, f"{part!r} missing from {name!r}"

    def test_profile_table_has_five_column_headers(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, "/profile")

        assert len(page.table.find_all("th")) == 5

    def test_profile_empty_state_spans_five_columns(self, auth_client):
        page = get_page(auth_client, "/profile")

        cells = page.table.find_all("tbody")[0].find_all("td")

        assert len(cells) == 1, "Expected only the empty-state cell"
        assert cells[0].attrs.get("colspan") == "5"


# ------------------------------------------------------------------ #
# Database helpers                                                    #
# ------------------------------------------------------------------ #

NEW_VALUES = (99.5, "Transport", "2025-11-20", "cab home")


class TestDatabaseHelpers:
    @pytest.fixture
    def owned(self, other_user_id):
        """(expense id, owner id) without going through any route."""
        return add_expense(other_user_id), other_user_id

    def test_get_expense_by_id_returns_the_owners_fields(self, owned):
        expense_id, owner_id = owned

        row = db.get_expense_by_id(expense_id, owner_id)

        assert dict(row) == {"id": expense_id, **ORIGINAL}

    def test_get_expense_by_id_wrong_owner_or_id_returns_none(self, owned):
        expense_id, owner_id = owned

        assert db.get_expense_by_id(expense_id, owner_id + 1) is None
        assert db.get_expense_by_id(expense_id + 1, owner_id) is None

    def test_expense_exists_ignores_the_owner(self, owned):
        expense_id, _ = owned

        assert db.expense_exists(expense_id) is True
        assert db.expense_exists(expense_id + 1) is False

    def test_update_expense_owner_updates_row_and_returns_true(self, owned):
        expense_id, owner_id = owned
        before = stored(expense_id)

        changed = db.update_expense(expense_id, owner_id, *NEW_VALUES)

        assert changed is True
        assert stored(expense_id) == {
            **before,
            "amount": 99.5,
            "category": "Transport",
            "date": "2025-11-20",
            "description": "cab home",
        }

    def test_update_expense_none_description_is_stored_as_null(self, owned):
        expense_id, owner_id = owned

        db.update_expense(expense_id, owner_id, 1.0, "Other", "2025-01-01", None)

        assert stored(expense_id)["description"] is None

    @pytest.mark.parametrize("id_offset, owner_offset", [(0, 1), (1, 0)],
                             ids=["wrong-owner", "wrong-id"])
    def test_update_expense_no_match_returns_false_and_changes_nothing(
        self, owned, id_offset, owner_offset
    ):
        expense_id, owner_id = owned
        before = expense_rows()

        changed = db.update_expense(
            expense_id + id_offset, owner_id + owner_offset, *NEW_VALUES
        )

        assert changed is False
        assert expense_rows() == before

    def test_update_expense_closes_its_connection(self, owned, monkeypatch):
        expense_id, owner_id = owned
        opened = []
        real_get_db = db.get_db

        def tracking_get_db():
            conn = real_get_db()
            opened.append(conn)
            return conn

        monkeypatch.setattr(db, "get_db", tracking_get_db)

        db.update_expense(expense_id, owner_id, *NEW_VALUES)

        assert opened, "update_expense must connect through get_db()"
        for conn in opened:
            with pytest.raises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_get_recent_expenses_includes_the_id(self, owned):
        expense_id, owner_id = owned

        rows = db.get_recent_expenses(owner_id)

        assert [row["id"] for row in rows] == [expense_id]
