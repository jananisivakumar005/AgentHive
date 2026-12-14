"""The seeded dataset must be deterministic and must contain its planted effects,
because the Phase 6 benchmark derives ground truth from them."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

import pytest

from agenthive.seed.bizdata import Dataset, generate


@pytest.fixture(scope="module")
def data() -> Dataset:
    return generate(42)


def test_deterministic() -> None:
    a, b = generate(7), generate(7)
    assert a.orders[:50] == b.orders[:50] and len(a.order_items) == len(b.order_items)
    assert len(generate(8).orders) != len(a.orders) or generate(8).orders[:5] != a.orders[:5]


def test_referential_integrity(data: Dataset) -> None:
    order_ids = {o[0] for o in data.orders}
    product_ids = {p[0] for p in data.products}
    item_ids = {i[0] for i in data.order_items}
    assert all(i[1] in order_ids and i[2] in product_ids for i in data.order_items)
    assert all(r[1] in item_ids for r in data.returns)
    assert {i[1] for i in data.order_items} == order_ids  # no empty orders


def _category(data: Dataset) -> dict[int, str]:
    return {p[0]: p[3] for p in data.products}


def test_north_electronics_decline(data: Dataset) -> None:
    cat = _category(data)
    order_meta = {o[0]: (o[2], o[3].date()) for o in data.orders}
    monthly: dict[bool, float] = defaultdict(float)
    for _, oid, pid, qty, price, disc in data.order_items:
        region, d = order_meta[oid]
        if region == 1 and cat[pid] == "Electronics" and d >= date(2025, 1, 1):
            monthly[d >= date(2025, 7, 1)] += qty * float(price) * (1 - float(disc))
    assert monthly[True] / 6 < 0.75 * (monthly[False] / 6)


def test_home_returns_spike(data: Dataset) -> None:
    cat = _category(data)
    order_date = {o[0]: o[3].date() for o in data.orders}
    returned = {r[1] for r in data.returns}
    spike = [
        i
        for i in data.order_items
        if cat[i[2]] == "Home" and date(2025, 10, 1) <= order_date[i[1]] <= date(2025, 12, 31)
    ]
    base = [
        i for i in data.order_items if cat[i[2]] == "Home" and order_date[i[1]] < date(2025, 10, 1)
    ]
    spike_rate = sum(i[0] in returned for i in spike) / len(spike)
    base_rate = sum(i[0] in returned for i in base) / len(base)
    assert spike_rate > 3 * base_rate
    assert 0.14 < spike_rate < 0.22
