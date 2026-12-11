"""Tests for the date filter on the profile page.

Spec: .claude/specs/06-date-filter-profile-page.md

`app` is never imported at module level: importing it creates and seeds the
database at database.db.DB_PATH, so DB_PATH is patched to a temporary file first.
All expense data uses fixed dates, so nothing depends on today's date.
"""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import database.db as db  # noqa: E402

EMAIL = "filter@example.com"
PASSWORD = "testpass123"
NO_MATCH = "No expenses in this date range."
NO_EXPENSES = "No expenses yet."

# (date, category, amount, description)
EXPENSES = [
    ("2025-12-31", "Health", 40.0, "newyear-meds"),
    ("2026-01-01", "Food", 100.0, "jan-first-lunch"),
    ("2026-01-15", "Transport", 120.0, "jan-mid-metro"),
    ("2026-01-31", "Food", 50.0, "jan-last-snack"),
    ("2026-02-01", "Bills", 200.0, "feb-first-power"),
    ("2026-02-14", "Shopping", 60.0, "feb-mid-gift"),
    ("2026-03-10", "Entertainment", 300.0, "mar-concert"),
]
ALL_DESCRIPTIONS = [row[3] for row in reversed(EXPENSES)]  # newest first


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
        data={"name": "Filter Tester", "email": EMAIL, "password": PASSWORD},
    )
    response = client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 302, "Fixture login failed"
    return client


@pytest.fixture
def user_id(auth_client):
    return db.get_user_by_email(EMAIL)["id"]


@pytest.fixture
def seeded(user_id):
    """The logged-in user's id, after inserting the fixed-date EXPENSES."""
    add_expenses(user_id, EXPENSES)
    return user_id


def add_expenses(user_id, rows):
    conn = db.get_db()
    try:
        with conn:
            conn.executemany(
                "INSERT INTO expenses "
                "(user_id, date, category, amount, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [(user_id, *row) for row in rows],
            )
    finally:
        conn.close()


def snapshot():
    """Every row of every table, for detecting any change."""
    conn = db.get_db()
    try:
        return {
            "users": [
                tuple(r) for r in conn.execute("SELECT * FROM users ORDER BY id")
            ],
            "expenses": [
                tuple(r) for r in conn.execute("SELECT * FROM expenses ORDER BY id")
            ],
        }
    finally:
        conn.close()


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
    """The parts of the profile page that the spec talks about."""

    def __init__(self, response):
        self.status = response.status_code
        self.html = response.get_data(as_text=True)
        builder = TreeBuilder()
        builder.feed(self.html)
        self.root = builder.root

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

    def _table_body_rows(self):
        body = self._section("Recent transactions").find_all("tbody")[0]
        return [tr.find_all("td") for tr in body.find_all("tr")]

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
            for cells in self._table_body_rows()
            if len(cells) == 5
        ]

    @property
    def descriptions(self):
        return [row[1] for row in self.rows]

    def _category_items(self):
        return self._section("Spending by category").find_all("li")

    @property
    def categories(self):
        """{name: (amount text, whole percent)} from the breakdown."""
        result = {}
        for item in self._category_items():
            match = re.search(r"₹([\d,]+\.\d{2})\D+?(\d+)%", item.text)
            if match:
                name = item.text.split()[0]
                result[name] = (f"₹{match[1]}", int(match[2]))
        return result

    @property
    def table_text(self):
        return self._section("Recent transactions").find_all("tbody")[0].text

    @property
    def category_text(self):
        return " ".join(item.text for item in self._category_items())

    @property
    def alerts(self):
        return [n.text for n in self.root.walk() if n.attrs.get("role") == "alert"]

    def input(self, name):
        found = [n for n in self.root.find_all("input")
                 if n.attrs.get("name") == name]
        assert len(found) == 1, f"Expected exactly one input named {name!r}"
        return found[0]

    @property
    def input_values(self):
        return (
            self.input("from").attrs.get("value", ""),
            self.input("to").attrs.get("value", ""),
        )

    @property
    def clear_links(self):
        return [a for a in self.root.find_all("a") if a.text == "Clear"]


def view(client, **params):
    """GET /profile with the given query parameters and require HTTP 200."""
    response = client.get("/profile", query_string=params)
    assert response.status_code == 200, (
        f"Expected 200 for {params}, got {response.status_code}"
    )
    return Page(response)


def query_args(start, end):
    args = {}
    if start is not None:
        args["from"] = start
    if end is not None:
        args["to"] = end
    return args


def assert_unfiltered(page):
    assert page.stats == ("₹870.00", "7", "Entertainment"), "Expected all expenses"
    assert page.descriptions == ALL_DESCRIPTIONS, "Expected every row"
    assert {k: v[0] for k, v in page.categories.items()} == {
        "Entertainment": "₹300.00",
        "Bills": "₹200.00",
        "Food": "₹150.00",
        "Transport": "₹120.00",
        "Shopping": "₹60.00",
        "Health": "₹40.00",
    }, "Expected the all-time category breakdown"


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize("params", [
        {},
        {"from": "2026-01-01"},
        {"to": "2026-01-31"},
        {"from": "2026-01-01", "to": "2026-01-31"},
        {"from": "abc"},
        {"from": "2026-03-01", "to": "2026-01-01"},
    ])
    def test_profile_logged_out_redirects_to_login(self, client, params):
        response = client.get("/profile", query_string=params)

        assert response.status_code == 302, "Logged-out access must redirect"
        assert urlsplit(response.headers["Location"]).path == "/login"

    def test_profile_after_logout_redirects_to_login(self, auth_client, seeded):
        auth_client.get("/logout")

        response = auth_client.get("/profile?from=2026-01-01")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"
        assert b"jan-first-lunch" not in response.data, "Data leaked after logout"


# ------------------------------------------------------------------ #
# Filtering                                                           #
# ------------------------------------------------------------------ #

class TestFiltering:
    @pytest.mark.parametrize("params", [
        {},
        {"from": "", "to": ""},
        {"from": ""},
        {"to": ""},
    ], ids=["no-params", "both-empty", "empty-from", "empty-to"])
    def test_profile_without_dates_shows_all_expenses(
        self, auth_client, seeded, params
    ):
        page = view(auth_client, **params)

        assert_unfiltered(page)
        assert page.alerts == [], "No message expected without bad input"
        assert page.input_values == ("", "")
        assert page.clear_links == [], "Clear is only for an applied filter"

    @pytest.mark.parametrize("start, end, stats, descriptions, categories", [
        (
            "2026-01-01", "2026-01-31",
            ("₹270.00", "3", "Food"),
            ["jan-last-snack", "jan-mid-metro", "jan-first-lunch"],
            {"Food": "₹150.00", "Transport": "₹120.00"},
        ),
        (
            "2026-02-01", None,
            ("₹560.00", "3", "Entertainment"),
            ["mar-concert", "feb-mid-gift", "feb-first-power"],
            {"Entertainment": "₹300.00", "Bills": "₹200.00",
             "Shopping": "₹60.00"},
        ),
        (
            None, "2026-01-31",
            ("₹310.00", "4", "Food"),
            ["jan-last-snack", "jan-mid-metro", "jan-first-lunch",
             "newyear-meds"],
            {"Food": "₹150.00", "Transport": "₹120.00", "Health": "₹40.00"},
        ),
        (
            "2026-01-15", "2026-01-15",
            ("₹120.00", "1", "Transport"),
            ["jan-mid-metro"],
            {"Transport": "₹120.00"},
        ),
        (
            "", "2025-12-31",
            ("₹40.00", "1", "Health"),
            ["newyear-meds"],
            {"Health": "₹40.00"},
        ),
        (
            "2026-03-10", "",
            ("₹300.00", "1", "Entertainment"),
            ["mar-concert"],
            {"Entertainment": "₹300.00"},
        ),
    ], ids=["closed-range-inclusive-ends", "only-from-inclusive",
            "only-to-inclusive", "single-day", "empty-from-with-to",
            "from-with-empty-to"])
    def test_profile_with_range_shows_only_matching_figures(
        self, auth_client, seeded, start, end, stats, descriptions, categories
    ):
        page = view(auth_client, **query_args(start, end))

        assert page.stats == stats, "Total, count and top category must filter"
        assert page.descriptions == descriptions, "Transactions must filter"
        assert {k: v[0] for k, v in page.categories.items()} == categories, (
            "Category breakdown must filter"
        )
        assert page.alerts == [], "Valid input must not show a message"

    def test_profile_filtered_rows_show_matching_details(
        self, auth_client, seeded
    ):
        page = view(auth_client, **{"from": "2026-02-01", "to": "2026-02-01"})

        assert page.rows == [
            ("2026-02-01", "feb-first-power", "Bills", "₹200.00")
        ]

    @pytest.mark.parametrize("start, end", [
        ("2026-01-01", "2026-01-31"),
        ("2026-01-01", None),
        (None, "2026-01-31"),
    ])
    def test_profile_applied_dates_stay_filled_and_clear_is_shown(
        self, auth_client, seeded, start, end
    ):
        page = view(auth_client, **query_args(start, end))

        assert page.input_values == (start or "", end or "")
        assert len(page.clear_links) == 1, "Expected one Clear link"
        assert page.clear_links[0].attrs["href"] == "/profile"

    def test_profile_following_clear_link_restores_all_expenses(
        self, auth_client, seeded
    ):
        filtered = view(auth_client, **{"from": "2026-01-01", "to": "2026-01-31"})
        assert filtered.stats[1] == "3", "Precondition: filter applied"

        page = Page(auth_client.get(filtered.clear_links[0].attrs["href"]))

        assert page.status == 200
        assert_unfiltered(page)
        assert page.input_values == ("", "")
        assert page.clear_links == []

    def test_profile_filtered_view_leaves_user_card_unchanged(
        self, auth_client, seeded
    ):
        def user_card(page):
            return page.root.find_all("h1")[0].parent.text

        everything = view(auth_client)
        empty_range = view(auth_client, **{"to": "2000-01-01"})

        assert "Filter Tester" in user_card(everything)
        assert EMAIL in user_card(everything)
        assert user_card(empty_range) == user_card(everything)

    def test_profile_range_keeps_ten_row_limit_but_totals_cover_all(
        self, auth_client, user_id
    ):
        # April: 12 expenses. The two oldest fall outside the 10 rows shown.
        april = [
            (f"2026-04-{day:02d}", "Bills" if day <= 2 else "Food",
             10.0, f"april-{day:02d}")
            for day in range(1, 13)
        ]
        # Newer rows outside the range: limiting before filtering would hide April.
        may = [
            (f"2026-05-{day:02d}", "Other", 5.0, f"may-{day:02d}")
            for day in range(1, 12)
        ]
        add_expenses(user_id, april + may)

        page = view(auth_client, **{"from": "2026-04-01", "to": "2026-04-30"})

        assert page.stats == ("₹120.00", "12", "Food")
        assert page.descriptions == [
            f"april-{day:02d}" for day in range(12, 2, -1)
        ], "Expected the 10 newest April rows"
        assert {k: v[0] for k, v in page.categories.items()} == {
            "Food": "₹100.00",
            "Bills": "₹20.00",
        }, "Breakdown must include expenses beyond the 10 rows"

    @pytest.mark.parametrize("params", [
        {},
        {"from": "2026-01-01", "to": "2026-01-31"},
        {"from": "2026-02-01"},
        {"to": "2026-01-31"},
        {"from": "2026-01-15", "to": "2026-01-15"},
        {"from": "2026-06-01", "to": "2026-06-30"},
    ])
    def test_profile_category_percentages_add_up_to_100(
        self, auth_client, seeded, params
    ):
        # Three equal categories: naive rounding of 33.33% would give 99.
        add_expenses(seeded, [
            ("2026-06-10", "Food", 10.0, "third-a"),
            ("2026-06-11", "Bills", 10.0, "third-b"),
            ("2026-06-12", "Other", 10.0, "third-c"),
        ])

        categories = view(auth_client, **params).categories

        assert categories, "Expected a breakdown for a range with expenses"
        assert sum(pct for _, pct in categories.values()) == 100
        amounts = {
            name: float(text.lstrip("₹").replace(",", ""))
            for name, (text, _) in categories.items()
        }
        for name, (_, pct) in categories.items():
            exact = amounts[name] * 100 / sum(amounts.values())
            assert abs(pct - exact) < 1, f"{name} percentage is wrong for range"


# ------------------------------------------------------------------ #
# Empty states                                                        #
# ------------------------------------------------------------------ #

class TestEmptyStates:
    @pytest.mark.parametrize("params", [
        {"from": "2024-01-01", "to": "2024-12-31"},
        {"from": "2027-01-01"},
        {"to": "2000-01-01"},
    ])
    def test_profile_range_with_no_matches_shows_zeroes_and_message(
        self, auth_client, seeded, params
    ):
        page = view(auth_client, **params)

        assert page.stats == ("₹0.00", "0", "—")
        assert page.rows == []
        assert page.categories == {}
        assert page.table_text == NO_MATCH
        assert page.category_text == NO_MATCH
        assert page.alerts == [], "An empty result is not a validation error"
        assert len(page.clear_links) == 1

    def test_profile_new_user_without_filter_shows_no_expenses_yet(
        self, auth_client
    ):
        page = view(auth_client)

        assert page.stats == ("₹0.00", "0", "—")
        assert page.table_text == NO_EXPENSES
        assert page.category_text == NO_EXPENSES
        assert NO_MATCH not in page.html

    def test_profile_new_user_with_filter_shows_date_range_message(
        self, auth_client
    ):
        page = view(auth_client, **{"from": "2026-01-01"})

        assert page.table_text == NO_MATCH
        assert page.category_text == NO_MATCH


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

BAD_VALUES = [
    "abc",
    "2026-02-30",
    "2026-02-29",
    "2026-13-01",
    "2026-00-10",
    "31-01-2026",
    "2026/01/31",
    "2026-01-01' OR '1'='1",
    "2026-01-01; DROP TABLE expenses;--",
    "9" * 5000,
]
BAD_IDS = ["text", "feb-30", "feb-29-non-leap", "month-13", "month-0",
           "dd-mm-yyyy", "slashes", "sql-or", "sql-drop", "very-long"]


class TestValidation:
    @pytest.mark.parametrize("field", ["from", "to"])
    @pytest.mark.parametrize("bad", BAD_VALUES, ids=BAD_IDS)
    def test_profile_invalid_date_is_ignored_with_message(
        self, auth_client, seeded, field, bad
    ):
        before = snapshot()

        page = view(auth_client, **{field: bad})  # view() requires HTTP 200

        assert len(page.alerts) == 1 and page.alerts[0], "Expected a message"
        assert_unfiltered(page)
        assert page.input_values == ("", ""), "Bad value must not be applied"
        assert page.clear_links == []
        assert snapshot() == before, "Bad input must not change data"

    @pytest.mark.parametrize("params, total, count, values", [
        ({"from": "abc", "to": "2026-01-31"},
         "₹310.00", "4", ("", "2026-01-31")),
        ({"from": "2026-02-01", "to": "2026-02-30"},
         "₹560.00", "3", ("2026-02-01", "")),
    ], ids=["bad-from-good-to", "good-from-bad-to"])
    def test_profile_one_invalid_date_still_applies_the_other(
        self, auth_client, seeded, params, total, count, values
    ):
        page = view(auth_client, **params)

        assert len(page.alerts) == 1 and page.alerts[0]
        assert page.stats[:2] == (total, count), "Valid side must still apply"
        assert page.input_values == values
        assert len(page.clear_links) == 1

    def test_profile_both_dates_invalid_shows_message_and_all_expenses(
        self, auth_client, seeded
    ):
        page = view(auth_client, **{"from": "abc", "to": "xyz"})

        assert page.alerts and all(page.alerts)
        assert_unfiltered(page)
        assert page.input_values == ("", "")

    @pytest.mark.parametrize("start, end", [
        ("2026-02-01", "2026-01-31"),
        ("2026-03-01", "2026-01-01"),
        ("2027-01-01", "2025-01-01"),
    ])
    def test_profile_from_later_than_to_ignores_both_with_message(
        self, auth_client, seeded, start, end
    ):
        page = view(auth_client, **{"from": start, "to": end})

        assert len(page.alerts) == 1 and page.alerts[0], "Expected a message"
        assert_unfiltered(page)
        assert page.input_values == ("", ""), "Ignored dates are not applied"
        assert page.clear_links == []

    def test_profile_markup_in_date_is_not_reflected(self, auth_client, seeded):
        payload = '"><script>alert(1)</script>'

        page = view(auth_client, **{"from": payload})

        assert payload not in page.html, "Input must not be reflected unescaped"
        assert page.alerts
        assert_unfiltered(page)

    def test_profile_leap_day_is_accepted(self, auth_client, seeded):
        add_expenses(seeded, [("2028-02-29", "Other", 29.0, "leap-day")])

        page = view(auth_client, **{"from": "2028-02-29", "to": "2028-02-29"})

        assert page.alerts == []
        assert page.descriptions == ["leap-day"]

    @pytest.mark.skipif(
        sys.version_info < (3, 11),
        reason="date.fromisoformat() accepts the basic format from Python 3.11",
    )
    def test_profile_basic_iso_format_is_normalised_before_querying(
        self, auth_client, seeded
    ):
        page = view(auth_client, **{"from": "20260101", "to": "20260131"})

        assert page.alerts == [], "date.fromisoformat() accepts this value"
        assert page.stats[:2] == ("₹270.00", "3"), (
            "Queries must receive isoformat() output, not the raw string"
        )
        assert page.input_values == ("2026-01-01", "2026-01-31")


# ------------------------------------------------------------------ #
# Data isolation and side effects                                     #
# ------------------------------------------------------------------ #

class TestIsolationAndSideEffects:
    @pytest.fixture
    def other_user_id(self, seeded):
        other = db.create_user("Other Person", "other@example.com", "otherpass123")
        add_expenses(other, [
            ("2026-01-10", "Shopping", 999.0, "other-secret-jan"),
            ("2026-02-10", "Health", 888.0, "other-secret-feb"),
        ])
        return other

    @pytest.mark.parametrize("params, total, count", [
        ({}, "₹870.00", "7"),
        ({"from": "2026-01-01", "to": "2026-01-31"}, "₹270.00", "3"),
        ({"from": "2026-02-01"}, "₹560.00", "3"),
        ({"to": "2026-01-31"}, "₹310.00", "4"),
        ({"from": "abc"}, "₹870.00", "7"),
    ])
    def test_profile_filtered_view_excludes_other_users_expenses(
        self, auth_client, other_user_id, params, total, count
    ):
        page = view(auth_client, **params)

        assert page.stats[:2] == (total, count)
        assert "other-secret" not in page.html
        assert "999.00" not in page.html and "888.00" not in page.html

    def test_profile_user_id_in_query_string_is_ignored(
        self, auth_client, other_user_id
    ):
        page = view(auth_client, user_id=other_user_id,
                    **{"from": "2026-01-01", "to": "2026-01-31"})

        assert page.stats == ("₹270.00", "3", "Food")
        assert "other-secret" not in page.html

    def test_profile_filtered_views_change_no_data(
        self, auth_client, other_user_id
    ):
        before = snapshot()

        for params in (
            {},
            {"from": "2026-01-01", "to": "2026-01-31"},
            {"from": "2026-02-01"},
            {"to": "2026-01-31"},
            {"from": "2024-01-01", "to": "2024-12-31"},
            {"from": "2026-02-30"},
            {"from": "2026-03-01", "to": "2026-01-01"},
        ):
            view(auth_client, **params)

        assert snapshot() == before, "Viewing the profile must be read-only"


# ------------------------------------------------------------------ #
# Database helpers                                                    #
# ------------------------------------------------------------------ #

RANGES = [
    # kwargs, total, count, category totals
    ({}, 870.0, 7,
     [("Entertainment", 300.0), ("Bills", 200.0), ("Food", 150.0),
      ("Transport", 120.0), ("Shopping", 60.0), ("Health", 40.0)]),
    ({"start_date": None, "end_date": None}, 870.0, 7,
     [("Entertainment", 300.0), ("Bills", 200.0), ("Food", 150.0),
      ("Transport", 120.0), ("Shopping", 60.0), ("Health", 40.0)]),
    ({"start_date": "2026-02-01"}, 560.0, 3,
     [("Entertainment", 300.0), ("Bills", 200.0), ("Shopping", 60.0)]),
    ({"end_date": "2026-01-31"}, 310.0, 4,
     [("Food", 150.0), ("Transport", 120.0), ("Health", 40.0)]),
    ({"start_date": "2026-01-01", "end_date": "2026-01-31"}, 270.0, 3,
     [("Food", 150.0), ("Transport", 120.0)]),
    ({"start_date": "2026-02-14", "end_date": "2026-02-14"}, 60.0, 1,
     [("Shopping", 60.0)]),
    ({"start_date": "2024-01-01", "end_date": "2024-12-31"}, 0, 0, []),
]
RANGE_IDS = ["omitted", "explicit-none", "start-only", "end-only",
             "both-inclusive", "same-day", "no-match"]


def expected_descriptions(kwargs):
    start = kwargs.get("start_date") or "0000-00-00"
    end = kwargs.get("end_date") or "9999-99-99"
    return [row[3] for row in reversed(EXPENSES) if start <= row[0] <= end]


class TestDatabaseHelpers:
    @pytest.mark.parametrize("kwargs, total, count, categories",
                             RANGES, ids=RANGE_IDS)
    def test_get_expense_stats_applies_optional_dates(
        self, seeded, kwargs, total, count, categories
    ):
        row = db.get_expense_stats(seeded, **kwargs)

        assert row["total_spent"] == pytest.approx(total)
        assert row["transaction_count"] == count

    @pytest.mark.parametrize("kwargs, total, count, categories",
                             RANGES, ids=RANGE_IDS)
    def test_get_recent_expenses_applies_optional_dates(
        self, seeded, kwargs, total, count, categories
    ):
        rows = db.get_recent_expenses(seeded, **kwargs)

        assert [r["description"] for r in rows] == expected_descriptions(kwargs)
        assert len(rows) == count

    @pytest.mark.parametrize("kwargs, total, count, categories",
                             RANGES, ids=RANGE_IDS)
    def test_get_category_totals_applies_optional_dates(
        self, seeded, kwargs, total, count, categories
    ):
        rows = db.get_category_totals(seeded, **kwargs)

        assert [(r["category"], r["total"]) for r in rows] == categories

    def test_get_recent_expenses_date_arguments_come_after_limit(self, seeded):
        rows = db.get_recent_expenses(seeded, 2, "2026-01-01", "2026-01-31")

        assert [r["description"] for r in rows] == [
            "jan-last-snack", "jan-mid-metro"
        ]

    def test_get_stats_and_categories_accept_positional_dates(self, seeded):
        stats = db.get_expense_stats(seeded, "2026-01-01", "2026-01-31")
        categories = db.get_category_totals(seeded, "2026-01-01", "2026-01-31")

        assert (stats["total_spent"], stats["transaction_count"]) == (270.0, 3)
        assert [r["category"] for r in categories] == ["Food", "Transport"]

    def test_helpers_with_dates_return_only_the_given_users_data(self, seeded):
        other = db.create_user("Other Person", "other@example.com", "otherpass123")
        add_expenses(other, [("2026-01-10", "Shopping", 999.0, "other-secret")])
        period = {"start_date": "2026-01-01", "end_date": "2026-01-31"}

        stats = db.get_expense_stats(other, **period)
        recent = db.get_recent_expenses(other, **period)
        categories = db.get_category_totals(other, **period)

        assert (stats["total_spent"], stats["transaction_count"]) == (999.0, 1)
        assert [r["description"] for r in recent] == ["other-secret"]
        assert [tuple(r) for r in categories] == [("Shopping", 999.0)]

    def test_helpers_with_dates_change_no_data(self, seeded):
        before = snapshot()
        period = {"start_date": "2026-01-01", "end_date": "2026-01-31"}

        db.get_expense_stats(seeded, **period)
        db.get_recent_expenses(seeded, **period)
        db.get_category_totals(seeded, **period)

        assert snapshot() == before

    def test_helpers_treat_sql_in_dates_as_plain_values(self, seeded):
        before = snapshot()
        payload = "2026-01-01'; DROP TABLE expenses;--"

        db.get_expense_stats(seeded, start_date=payload)
        db.get_recent_expenses(seeded, end_date=payload)
        db.get_category_totals(seeded, start_date=payload)

        assert snapshot() == before, "Dates must be bound as parameters"


# ------------------------------------------------------------------ #
# Template and stylesheet                                             #
# ------------------------------------------------------------------ #

class TestFilterForm:
    def test_profile_filter_form_has_get_action_and_apply_button(
        self, auth_client
    ):
        page = view(auth_client)

        form = page.input("from").parent
        while form.tag != "form":
            assert form.parent is not None, "Date input must be inside a form"
            form = form.parent

        assert form.attrs.get("method", "get").lower() == "get", (
            "GET keeps the chosen dates in the URL"
        )
        assert form.attrs.get("action") == "/profile"
        assert page.input("to") in form.find_all("input")
        assert [b.text for b in form.find_all("button")] == ["Apply"]

    @pytest.mark.parametrize("name, label_text", [("from", "From"), ("to", "To")])
    def test_profile_date_inputs_have_visible_labels(
        self, auth_client, name, label_text
    ):
        page = view(auth_client)
        field = page.input(name)

        labels = [
            label for label in page.root.find_all("label")
            if (field.attrs.get("id")
                and label.attrs.get("for") == field.attrs.get("id"))
            or field in label.find_all("input")
        ]

        assert field.attrs.get("type") == "date"
        assert [label.text for label in labels] == [label_text]
        assert "hidden" not in labels[0].attrs

    def test_profile_filter_form_sits_between_user_card_and_stats(
        self, auth_client
    ):
        order = list(view(auth_client).root.walk())
        heading = next(n for n in order if n.tag == "h1")
        form = next(n for n in order if n.tag == "form")
        stat = next(n for n in order if n.tag == "dt")

        assert order.index(heading) < order.index(form) < order.index(stat)

    def test_profile_page_extends_base_without_inline_styles(
        self, auth_client, seeded
    ):
        page = view(auth_client, **{"from": "abc", "to": "2026-01-31"})

        hrefs = [n.attrs.get("href", "") for n in page.root.find_all("link")]
        assert "/static/css/style.css" in hrefs, "Expected base.html stylesheet"
        assert "/static/css/profile.css" in hrefs
        assert page.root.find_all("style") == []
        assert [n.tag for n in page.root.walk() if "style" in n.attrs] == []

    def test_profile_stylesheet_has_no_hardcoded_hex_colours(self):
        css = (PROJECT_ROOT / "static" / "css" / "profile.css").read_text(
            encoding="utf-8"
        )

        found = re.findall(r":[^;{}]*?(#[0-9a-fA-F]{3,8})\b", css)

        assert found == [], f"Use CSS variables instead of {found}"
