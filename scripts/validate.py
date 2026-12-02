"""Compare the generated models with the newer Jaffle Shop reference.

    python scripts/validate.py <generated warehouse.duckdb> <reference jaffle.duckdb>

Both databases are opened read-only. Every check returns one number and has an
expected value, plus a kind:
  =   the same values as the reference
  ≈   the reference value after a known, XML-caused transformation (swap, /100, rounding)
  Δ   an expected difference, explained in docs/07_validation_results.md
  inv an invariant for targets with no reference counterpart (ENRICHED)
Exit code 1 if any check does not have its expected value.
"""
from __future__ import annotations

import sys

import duckdb


def diff(a: str, b: str) -> str:
    """Rows in a but not b, plus rows in b but not a (multiset-aware via EXCEPT ALL)."""
    return f"select (select count(*) from ({a} except all {b})) + (select count(*) from ({b} except all {a}))"


DAY = "date_trunc('day', {})"

CHECKS: list[tuple[str, str, str, str, int]] = [
    # target, check, kind, sql, expected
    ("STG_CUSTOMERS", "all columns", "=",
     diff("select customer_id, customer_name from stg_customers",
          "select customer_id, customer_name from ref.stg_customers"), 0),
    ("STG_ORDER_ITEMS", "all columns", "=",
     diff("select order_item_id, order_id, product_id from stg_order_items",
          "select order_item_id, order_id, product_id from ref.stg_order_items"), 0),
    ("STG_ORDERS", "ids, ordered_at_day", "=",
     diff("select order_id, customer_id, location_id, ordered_at_day from stg_orders",
          f"select order_id, customer_id, location_id, {DAY.format('ordered_at')} from ref.stg_orders"), 0),
    ("STG_ORDERS", "SUBTOTAL/TAX_PAID/ORDER_TOTAL hold cents (swap F1)", "≈",
     diff("select order_id, subtotal, tax_paid, order_total from stg_orders",
          "select order_id, subtotal_cents, tax_paid_cents, order_total_cents from ref.stg_orders"), 0),
    ("STG_ORDERS", "*_CENTS hold dollars, rounded to the column scale (F1, F6)", "≈",
     diff("select order_id, subtotal_cents, tax_paid_cents, order_total_cents from stg_orders",
          "select order_id, round(subtotal), round(tax_paid), order_total from ref.stg_orders"), 0),
    ("STG_ORDERS", "rows where TAX_PAID_CENTS lost its decimals (F6)", "Δ",
     "select count(*) from stg_orders s join ref.stg_orders r using (order_id) where s.tax_paid_cents <> r.tax_paid",
     -1),
    ("STG_PRODUCTS", "id, name, type, description", "=",
     diff("select product_id, product_name, product_type, product_description from stg_products",
          "select product_id, product_name, product_type, product_description from ref.stg_products"), 0),
    ("STG_PRODUCTS", "PRODUCT_PRICE = cents, PRODUCT_PRICE_CENTS = dollars (swap F1); flags 1/0", "≈",
     diff("select product_id, product_price, product_price_cents, is_food_item, is_drink_item from stg_products",
          "select product_id, product_price * 100, round(product_price), is_food_item::int, is_drink_item::int "
          "from ref.stg_products"), 0),
    ("STG_SUPPLIES", "id, product, name, cost (multiset; supply_id is not unique)", "=",
     diff("select supply_id, product_id, supply_name, supply_cost from stg_supplies",
          "select supply_id, product_id, supply_name, supply_cost from ref.stg_supplies"), 0),
    ("STG_SUPPLIES", "SUPPLY_COST_CENTS = cost * 100", "≈",
     diff("select supply_id, product_id, supply_cost_cents from stg_supplies",
          "select supply_id, product_id, supply_cost * 100 from ref.stg_supplies"), 0),
    ("STG_SUPPLIES", "IS_PERISHABLE = 1 rows (reference has perishable supplies)", "Δ",
     "select count(*) from stg_supplies where is_perishable = 1", 0),
    ("STG_LOCATIONS", "id, name, tax rate, opened date", "=",
     diff("select location_id, location_name, tax_rate, opened_date from stg_locations",
          "select location_id, location_name, tax_rate::decimal(6,4), opened_date from ref.stg_locations"), 0),
    ("STG_LOCATIONS", "REGION values other than AMER (all rates < 0.09)", "Δ",
     "select count(*) from stg_locations where region <> 'AMER'", 0),
    ("PRODUCTS", "same as STG_PRODUCTS", "≈",
     diff("select * from products", "select * from stg_products"), 0),
    ("SUPPLIES", "same as STG_SUPPLIES", "≈",
     diff("select * from supplies", "select * from stg_supplies"), 0),
    ("ORDER_ITEMS", "rows", "=", "select (select count(*) from order_items) - (select count(*) from ref.order_items)", 0),
    ("ORDER_ITEMS", "ids, day, name, price*100, supply cost, flags", "≈",
     diff("select order_item_id, order_id, product_id, ordered_at_day, product_name, product_price, "
          "supply_cost_per_product, is_food_item, is_drink_item from order_items",
          f"select order_item_id, order_id, product_id, {DAY.format('ordered_at')}, product_name, product_price * 100, "
          "supply_cost, is_food_item::int, is_drink_item::int from ref.order_items"), 0),
    ("ORDERS", "rows missing vs reference (item-less orders, F2)", "Δ",
     "select count(*) from ref.orders where order_id not in (select order_id from orders)", 483),
    ("ORDERS", "missing orders that DO have items (must be none)", "=",
     "select count(*) from ref.orders where order_id not in (select order_id from orders) and count_order_items > 0", 0),
    ("ORDERS", "ids, day, item flags on common orders", "=",
     diff("select order_id, customer_id, location_id, ordered_at_day, has_food_items, has_drink_items from orders",
          f"select order_id, customer_id, location_id, {DAY.format('ordered_at')}, is_food_order::int, is_drink_order::int "
          "from ref.orders where count_order_items > 0"), 0),
    ("ORDERS", "SUBTOTAL/TAX_PAID/ORDER_TOTAL = STG *_CENTS (dollars) / 100 again, rounded to 2 dp (F1, F6)", "≈",
     diff("select order_id, subtotal, tax_paid, order_total from orders",
          "select order_id, round(subtotal) / 100, round(tax_paid) / 100, round(order_total / 100, 2) "
          "from ref.orders where count_order_items > 0"), 0),
    ("ORDERS", "ORDER_ITEMS_SUBTOTAL = cents, ORDER_COST = dollars", "≈",
     diff("select order_id, order_items_subtotal, order_cost from orders",
          "select order_id, order_items_subtotal * 100, order_cost from ref.orders where count_order_items > 0"), 0),
    ("ORDERS", "CUSTOMER_ORDER_NUMBER non-NULL rows (cross-row counter flagged, C17)", "Δ",
     "select count(customer_order_number) from orders", 0),
    ("CUSTOMERS", "ids, name, order count, first/last date, type", "=",
     diff("select customer_id, customer_name, lifetime_orders, first_order_date, last_order_date, customer_type from customers",
          f"select customer_id, customer_name, count_lifetime_orders, {DAY.format('first_ordered_at')}, "
          f"{DAY.format('last_ordered_at')}, customer_type from ref.customers"), 0),
    ("CUSTOMERS", "LIFETIME_SPEND etc. in cents (sums of the STG cents columns)", "≈",
     diff("select customer_id, lifetime_spend, lifetime_spend_pretax, lifetime_tax_paid from customers",
          "select customer_id, lifetime_spend * 100, round(lifetime_spend_pretax * 100), "
          "lifetime_tax_paid * 100 from ref.customers"), 0),
    # ENRICHED: no reference counterpart, invariants only
    ("ORDER_ITEM_ENRICHED", "rows = reference order_items", "inv",
     "select (select count(*) from order_item_enriched) - (select count(*) from ref.order_items)", 0),
    ("ORDER_ITEM_ENRICHED", "item revenue per order = reference price * 100", "inv",
     diff("select order_id, sum(item_revenue) from order_item_enriched group by 1",
          "select order_id, sum(product_price) * 100 from ref.order_items group by 1"), 0),
    ("PRODUCT_DAILY_PERFORMANCE", "revenue per product per day = reference", "inv",
     diff("select product_id, ordered_at_day, units_sold, revenue from product_daily_performance",
          f"select product_id, {DAY.format('ordered_at')}, count(*), sum(product_price) * 100 "
          "from ref.order_items group by all"), 0),
    ("PRODUCT_DAILY_PERFORMANCE", "MARGIN_PCT column holds the perishable flag (swap F1): non-0/1 values", "Δ",
     "select count(*) from product_daily_performance where margin_pct not in (0, 1)", 0),
    ("ORDER_FINANCIALS", "same order ids as ORDERS", "inv",
     diff("select order_id from order_financials", "select order_id from orders"), 0),
    ("ORDER_FINANCIALS", "orders not in band HIGH (cents compared with 50, F1)", "Δ",
     "select count(*) from order_financials where order_value_band <> 'HIGH'", 0),
    ("CUSTOMER_360", "rows = reference customers", "inv",
     "select (select count(*) from customer_360) - (select count(*) from ref.customers)", 0),
    ("CUSTOMER_360", "order count and first/last day = ORDER_FINANCIALS per customer", "inv",
     diff("select customer_id, count_lifetime_orders, first_ordered_at, last_ordered_at from customer_360",
          "select customer_id, count(*), min(ordered_at_day), max(ordered_at_day) from order_financials group by 1"), 0),
    ("CUSTOMER_360", "LIFETIME_SPEND column = Σ tax (3-way rotation F1)", "inv",
     diff("select customer_id, lifetime_spend from customer_360",
          "select customer_id, sum(order_tax_paid) from order_financials group by 1"), 0),
    ("CUSTOMER_360", "RECENCY_DAYS = days from last order to run_date 2025-12-31", "inv",
     diff("select customer_id, recency_days from customer_360",
          "select customer_id, date_diff('day', max(ordered_at_day), timestamp '2025-12-31') "
          "from order_financials group by 1"), 0),
    ("STORE_DAILY_KPIS", "orders per location per day = ORDER_FINANCIALS", "inv",
     diff("select location_id, ordered_at_day, orders_count from store_daily_kpis",
          "select location_id, ordered_at_day, count(*) from order_financials group by 1, 2"), 0),
    ("STORE_DAILY_KPIS", "UNIQUE_CUSTOMERS non-zero (always 0: previous-row compare, F3)", "Δ",
     "select count(*) from store_daily_kpis where unique_customers <> 0", 0),
]


def run(generated: str, reference: str) -> list[tuple]:
    con = duckdb.connect(generated, read_only=True)
    con.execute(f"attach '{reference.replace(chr(39), chr(39) * 2)}' as ref (read_only)")   # quote-safe path
    results = []
    for target, name, kind, sql, expected in CHECKS:
        try:
            value = con.execute(sql).fetchone()[0]
            ok = expected == -1 or value == expected     # -1: informational count
        except duckdb.Error as e:
            value, ok = f"error: {e}".splitlines()[0][:80], False
        results.append((target, name, kind, value, expected, ok))
    con.close()
    return results


def main() -> int:
    results = run(sys.argv[1], sys.argv[2])
    print("| Target | Check | Kind | Value | Expected | OK |\n|---|---|---|---|---|---|")
    for target, name, kind, value, expected, ok in results:
        print(f"| {target} | {name} | {kind} | {value} | {'(info)' if expected == -1 else expected} | "
              f"{'✅' if ok else '❌'} |")
    failed = sum(not r[-1] for r in results)
    print(f"\n{len(results) - failed}/{len(results)} checks as expected", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
