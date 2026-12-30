"""Made-up orders for trying and testing the AI agent. No real buyers or orders are used.

Run `python demo.py` to create data/demo.db.
"""
from datetime import timedelta
from pathlib import Path

from database import insert_alert, record_run, upsert_orders_bulk
from models import Alert, Order, RunLog, utc_now
from rules import evaluate_rules

DEMO_DB = "data/demo.db"
LOGIN_EXPIRED = "Failed to ingest orders via Etsy API: 401 Client Error: Unauthorized"
TOO_MANY_REQUESTS = "Failed to ingest orders via Etsy API: 429 Client Error: Too Many Requests"


def order(days_ago, paid=True, shipped=None, tracking=None, total=25.0, address="1 Example Street", status="Paid"):
    """One made-up order. `days_ago` and `shipped` are counted in days before now."""
    return dict(days_ago=days_ago, paid=paid, shipped=shipped, tracking=tracking, total=total, address=address, status=status)


def refunded(days_ago):
    return order(days_ago, shipped=days_ago - 1, tracking="DEMO123", status="Refunded")


def done(days_ago, total=25.0):
    return order(days_ago, shipped=days_ago - 1, tracking="DEMO123", total=total)


# (what happened, the rule that fires, the right next step, orders from one buyer, sync error)
CASES = [
    ("Paid order is late", "late_unshipped", "ship_order", [order(4)], None),
    ("Late order, but the Etsy login expired", "late_unshipped", "reconnect_etsy", [order(5)], LOGIN_EXPIRED),
    ("Late order, but Etsy blocks the sync", "late_unshipped", "slow_down_sync", [order(5)], TOO_MANY_REQUESTS),
    ("Late order and a new one to the same address", "late_unshipped", "combine_orders", [order(4), order(1, total=18)], None),
    ("Late order from a buyer with refunds", "late_unshipped", "review_buyer", [order(4), refunded(50), refunded(70), refunded(90)], None),
    ("Unpaid for 30 hours", "payment_not_completed", "message_buyer", [order(1.25, paid=False)], None),
    ("Unpaid for 3 days", "payment_not_completed", "message_buyer", [order(3, paid=False, total=60)], None),
    ("Paid again 10 minutes later", "payment_not_completed", "cancel_duplicate", [order(2, paid=False), order(1.993)], None),
    ("Paid again the next day", "payment_not_completed", "cancel_duplicate", [order(2.5, paid=False, total=42), order(1.5, total=42)], None),
    ("Unpaid, with an old order that is not a copy", "payment_not_completed", "message_buyer", [order(2, paid=False, total=42), done(120, total=15)], None),
    ("Shipped yesterday, no tracking", "missing_tracking", "add_tracking", [order(3, shipped=1)], None),
    ("Shipped 6 days ago, no tracking", "missing_tracking", "add_tracking", [order(8, shipped=6)], None),
    ("Shipped 25 days ago, no tracking", "missing_tracking", "message_buyer", [order(27, shipped=25)], None),
    ("On the way for 20 days, no tracking", "stuck_in_transit", "message_buyer", [order(22, shipped=20)], None),
    ("Three orders to one address", "buyer_velocity", "combine_orders", [order(0.5), order(0.4, total=30), order(0.3, total=12)], None),
    ("Three orders to three addresses", "buyer_velocity", "review_buyer",
     [order(0.5), order(0.4, address="22 Sample Road"), order(0.3, address="333 Test Avenue")], None),
    ("Four orders from a buyer with refunds", "buyer_velocity", "review_buyer",
     [order(0.5), order(0.4), order(0.3), order(0.2), refunded(45), refunded(60)], None),
    ("Many refunds in the shop", "refund_spike", "check_refunds",
     [refunded(5), refunded(8), refunded(9), done(10), done(12), done(15)], None),
    ("Etsy login expired", "sync_stale", "reconnect_etsy", [done(10)], LOGIN_EXPIRED),
    ("Etsy blocks the sync", "sync_stale", "slow_down_sync", [done(10)], TOO_MANY_REQUESTS),
]


def make_orders(number: int, shop: str = "demo-shop") -> list[Order]:
    """Turn case `number` into Order objects."""
    now = utc_now()
    orders = []
    for i, o in enumerate(CASES[number][3]):
        placed = now - timedelta(days=o["days_ago"])
        shipped = now - timedelta(days=o["shipped"]) if o["shipped"] is not None else None
        orders.append(Order(
            receipt_id=str(5000 + number * 10 + i),
            shop_name=shop,
            source="demo",
            created_at=placed,
            paid_at=placed if o["paid"] else None,
            shipped_at=shipped,
            status=o["status"],
            total_amount=o["total"],
            country="FI",
            buyer_name=f"Demo Buyer {number + 1}",
            buyer_id=f"buyer-{number + 1}",
            shipping_address=o["address"],
            tracking_code=o["tracking"],
            is_paid=o["paid"],
            is_shipped=shipped is not None,
        ))
    return orders


def save(orders: list[Order], sync_error: str | None, db_path: str) -> list[Alert]:
    """Store the orders and syncs, run the normal ShopWatch rules and return the alerts."""
    now = utc_now()
    good_sync = now - timedelta(days=3) if sync_error else now
    record_run(RunLog(started_at=good_sync, finished_at=good_sync, orders_fetched=len(orders)), db_path)
    if sync_error:
        for minutes in (30, 15, 0):
            failed = now - timedelta(minutes=minutes)
            record_run(RunLog(started_at=failed, finished_at=failed, ok=False, error_message=sync_error), db_path)
    upsert_orders_bulk(orders, db_path)
    alerts = evaluate_rules(orders, last_successful_run=good_sync, now=now)
    for alert in alerts:
        alert.id = insert_alert(alert, db_path)
    return alerts


def load_case(number: int, db_path: str) -> Alert:
    """Create a database with one case and return the alert to investigate."""
    alerts = save(make_orders(number), CASES[number][4], db_path)
    return next(a for a in alerts if a.rule_name == CASES[number][1])


def main():
    for end in ("", "-wal", "-shm"):
        Path(DEMO_DB + end).unlink(missing_ok=True)
    orders = []
    for number, (_, rule, _, _, sync_error) in enumerate(CASES):
        if not sync_error:
            orders += make_orders(number, "demo-refunds" if rule == "refund_spike" else "demo-shop")
    alerts = save(orders, None, DEMO_DB)
    print(f"Created {DEMO_DB} with {len(orders)} made-up orders and {len(alerts)} alerts.")


if __name__ == "__main__":
    main()
