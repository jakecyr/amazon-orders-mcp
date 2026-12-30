import fcntl
import time
from datetime import date, timedelta

from . import account, store


def connect():
    from amazonorders.orders import AmazonOrders

    client = account.session()
    if not client.check_session(verify=True):
        return None
    client.is_authenticated = True
    return AmazonOrders(client)


def fetch(api, first, last):
    orders = {}
    for year in range(last.year, first.year - 1, -1):
        cursor = None
        while True:
            page = api.get_orders_page(year=year, cursor=cursor, limit=1)
            days = []
            for raw in page.items:
                day = raw.order_placed_date
                if not day or not raw.order_number:
                    raise ValueError("Incomplete history")
                days.append(day)
                if not first <= day <= last:
                    continue
                returned = any(
                    word in (shipment.delivery_status or "").lower()
                    for shipment in raw.shipments
                    for word in ("returned", "refund", "return complete")
                )
                if returned and raw.refund_total is None:
                    time.sleep(1)
                    raw = api.get_order(raw.order_number, clone=raw)
                orders[raw.order_number] = dict(
                    order_id=raw.order_number,
                    date=day.isoformat(),
                    currency="USD",
                    total_cents=store.cents(raw.grand_total),
                    cancelled=raw.cancelled,
                    refund_cents=abs(store.cents(raw.refund_total))
                    if raw.refund_total is not None
                    else None,
                    return_reported=returned,
                    source="amazon",
                    items=[
                        dict(
                            title=item.title or "Unknown",
                            asin=item.asin,
                            category="Uncategorized",
                            quantity=item.quantity or 1,
                            unit_cents=store.cents(item.price),
                            cancelled=raw.cancelled,
                        )
                        for item in raw.items
                    ],
                )
            if not page.cursor or (days and max(days) < first):
                break
            if page.cursor == cursor or not days:
                raise ValueError("Invalid history cursor")
            cursor = page.cursor
            time.sleep(1)
    return list(orders.values())


def sync(start=None, end=None, source="amazon"):
    today = date.today()
    if not start and not end:
        end = today.isoformat()
        start = (today - timedelta(days=6)).isoformat()
    if not start or not end:
        raise ValueError("Supply both dates")
    first, last = store.dates(start, end)
    home = account.private_dir()
    if source == "export":
        from .archive import import_range

        path = home / "history.zip"
        if not path.is_file() or path.is_symlink():
            return {"error": "no_staged_export"}
        return import_range(path, start, end)
    if first.year < 1995 or last > today or (last - first).days > 365:
        raise ValueError("Use at most 366 past or current dates")
    with (home / "sync.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"error": "already_syncing"}
        paused = home / "paused"
        if paused.exists():
            return {"error": paused.read_text()}
        if not (home / "session.json").exists():
            return {"error": "login_required"}
        try:
            api = connect()
            if api is None:
                paused.write_text("login_required")
                return {"error": "login_required"}
            orders = fetch(api, first, last)
        except Exception:
            # Never propagate Amazon response bodies, URLs or account details.
            paused.write_text("amazon_access_or_parsing_failed")
            return {"error": "amazon_access_or_parsing_failed"}
        return store.save(orders, source, start, end)
