import asyncio
from datetime import date
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from fastmcp import Client

from orders_mcp import account, archive, store, sync
from orders_mcp.server import mcp

CSV = """Order ID,Order Date,Product Name,ASIN,Quantity,Unit Price,Total Owed,Currency,Order Status,Category,Refund Amount,Shipping Address
early,2024-01-30,Early,,1,1,1,USD,Closed,Kitchen,,PRIVATE
one,2024-01-31,Teapot,T,2,9.95,19.90,USD,Closed,Kitchen,,PRIVATE
one,2024-01-31,Cup,C,1,1.10,1.10,USD,Closed,Kitchen,,PRIVATE
two,2024-02-01,Book,B,1,4.00,4.00,USD,Returned,Books,4,PRIVATE
three,2024-02-01,Lamp,L,1,9,9,USD,Cancelled,Home,,PRIVATE
late,2024-02-02,Late,,1,1,1,USD,Closed,Kitchen,,PRIVATE
"""
START, END = "2024-01-31", "2024-02-01"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(account, "HOME", tmp_path)
    with ZipFile(tmp_path / "history.zip", "w") as z:
        z.writestr("retail/Retail.OrderHistory.1.csv", CSV)
        z.writestr("../unrelated.csv", "garbage")


def test_import_and_queries():
    for _ in range(2):
        assert sync.sync(START, END, "export")["orders"] == 3
    assert store.status()["orders"] == 3
    assert store.find("one")["total_cents"] == 2100
    assert store.find("early") is store.find("late") is None
    assert store.search("TEA", START, START, 10, 0)[0]["order_id"] == "one"
    assert store.search("TEA", END, END, 10, 0) == []
    assert store.search("'", START, END, 5, 0) == []
    assert store.search("", START, END, 1, 1)[0]["order_id"] == "two"
    assert store.spending(None, None, "total")[0]["gross_cents"] == 2500
    assert len(store.spending(None, None, "month")) == 2
    assert store.spending(None, None, "category")[0]["group"] == "Books"
    db = account.HOME / "orders.sqlite3"
    assert b"PRIVATE" not in db.read_bytes()
    assert db.stat().st_mode & 0o077 == 0


def test_csv_failure_is_atomic(tmp_path):
    path = tmp_path / "history.csv"
    path.write_text(CSV.replace("4.00", "invalid"))
    with pytest.raises(ArithmeticError):
        archive.import_range(path, START, END)
    assert store.status()["orders"] == 0


def test_date_validation():
    for start, end in [
        (END, START),
        ("2024-02-30", END),
        (None, END),
        ("2020-01-01", END),
    ]:
        with pytest.raises(ValueError):
            sync.sync(start, end)


def test_block_pauses(monkeypatch):
    assert sync.sync()["error"] == "login_required"
    (account.HOME / "session.json").touch()

    def blocked():
        raise RuntimeError("PRIVATE")

    monkeypatch.setattr(sync, "connect", blocked)
    assert sync.sync()["error"] == "amazon_access_or_parsing_failed"
    monkeypatch.setattr(sync, "connect", lambda: pytest.fail("retried"))
    assert "error" in sync.sync()
    assert "PRIVATE" not in str(store.status())


def test_incremental(monkeypatch):
    sync.sync(START, END, "export")
    (account.HOME / "session.json").touch()

    def order(key, day):
        return SimpleNamespace(
            order_placed_date=date.fromisoformat(day),
            order_number=key,
            grand_total=10.25,
            refund_total=None,
            cancelled=False,
            shipments=[],
            items=[],
        )

    pages = iter(
        [
            SimpleNamespace(
                items=[order("late", "2024-02-02"), order("one", START)],
                cursor={"start_index": 2},
            ),
            SimpleNamespace(
                items=[order("early", "2024-01-29")], cursor={"start_index": 3}
            ),
        ]
    )
    monkeypatch.setattr(sync.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        sync,
        "connect",
        lambda: SimpleNamespace(get_orders_page=lambda **kwargs: next(pages)),
    )
    assert sync.sync(START, END)["orders"] == 1
    assert store.find("one")["items"][0]["title"] == "Teapot"
    assert store.status()["orders"] == 3


def test_mcp():
    async def run():
        async with Client(mcp) as client:
            tools = await client.list_tools()
            assert len(tools) == 6
            assert all(
                t.annotations.read_only_hint == (t.name != "sync_orders") for t in tools
            )
            result = await client.call_tool(
                "sync_orders", {"start": START, "end": END, "source": "export"}
            )
            assert result.data["orders"] == 3
            assert (await client.call_tool("get_sync_status", {})).data["orders"] == 3
            assert (await client.call_tool("search_orders", {"query": "cup"})).data[0][
                "order_id"
            ] == "one"
            assert (await client.call_tool("get_order", {"order_id": "one"})).data[
                "total_cents"
            ] == 2100
            assert (await client.call_tool("get_spending", {"group_by": "total"})).data[
                0
            ]["gross_cents"] == 2500
            assert (await client.call_tool("get_refunds", {})).data[0][
                "refund_cents"
            ] == 400

    asyncio.run(run())


def test_cross_year_and_expired(monkeypatch):
    (account.HOME / "session.json").touch()
    calls = []

    def page(**kwargs):
        calls.append(kwargs["year"])
        return SimpleNamespace(items=[], cursor=None)

    monkeypatch.setattr(sync, "connect", lambda: SimpleNamespace(get_orders_page=page))
    assert sync.sync("2023-12-31", "2024-01-01")["orders"] == 0
    assert calls == [2024, 2023]
    monkeypatch.setattr(sync, "connect", lambda: None)
    assert sync.sync()["error"] == "login_required"
    assert store.status()["pause_reason"] == "login_required"


def test_isolated_session(monkeypatch):
    monkeypatch.setenv("AMAZON_PASSWORD", "ignored")
    session = account.session()
    assert not session.password
    assert session.config.cookie_jar_path == str(account.HOME / "session.json")
    assert not session.check_session()


def test_only_staged_archive_is_read(tmp_path):
    path = tmp_path / "history.zip"
    path.rename(tmp_path / "other.zip")
    path.symlink_to(tmp_path / "other.zip")
    assert sync.sync(START, END, "export")["error"] == "no_staged_export"
