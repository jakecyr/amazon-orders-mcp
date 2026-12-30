"""Read retail line items without extracting the archive or storing raw rows."""

import csv
import io
import re
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

from .store import cents, dates, save


def order_day(value):
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        parsed = datetime.strptime(value, "%m/%d/%Y")
    return (parsed.astimezone() if parsed.tzinfo else parsed).date()


def rows(path):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)
        return
    with ZipFile(path) as archive:
        files = [
            entry
            for entry in archive.infolist()
            if re.fullmatch(
                r"Retail\.OrderHistory(?:\.\d+)?\.csv", Path(entry.filename).name, re.I
            )
        ]
        if not files or sum(f.file_size for f in files) > 256 * 1024**2:
            raise ValueError("Missing or oversized Retail.OrderHistory CSV")
        for entry in files:
            with (
                archive.open(entry) as raw,
                io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as f,
            ):
                yield from csv.DictReader(f)


def import_range(path, start, end):
    first, last = dates(start, end)
    orders = {}
    seen = False
    for row in rows(path):
        seen = True
        day = order_day(row["Order Date"].strip())
        if not first <= day <= last:
            continue
        key = row["Order ID"].strip()
        currency = row["Currency"].strip().upper()
        if not key or not re.fullmatch("[A-Z]{3}", currency):
            raise ValueError("Missing order ID or currency")
        order = orders.setdefault(
            key,
            dict(
                order_id=key,
                date=day.isoformat(),
                currency=currency,
                total_cents=0,
                refund_cents=None,
                return_reported=False,
                cancelled=True,
                items=[],
                source="export",
            ),
        )
        if currency != order["currency"] or day.isoformat() != order["date"]:
            raise ValueError("Conflicting order rows")
        status = (
            row.get("Order Status", "") + " " + row.get("Shipment Status", "")
        ).lower()
        cancelled = "cancelled" in status or "canceled" in status
        order["cancelled"] &= cancelled
        order["return_reported"] |= "returned" in status or "refund" in status
        refund = cents(row.get("Refund Amount"))
        if refund is not None:
            order["refund_cents"] = (order["refund_cents"] or 0) + abs(refund)
        amount = cents(row["Total Owed"])
        if not cancelled and order["total_cents"] is not None:
            order["total_cents"] = (
                None if amount is None else order["total_cents"] + amount
            )
        order["items"].append(
            dict(
                title=row["Product Name"].strip(),
                asin=row.get("ASIN"),
                category=row.get("Category")
                or row.get("Product Group")
                or "Uncategorized",
                quantity=int(row.get("Quantity") or 1),
                unit_cents=cents(row.get("Unit Price")),
                cancelled=cancelled,
            )
        )
    if not seen:
        raise ValueError("Empty export")
    return save(list(orders.values()), "export", start, end)
