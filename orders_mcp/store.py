"""Persist only the fields returned to the owner. All money is in minor units."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal

from . import account


def dates(start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or start != first.isoformat() or end != last.isoformat():
        raise ValueError("Use ordered YYYY-MM-DD dates")
    return first, last


def cents(value):
    if value is None or str(value).lower() in {"", "n/a", "not available", "null"}:
        return None
    amount = Decimal(str(value).replace("$", "").replace(",", "").strip())
    return int((amount * 100).quantize(Decimal(1)))


@contextmanager
def database():
    path = account.private_dir() / "orders.sqlite3"
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, day TEXT, body TEXT)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS by_day ON orders(day)")
        db.execute("CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT)")
        yield db


def timestamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def save(orders, source, start, end):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        for order in orders:
            key = order["order_id"]
            old = db.execute("SELECT body FROM orders WHERE id=?", (key,)).fetchone()
            if old:
                previous = json.loads(old[0])
                if order["refund_cents"] is None:
                    order["refund_cents"] = previous["refund_cents"]
                order["return_reported"] |= previous["return_reported"]
                if previous["source"] == "export" and source == "amazon":
                    # History cards omit category and item prices.
                    for field in ("items", "source", "currency", "date", "total_cents"):
                        order[field] = previous[field]
            db.execute(
                "INSERT OR REPLACE INTO orders VALUES(?,?,?)",
                (key, order["date"], json.dumps(order)),
            )
        result = dict(
            at=timestamp(), start=start, end=end, orders=len(orders), source=source
        )
        db.execute(
            "INSERT OR REPLACE INTO state VALUES(?,?)",
            ("last_" + source, json.dumps(result)),
        )
    return result


def status():
    with database() as db:
        count, first, last = db.execute(
            "SELECT count(*),min(day),max(day) FROM orders"
        ).fetchone()
        state = {
            key: json.loads(value) for key, value in db.execute("SELECT * FROM state")
        }
    paused = account.HOME / "paused"
    return dict(
        orders=count,
        earliest=first,
        latest=last,
        session_saved=(account.HOME / "session.json").is_file(),
        pause_reason=paused.read_text() if paused.exists() else None,
        **state,
    )


def find(order_id):
    with database() as db:
        row = db.execute("SELECT body FROM orders WHERE id=?", (order_id,)).fetchone()
    return json.loads(row[0]) if row else None


def matching(start, end):
    start, end = start or "0001-01-01", end or "9999-12-31"
    dates(start, end)
    with database() as db:
        for (body,) in db.execute(
            "SELECT body FROM orders WHERE day BETWEEN ? AND ? ORDER BY day DESC,id",
            (start, end),
        ):
            yield json.loads(body)


def search(query, start, end, limit, offset, refunds=False):
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("Invalid pagination")
    query = query.casefold().strip()
    results = []
    for order in matching(start, end):
        if refunds and not (order["return_reported"] or order["refund_cents"]):
            continue
        if (
            query
            and query not in order["order_id"].casefold()
            and not any(
                query in (item[key] or "").casefold()
                for item in order["items"]
                for key in ("title", "asin", "category")
            )
        ):
            continue
        if offset:
            offset -= 1
            continue
        results.append(order)
        if len(results) == limit:
            break
    return results


def spending(start, end, group_by):
    groups = {}
    for order in matching(start, end):
        if order["cancelled"]:
            continue
        if group_by == "category":
            categories = {item["category"] for item in order["items"]}
            key = next(iter(categories)) if len(categories) == 1 else "Mixed"
        else:
            key = order["date"][:7] if group_by == "month" else "All"
        group = groups.setdefault(
            (key, order["currency"]),
            dict(
                group=key,
                currency=order["currency"],
                orders=0,
                gross_cents=0,
                known_refund_cents=0,
                unknown_totals=0,
            ),
        )
        group["orders"] += 1
        group["unknown_totals"] += order["total_cents"] is None
        group["gross_cents"] += order["total_cents"] or 0
        group["known_refund_cents"] += order["refund_cents"] or 0
    return [groups[key] for key in sorted(groups)]
