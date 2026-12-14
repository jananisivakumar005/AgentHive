"""Seeded synthetic business dataset (blueprint §10).

The dataset is generated deterministically from a seed, with *planted*,
documented phenomena. The evaluation benchmark (Phase 6) derives its ground
truth from these, so "did the agents find the cause?" has a checkable answer.

Planted effects (see ``PLANTED_EFFECTS``):

1. ``north_electronics_decline`` — from 2025-07-01, ~45% of Electronics order
   lines in the North region disappear (lost distributor). Main cause of the
   H2-2025 North revenue decline.
2. ``home_returns_spike`` — Home-category lines ordered Oct-Dec 2025 are
   returned at ~18% vs ~4% baseline (defective batch).
3. ``summer_boost_ended_early`` — the "Summer Boost" campaign ran Jun-Aug 2024
   but only June in 2025; campaign days get +20% order volume. A confounder
   for Q3 year-over-year comparisons.
4. Background: +6% YoY growth, +35% Nov-Dec seasonality, weekend dip.

``restricted.employee_salaries`` exists only so tests can prove the read-only
role cannot reach it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import numpy as np

SEED = 42
START = date(2024, 1, 1)
END = date(2025, 12, 31)

REGIONS = [
    (1, "North", "N"),
    (2, "South", "S"),
    (3, "East", "E"),
    (4, "West", "W"),
    (5, "Central", "C"),
]
REGION_WEIGHTS = [0.24, 0.20, 0.22, 0.18, 0.16]

CATEGORIES: dict[str, tuple[float, float, float]] = {
    # category: (min price, max price, share of order lines)
    "Electronics": (80.0, 1200.0, 0.26),
    "Home": (15.0, 400.0, 0.22),
    "Apparel": (10.0, 150.0, 0.22),
    "Grocery": (2.0, 40.0, 0.18),
    "Sports": (12.0, 350.0, 0.12),
}
PRODUCTS_PER_CATEGORY = 12
N_CUSTOMERS = 3000
BASE_ORDERS_PER_DAY = 38.0

NORTH_DECLINE_START = date(2025, 7, 1)
NORTH_DECLINE_DROP = 0.45
HOME_SPIKE_START, HOME_SPIKE_END = date(2025, 10, 1), date(2025, 12, 31)
HOME_SPIKE_RATE, BASE_RETURN_RATE = 0.18, 0.04
CAMPAIGNS = [
    (1, "Summer Boost 2024", date(2024, 6, 1), date(2024, 8, 31), Decimal("50000.00")),
    (2, "Summer Boost 2025", date(2025, 6, 1), date(2025, 6, 30), Decimal("18000.00")),
    (3, "Holiday Push 2024", date(2024, 11, 15), date(2024, 12, 24), Decimal("40000.00")),
    (4, "Holiday Push 2025", date(2025, 11, 15), date(2025, 12, 24), Decimal("40000.00")),
]
SUMMER_UPLIFT = 0.20
HOLIDAY_SEASONALITY = 0.35
YOY_GROWTH = 0.06
WEEKEND_FACTOR = 0.85

PLANTED_EFFECTS: dict[str, dict[str, Any]] = {
    "north_electronics_decline": {
        "region": "North",
        "category": "Electronics",
        "start": NORTH_DECLINE_START.isoformat(),
        "line_drop_fraction": NORTH_DECLINE_DROP,
    },
    "home_returns_spike": {
        "category": "Home",
        "start": HOME_SPIKE_START.isoformat(),
        "end": HOME_SPIKE_END.isoformat(),
        "return_rate": HOME_SPIKE_RATE,
        "baseline_return_rate": BASE_RETURN_RATE,
    },
    "summer_boost_ended_early": {
        "campaign_2024": ["2024-06-01", "2024-08-31"],
        "campaign_2025": ["2025-06-01", "2025-06-30"],
        "order_uplift": SUMMER_UPLIFT,
    },
    "background": {
        "yoy_growth": YOY_GROWTH,
        "nov_dec_uplift": HOLIDAY_SEASONALITY,
        "weekend_factor": WEEKEND_FACTOR,
    },
}


@dataclass(slots=True)
class Dataset:
    regions: list[tuple[Any, ...]]
    products: list[tuple[Any, ...]]
    customers: list[tuple[Any, ...]]
    orders: list[tuple[Any, ...]]
    order_items: list[tuple[Any, ...]]
    returns: list[tuple[Any, ...]]
    campaigns: list[tuple[Any, ...]]
    salaries: list[tuple[Any, ...]]


def _in_campaign(d: date, names_prefix: str) -> bool:
    return any(name.startswith(names_prefix) and s <= d <= e for _, name, s, e, _ in CAMPAIGNS)


def _daily_rate(d: date) -> float:
    rate: float = BASE_ORDERS_PER_DAY * float((1 + YOY_GROWTH) ** ((d - START).days / 365.0))
    if d.month in (11, 12):
        rate *= 1 + HOLIDAY_SEASONALITY
    if d.weekday() >= 5:
        rate *= WEEKEND_FACTOR
    if _in_campaign(d, "Summer Boost"):
        rate *= 1 + SUMMER_UPLIFT
    return rate


def generate(seed: int = SEED) -> Dataset:  # noqa: PLR0915 - linear generator, clearer inline
    rng = np.random.default_rng(seed)

    regions = [(rid, name, code) for rid, name, code in REGIONS]

    products: list[tuple[Any, ...]] = []
    pid = 1
    for cat, (lo, hi, _) in CATEGORIES.items():
        for i in range(PRODUCTS_PER_CATEGORY):
            price = round(float(rng.uniform(lo, hi)), 2)
            cost = round(price * float(rng.uniform(0.55, 0.75)), 2)
            products.append(
                (
                    pid,
                    f"{cat[:3].upper()}-{i + 1:03d}",
                    f"{cat} item {i + 1}",
                    cat,
                    Decimal(str(price)),
                    Decimal(str(cost)),
                )
            )
            pid += 1
    by_cat: dict[str, list[tuple[Any, ...]]] = {c: [] for c in CATEGORIES}
    for p in products:
        by_cat[p[3]].append(p)
    cat_names = list(CATEGORIES)
    cat_probs = np.array([CATEGORIES[c][2] for c in cat_names])
    cat_probs /= cat_probs.sum()

    customers: list[tuple[Any, ...]] = []
    cust_region = rng.choice([r[0] for r in REGIONS], size=N_CUSTOMERS, p=REGION_WEIGHTS)
    for cid in range(1, N_CUSTOMERS + 1):
        segment = "business" if rng.random() < 0.18 else "consumer"
        signup = START - timedelta(days=int(rng.integers(0, 900)))
        customers.append((cid, f"Customer {cid:05d}", int(cust_region[cid - 1]), segment, signup))

    orders: list[tuple[Any, ...]] = []
    items: list[tuple[Any, ...]] = []
    returns: list[tuple[Any, ...]] = []
    oid = iid = rtid = 1
    d = START
    while d <= END:
        n_orders = int(rng.poisson(_daily_rate(d)))
        for _ in range(n_orders):
            cid = int(rng.integers(1, N_CUSTOMERS + 1))
            region_id = int(cust_region[cid - 1])
            ts = datetime.combine(d, time(int(rng.integers(7, 23)), int(rng.integers(0, 60))))
            lines: list[tuple[Any, ...]] = []
            for _line in range(int(rng.integers(1, 5))):
                cat = cat_names[int(rng.choice(len(cat_names), p=cat_probs))]
                # Planted effect 1: North Electronics lines lost after cutoff.
                if (
                    cat == "Electronics"
                    and region_id == 1
                    and d >= NORTH_DECLINE_START
                    and rng.random() < NORTH_DECLINE_DROP
                ):
                    continue
                prod = by_cat[cat][int(rng.integers(0, PRODUCTS_PER_CATEGORY))]
                qty = int(rng.integers(1, 4)) if cat != "Grocery" else int(rng.integers(1, 9))
                discount = Decimal("0.10") if _in_campaign(d, "Summer Boost") else Decimal("0")
                lines.append((prod, cat, qty, discount))
            if not lines:
                continue
            channel = "online" if rng.random() < 0.62 else "store"
            orders.append((oid, cid, region_id, ts, channel))
            for prod, cat, qty, discount in lines:
                items.append((iid, oid, prod[0], qty, prod[4], discount))
                # Planted effect 2: Home returns spike.
                rate = (
                    HOME_SPIKE_RATE
                    if cat == "Home" and HOME_SPIKE_START <= d <= HOME_SPIKE_END
                    else BASE_RETURN_RATE
                )
                if rng.random() < rate:
                    ret_date = d + timedelta(days=int(rng.integers(3, 30)))
                    reason = (
                        "defective"
                        if cat == "Home" and rate == HOME_SPIKE_RATE and rng.random() < 0.8
                        else str(
                            rng.choice(["changed_mind", "wrong_size", "defective", "late_delivery"])
                        )
                    )
                    returns.append((rtid, iid, ret_date, qty, reason))
                    rtid += 1
                iid += 1
            oid += 1
        d += timedelta(days=1)

    campaigns = [(cid, name, s, e, budget, "all") for cid, name, s, e, budget in CAMPAIGNS]
    salaries = [
        (i, f"Employee {i:03d}", Decimal(str(round(float(rng.uniform(30_000, 150_000)), 2))))
        for i in range(1, 41)
    ]
    return Dataset(regions, products, customers, orders, items, returns, campaigns, salaries)


DDL = """
DROP SCHEMA IF EXISTS sales CASCADE;
DROP SCHEMA IF EXISTS marketing CASCADE;
DROP SCHEMA IF EXISTS restricted CASCADE;
CREATE SCHEMA sales;
CREATE SCHEMA marketing;
CREATE SCHEMA restricted;

CREATE TABLE sales.regions (
  region_id smallint PRIMARY KEY, name text NOT NULL UNIQUE, code char(1) NOT NULL UNIQUE);
CREATE TABLE sales.products (
  product_id integer PRIMARY KEY, sku text NOT NULL UNIQUE, name text NOT NULL,
  category text NOT NULL, unit_price numeric(10,2) NOT NULL CHECK (unit_price > 0),
  unit_cost numeric(10,2) NOT NULL CHECK (unit_cost > 0));
CREATE TABLE sales.customers (
  customer_id integer PRIMARY KEY, name text NOT NULL,
  region_id smallint NOT NULL REFERENCES sales.regions,
  segment text NOT NULL CHECK (segment IN ('consumer','business')), signup_date date NOT NULL);
CREATE TABLE sales.orders (
  order_id integer PRIMARY KEY, customer_id integer NOT NULL REFERENCES sales.customers,
  region_id smallint NOT NULL REFERENCES sales.regions, ordered_at timestamp NOT NULL,
  channel text NOT NULL CHECK (channel IN ('online','store')));
CREATE TABLE sales.order_items (
  order_item_id integer PRIMARY KEY, order_id integer NOT NULL REFERENCES sales.orders,
  product_id integer NOT NULL REFERENCES sales.products, quantity integer NOT NULL CHECK (quantity > 0),
  unit_price numeric(10,2) NOT NULL, discount numeric(4,2) NOT NULL DEFAULT 0);
CREATE TABLE sales.returns (
  return_id integer PRIMARY KEY, order_item_id integer NOT NULL REFERENCES sales.order_items,
  returned_on date NOT NULL, quantity integer NOT NULL, reason text NOT NULL);
CREATE TABLE marketing.campaigns (
  campaign_id integer PRIMARY KEY, name text NOT NULL, start_date date NOT NULL,
  end_date date NOT NULL, budget numeric(12,2) NOT NULL, target_region text NOT NULL);
CREATE TABLE restricted.employee_salaries (
  employee_id integer PRIMARY KEY, name text NOT NULL, annual_salary numeric(12,2) NOT NULL);

CREATE INDEX ix_orders_ordered_at ON sales.orders (ordered_at);
CREATE INDEX ix_orders_region ON sales.orders (region_id);
CREATE INDEX ix_order_items_order ON sales.order_items (order_id);
CREATE INDEX ix_order_items_product ON sales.order_items (product_id);
CREATE INDEX ix_returns_item ON sales.returns (order_item_id);

COMMENT ON TABLE sales.orders IS 'One row per customer order. Revenue = sum(order_items.quantity * unit_price * (1 - discount)).';
COMMENT ON TABLE sales.returns IS 'Returned order lines.';
COMMENT ON TABLE marketing.campaigns IS 'Marketing campaigns and their date ranges.';
"""

GRANTS = """
REVOKE ALL ON SCHEMA restricted FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA sales, marketing TO {reader};
GRANT SELECT ON ALL TABLES IN SCHEMA sales, marketing TO {reader};
"""

TABLE_ORDER: list[tuple[str, str, list[str]]] = [
    ("regions", "sales", ["region_id", "name", "code"]),
    ("products", "sales", ["product_id", "sku", "name", "category", "unit_price", "unit_cost"]),
    ("customers", "sales", ["customer_id", "name", "region_id", "segment", "signup_date"]),
    ("orders", "sales", ["order_id", "customer_id", "region_id", "ordered_at", "channel"]),
    (
        "order_items",
        "sales",
        ["order_item_id", "order_id", "product_id", "quantity", "unit_price", "discount"],
    ),
    ("returns", "sales", ["return_id", "order_item_id", "returned_on", "quantity", "reason"]),
    (
        "campaigns",
        "marketing",
        ["campaign_id", "name", "start_date", "end_date", "budget", "target_region"],
    ),
    ("employee_salaries", "restricted", ["employee_id", "name", "annual_salary"]),
]
