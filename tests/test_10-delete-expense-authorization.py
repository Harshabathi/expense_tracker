"""Tests for deleting an expense and the ownership check.

Spec: .claude/specs/10-delete-expense-authorization.md

`app` is never imported at module level: importing it creates and seeds the
database at database.db.DB_PATH, so DB_PATH is patched to a temporary file first.

Choices the spec does not spell out, fixed by these tests:
- A Delete link's accessible name starts with "Delete" and holds the category,
  the amount as the table shows it and the date label; the rest of the wording
  is free.
- "Cannot be undone" may also be written "can't be undone".
- HEAD on the delete URL answers like GET and, like GET, deletes nothing.

Not covered here, check by hand: no horizontal scrolling on a narrow screen,
both actions usable in the mobile layout and a visible keyboard focus style on
every control and link.
"""

import re
import runpy
import sqlite3
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from flask import Flask

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import database.db as db  # noqa: E402

EMAIL = "owner@example.com"
PASSWORD = "testpass123"
OTHER_EMAIL = "intruder@example.com"
OTHER_PASSWORD = "otherpass123"
SUCCESS = "Expense deleted."
DENIED = "You don't have access to this action."
ORIGINAL = {
    "amount": 250.0,
    "category": "Food",
    "date": "2025-12-08",
    "description": "team lunch",
}
MISSING_IDS = [
    "0",
    "999999",
    "9223372036854775807",
    "9223372036854775808",
    "99999999999999999999",
    "9" * 100,
]
MISSING_LABELS = [
    "zero", "unused", "int64-max", "int64-max-plus-1", "20-digits",
    "100-digits",
]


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
    """Insert ORIGINAL with the given changes."""
    return db.create_expense(owner_id, **{**ORIGINAL, **changes})


@pytest.fixture
def expense_id(user_id):
    return add_expense(user_id)


def expense_rows():
    return run_sql("SELECT * FROM expenses ORDER BY id")


def expense_ids():
    return [row["id"] for row in expense_rows()]


def delete_url(expense_id):
    return f"/expenses/{expense_id}/delete"


def flashed(client):
    """Pending flash messages as (category, message) tuples."""
    with client.session_transaction() as session:
        return [tuple(flash) for flash in session.get("_flashes", [])]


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

    @property
    def form(self):
        """The only form in the page content."""
        forms = self.main.find_all("form")
        assert len(forms) == 1, f"Expected one form, got {len(forms)}"
        return forms[0]

    def accessible_name(self, node):
        ids = node.attrs.get("aria-labelledby", "").split()
        if ids:
            by_id = {
                n.attrs["id"]: n for n in self.root.walk() if "id" in n.attrs
            }
            return " ".join(by_id[i].text for i in ids if i in by_id)
        return node.attrs.get("aria-label") or node.text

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
        """Transaction rows as (date, description, category, amount) text."""
        return [tuple(cell.text for cell in cells[:4]) for cells in self.cell_rows]

    def action_links(self, action):
        """The link ending in /<action> in the last cell of each row."""
        links = []
        for cells in self.cell_rows:
            found = [
                a for a in cells[4].find_all("a")
                if urlsplit(a.attrs.get("href", "")).path.endswith(f"/{action}")
            ]
            assert len(found) == 1, (
                f"Expected one {action} link in the actions column"
            )
            links.append(found[0])
        return links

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
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_signed_out_redirects_to_login_and_deletes_nothing(
        self, app, other_user_id, method
    ):
        target = add_expense(other_user_id)
        before = expense_rows()

        response = app.test_client().open(delete_url(target), method=method)

        assert_redirects_to(response, "/login")
        assert expense_rows() == before, "A signed-out request must not delete"

    def test_delete_signed_out_head_deletes_nothing(self, app, other_user_id):
        target = add_expense(other_user_id)
        before = expense_rows()

        response = app.test_client().head(delete_url(target))

        assert_redirects_to(response, "/login")
        assert expense_rows() == before

    @pytest.mark.parametrize("missing_id", ["999999", "99999999999999999999"])
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_signed_out_missing_id_redirects_instead_of_404(
        self, client, method, missing_id
    ):
        response = client.open(delete_url(missing_id), method=method)

        assert_redirects_to(response, "/login")

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_after_logout_redirects_to_login(
        self, auth_client, expense_id, method
    ):
        auth_client.get("/logout")
        before = expense_rows()

        response = auth_client.open(delete_url(expense_id), method=method)

        assert_redirects_to(response, "/login")
        assert expense_rows() == before

    @pytest.mark.parametrize("exists", [True, False],
                             ids=["existing-id", "missing-id"])
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_deleted_session_user_clears_session_and_redirects(
        self, client, other_user_id, method, exists
    ):
        target = add_expense(other_user_id) if exists else 999999
        before = expense_rows()
        with client.session_transaction() as session:
            session["user_id"] = 999999

        response = client.open(delete_url(target), method=method)

        assert_redirects_to(response, "/login")
        assert expense_rows() == before
        with client.session_transaction() as session:
            assert "user_id" not in session, "The stale session must be cleared"

    @pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
    def test_delete_unsupported_method_returns_405_and_deletes_nothing(
        self, auth_client, expense_id, method
    ):
        before = expense_rows()

        response = auth_client.open(delete_url(expense_id), method=method)

        assert response.status_code == 405
        assert expense_rows() == before


# ------------------------------------------------------------------ #
# Delete links on the profile page                                    #
# ------------------------------------------------------------------ #

class TestProfileLinks:
    def test_profile_each_row_has_delete_link_for_its_expense(
        self, auth_client, user_id
    ):
        older = add_expense(user_id, date="2025-12-01", description="older")
        newer = add_expense(user_id, date="2025-12-05", description="newer")

        page = get_page(auth_client, "/profile")
        links = page.action_links("delete")

        assert [a.attrs.get("href") for a in links] == [
            delete_url(newer), delete_url(older),
        ]
        assert all(a.text.startswith("Delete") for a in links)

    def test_profile_delete_link_sits_beside_edit_link(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, "/profile")

        hrefs = [
            a.attrs.get("href") for a in page.cell_rows[0][4].find_all("a")
        ]

        assert hrefs == [f"/expenses/{expense_id}/edit", delete_url(expense_id)]

    def test_profile_delete_link_opens_confirmation_for_that_row(
        self, auth_client, user_id
    ):
        add_expense(user_id, date="2025-12-01", description="older note")
        add_expense(user_id, date="2025-12-05", description="newer note")
        profile = get_page(auth_client, "/profile")
        descriptions = [row[1] for row in profile.rows]

        for link, shown in zip(profile.action_links("delete"), descriptions):
            page = get_page(auth_client, link.attrs["href"])
            assert shown in page.main.text
            for other in set(descriptions) - {shown}:
                assert other not in page.main.text, "Wrong expense shown"

    def test_profile_delete_links_have_distinct_descriptive_names(
        self, auth_client, user_id
    ):
        add_expense(user_id)
        add_expense(user_id, amount=1200.0, category="Bills",
                    date="2025-12-03")

        page = get_page(auth_client, "/profile")
        names = [
            page.accessible_name(a) for a in page.action_links("delete")
        ]

        assert len(set(names)) == 2, f"Names must tell rows apart: {names}"
        amounts = [row[3] for row in page.rows]  # as the table shows them
        expected = [
            ("Food", amounts[0], "8 Dec 2025"),
            ("Bills", amounts[1], "3 Dec 2025"),
        ]
        for name, parts in zip(names, expected):
            assert name.startswith("Delete"), name
            for part in parts:
                assert part in name, f"{part!r} missing from {name!r}"

    def test_profile_with_no_expenses_has_no_delete_link(self, auth_client):
        page = get_page(auth_client, "/profile")

        hrefs = [a.attrs.get("href", "") for a in page.main.find_all("a")]

        assert [h for h in hrefs if h.endswith("/delete")] == []

    def test_profile_stylesheet_uses_danger_variable(self):
        css = (PROJECT_ROOT / "static" / "css" / "profile.css").read_text(
            encoding="utf-8"
        )

        assert "var(--danger)" in css, "The delete link must use --danger"


# ------------------------------------------------------------------ #
# Confirmation page                                                   #
# ------------------------------------------------------------------ #

class TestConfirmationPage:
    def test_delete_confirmation_shows_saved_values(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, delete_url(expense_id))

        for value in ("₹250.00", "Food", "8 Dec 2025", "team lunch"):
            assert value in page.main.text, f"{value!r} missing"

    @pytest.mark.parametrize("changes", [
        {"amount": 0.01, "category": "Health", "date": "2025-01-01"},
        {"amount": 1234.5, "category": "Bills", "date": "2025-03-17"},
        {"amount": 10_000_000.0, "category": "Shopping", "date": "2024-02-29"},
    ], ids=["smallest", "thousands", "largest"])
    def test_delete_confirmation_formats_values_like_profile(
        self, auth_client, user_id, changes
    ):
        target = add_expense(user_id, **changes)
        row = get_page(auth_client, "/profile").rows[0]

        page = get_page(auth_client, delete_url(target))

        for value in row:
            assert value in page.main.text, f"{value!r} missing"

    def test_delete_confirmation_null_description_shows_dash(
        self, auth_client, user_id
    ):
        target = add_expense(user_id, description=None)

        page = get_page(auth_client, delete_url(target))

        assert "—" in page.main.text
        assert "None" not in page.main.text

    def test_delete_confirmation_says_it_cannot_be_undone(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, delete_url(expense_id))

        assert re.search(
            r"(cannot|can['’]t) be undone", page.main.text, re.IGNORECASE
        )

    def test_delete_confirmation_form_posts_to_its_own_expense(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, delete_url(expense_id))
        form = page.form

        assert form.attrs.get("method", "").lower() == "post"
        assert form.attrs.get("action") == delete_url(expense_id)
        assert [b.text for b in form.find_all("button")] == ["Delete expense"]
        button = form.find_all("button")[0]
        assert button.attrs.get("type", "submit") == "submit"

    def test_delete_confirmation_has_cancel_link_to_profile(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, delete_url(expense_id))

        links = [a for a in page.main.find_all("a") if a.text == "Cancel"]

        assert len(links) == 1, "Expected one Cancel link"
        assert links[0].attrs.get("href") == "/profile"

    def test_delete_confirmation_cancel_changes_nothing(
        self, auth_client, expense_id
    ):
        profile_before = get_page(auth_client, "/profile")
        before = expense_rows()
        page = get_page(auth_client, delete_url(expense_id))
        cancel = [a for a in page.main.find_all("a") if a.text == "Cancel"][0]

        profile_after = get_page(auth_client, cancel.attrs["href"])

        assert expense_rows() == before
        assert profile_after.rows == profile_before.rows
        assert profile_after.stats == profile_before.stats
        assert SUCCESS not in profile_after.html

    def test_delete_confirmation_extends_base_without_inline_code(
        self, auth_client, expense_id
    ):
        page = get_page(auth_client, delete_url(expense_id))

        assert "/static/css/style.css" in page.stylesheets
        assert "/static/css/add_expense.css" in page.stylesheets
        assert page.root.find_all("style") == []
        assert [n.tag for n in page.root.walk() if "style" in n.attrs] == []
        assert page.main.find_all("script") == [], "No JavaScript is needed"

    def test_delete_open_and_refresh_delete_nothing(
        self, auth_client, expense_id
    ):
        before = expense_rows()

        get_page(auth_client, delete_url(expense_id))
        get_page(auth_client, delete_url(expense_id))

        assert expense_rows() == before, "GET must never delete"
        assert flashed(auth_client) == []

    def test_delete_get_with_query_values_deletes_nothing(
        self, auth_client, user_id, expense_id
    ):
        before = expense_rows()

        response = auth_client.get(
            delete_url(expense_id),
            query_string={
                "id": expense_id, "user_id": user_id, "_method": "POST",
                "confirm": "yes",
            },
        )

        assert response.status_code == 200
        assert expense_rows() == before

    def test_delete_head_request_deletes_nothing(
        self, auth_client, expense_id
    ):
        before = expense_rows()

        response = auth_client.head(delete_url(expense_id))

        assert response.status_code == 200
        assert expense_rows() == before, "HEAD must never delete"
        assert flashed(auth_client) == []

    @pytest.mark.parametrize("filename", ["add_expense.css", "profile.css"])
    def test_stylesheet_has_no_hardcoded_hex_colours(self, filename):
        css = (PROJECT_ROOT / "static" / "css" / filename).read_text(
            encoding="utf-8"
        )

        found = re.findall(r":[^;{}]*?(#[0-9a-fA-F]{3,8})\b", css)

        assert found == [], f"Use CSS variables instead of {found}"

    def test_delete_description_with_html_is_shown_as_plain_text(
        self, auth_client, user_id
    ):
        payload = (
            "\"'><script>alert(1)</script> <img src=x onerror=alert(2)> & done"
        )
        target = add_expense(user_id, description=payload)

        confirmation = get_page(auth_client, delete_url(target))
        profile = get_page(auth_client, "/profile")

        assert payload in confirmation.main.text
        assert profile.rows[0][1] == payload
        for page in (confirmation, profile):
            assert "<script>alert(1)</script>" not in page.html
            assert page.main.find_all("img") == []
            assert [
                n.tag for n in page.main.walk() if "onerror" in n.attrs
            ] == []


# ------------------------------------------------------------------ #
# Confirming the delete                                               #
# ------------------------------------------------------------------ #

class TestDelete:
    def test_delete_post_removes_the_row_and_redirects(
        self, auth_client, expense_id
    ):
        response = auth_client.post(delete_url(expense_id))

        assert_redirects_to(response, "/profile")
        assert expense_rows() == []

    def test_delete_post_flashes_success_category(
        self, auth_client, expense_id
    ):
        auth_client.post(delete_url(expense_id))

        assert flashed(auth_client) == [("success", SUCCESS)]

    def test_delete_success_message_is_shown_once_on_profile(
        self, auth_client, expense_id
    ):
        response = auth_client.post(
            delete_url(expense_id), follow_redirects=True
        )
        page = Page(response)

        assert response.status_code == 200
        assert response.request.path == "/profile"
        assert page.html.count(SUCCESS) == 1
        assert SUCCESS not in get_page(auth_client, "/profile").html

    def test_delete_updates_total_count_list_and_category_breakdown(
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
        add_expense(
            user_id, amount=30.0, category="Health", date="2025-12-03",
            description="vitamins",
        )
        assert get_page(auth_client, "/profile").stats == (
            "₹180.00", "3", "Food"
        )

        auth_client.post(delete_url(target))
        page = get_page(auth_client, "/profile")

        assert page.stats == ("₹80.00", "2", "Bills")
        assert [row[1] for row in page.rows] == ["power", "vitamins"]
        assert page.categories == {"Bills": "₹50.00", "Health": "₹30.00"}

    def test_delete_removes_only_the_chosen_expense(
        self, auth_client, user_id, other_user_id, expense_id
    ):
        add_expense(user_id)  # identical details, different id
        add_expense(user_id, category="Bills")
        add_expense(other_user_id)
        expected = [r for r in expense_rows() if r["id"] != expense_id]

        auth_client.post(delete_url(expense_id))

        assert expense_rows() == expected

    def test_delete_last_expense_shows_empty_state(
        self, auth_client, expense_id
    ):
        auth_client.post(delete_url(expense_id))
        page = get_page(auth_client, "/profile")

        total, count, _ = page.stats
        assert (total, count) == ("₹0.00", "0")
        assert page.cell_rows == []
        cells = page.table.find_all("tbody")[0].find_all("td")
        assert len(cells) == 1 and cells[0].text, "Expected the empty state"
        assert cells[0].attrs.get("colspan") == "5"
        assert page.categories == {}

    def test_delete_same_expense_twice_returns_404(
        self, auth_client, user_id, expense_id
    ):
        add_expense(user_id)
        auth_client.post(delete_url(expense_id))
        get_page(auth_client, "/profile")  # shows and clears the message
        before = expense_rows()

        response = auth_client.post(delete_url(expense_id))

        assert response.status_code == 404
        assert expense_rows() == before
        assert flashed(auth_client) == []

    def test_delete_get_after_deleting_returns_404(
        self, auth_client, expense_id
    ):
        auth_client.post(delete_url(expense_id))

        response = auth_client.get(delete_url(expense_id))

        assert response.status_code == 404

    @pytest.mark.parametrize("victim_owner", ["self", "other"])
    @pytest.mark.parametrize("where", ["form", "query"])
    def test_delete_forged_id_and_user_id_have_no_effect(
        self, auth_client, user_id, other_user_id, expense_id, where,
        victim_owner
    ):
        owner = user_id if victim_owner == "self" else other_user_id
        victim = add_expense(owner)
        forged = {"id": str(victim), "user_id": str(other_user_id)}
        sent = {"data": forged} if where == "form" else {"query_string": forged}

        response = auth_client.post(delete_url(expense_id), **sent)

        assert_redirects_to(response, "/profile")
        assert expense_ids() == [victim], "Only the id in the URL may be used"

    def test_delete_sql_in_description_removes_only_that_row(
        self, auth_client, user_id
    ):
        keep = add_expense(user_id)
        target = add_expense(
            user_id, description="x' OR '1'='1'; DROP TABLE expenses;--"
        )

        response = auth_client.post(delete_url(target))

        assert_redirects_to(response, "/profile")
        assert expense_ids() == [keep]

    def test_delete_post_when_no_row_is_removed_returns_404(
        self, auth_client, expense_id
    ):
        # The trigger makes SQLite skip the delete, so zero rows are removed.
        run_sql(
            "CREATE TRIGGER skip_delete BEFORE DELETE ON expenses "
            "BEGIN SELECT RAISE(IGNORE); END"
        )
        before = expense_rows()

        response = auth_client.post(delete_url(expense_id))

        assert response.status_code == 404
        assert expense_rows() == before
        assert flashed(auth_client) == []


# ------------------------------------------------------------------ #
# Ownership and missing expenses                                      #
# ------------------------------------------------------------------ #

class TestOwnership:
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_other_users_expense_returns_403_and_keeps_it(
        self, other_client, expense_id, method
    ):
        before = expense_rows()

        response = other_client.open(delete_url(expense_id), method=method)

        assert_forbidden(response)
        assert expense_rows() == before, "Another user's expense must stay"
        assert SUCCESS not in [message for _, message in flashed(other_client)]

    def test_delete_head_other_users_expense_returns_403_and_keeps_it(
        self, other_client, expense_id
    ):
        before = expense_rows()

        response = other_client.head(delete_url(expense_id))

        assert response.status_code == 403
        assert expense_rows() == before

    def test_delete_post_forged_owner_id_still_returns_403(
        self, other_client, user_id, expense_id
    ):
        before = expense_rows()
        forged = {"user_id": str(user_id), "id": str(expense_id)}

        response = other_client.post(
            delete_url(expense_id), query_string=forged, data=forged
        )

        assert_forbidden(response)
        assert expense_rows() == before

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_403_page_reveals_nothing_about_the_expense(
        self, other_client, user_id, method
    ):
        target = add_expense(
            user_id, amount=4321.09, category="Entertainment",
            date="2025-03-17", description="zebra secret note",
        )

        page = assert_forbidden(
            other_client.open(delete_url(target), method=method)
        )

        for secret in ("4321.09", "4,321.09", "Entertainment", "2025-03-17",
                       "17 Mar 2025", "zebra secret note", "Expense Owner",
                       EMAIL):
            assert secret not in page.html, f"403 page leaks {secret!r}"
        buttons = [b.text for b in page.main.find_all("button")]
        assert "Delete expense" not in buttons

    @pytest.mark.parametrize("missing_id", MISSING_IDS, ids=MISSING_LABELS)
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_delete_missing_expense_returns_404(
        self, auth_client, expense_id, method, missing_id
    ):
        before = expense_rows()

        response = auth_client.open(delete_url(missing_id), method=method)

        assert response.status_code == 404
        assert expense_rows() == before

    @pytest.mark.parametrize("bad_id", ["-1", "abc", "1.5", "1 OR 1=1"])
    def test_delete_non_integer_id_returns_404(
        self, auth_client, expense_id, bad_id
    ):
        before = expense_rows()

        response = auth_client.post(delete_url(bad_id))

        assert response.status_code == 404
        assert expense_rows() == before


# ------------------------------------------------------------------ #
# Database helper                                                     #
# ------------------------------------------------------------------ #

class TestDeleteExpenseHelper:
    @pytest.fixture
    def owned(self, other_user_id):
        """(expense id, owner id) without going through any route."""
        return add_expense(other_user_id), other_user_id

    def test_delete_expense_owner_removes_row_and_returns_true(self, owned):
        expense_id, owner_id = owned
        keep = add_expense(owner_id)

        removed = db.delete_expense(expense_id, owner_id)

        assert removed is True
        assert expense_ids() == [keep], "The delete must be committed"

    def test_delete_expense_other_users_expense_returns_false_and_keeps_it(
        self, owned, user_id
    ):
        expense_id, _ = owned
        before = expense_rows()

        removed = db.delete_expense(expense_id, user_id)

        assert removed is False
        assert expense_rows() == before

    def test_delete_expense_unknown_id_returns_false(self, owned):
        expense_id, owner_id = owned
        before = expense_rows()

        removed = db.delete_expense(expense_id + 1, owner_id)

        assert removed is False
        assert expense_rows() == before

    def test_delete_expense_second_call_returns_false(self, owned):
        expense_id, owner_id = owned
        db.delete_expense(expense_id, owner_id)

        assert db.delete_expense(expense_id, owner_id) is False

    def test_delete_expense_closes_its_connection(self, owned, monkeypatch):
        expense_id, owner_id = owned
        opened = []
        real_get_db = db.get_db

        def tracking_get_db():
            conn = real_get_db()
            opened.append(conn)
            return conn

        monkeypatch.setattr(db, "get_db", tracking_get_db)

        db.delete_expense(expense_id, owner_id)

        assert opened, "delete_expense must connect through get_db()"
        for conn in opened:
            with pytest.raises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")


# ------------------------------------------------------------------ #
# Startup                                                             #
# ------------------------------------------------------------------ #

def test_app_script_starts_on_port_5001(app, monkeypatch):
    # Run app.py as a script without opening a socket. DB_PATH is still the
    # temporary file patched by the app fixture.
    calls = []

    def fake_run(self, host=None, port=None, *args, **kwargs):
        calls.append(port)

    monkeypatch.setattr(Flask, "run", fake_run)

    runpy.run_path(str(PROJECT_ROOT / "app.py"), run_name="__main__")

    assert calls == [5001]
