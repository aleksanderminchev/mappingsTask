"""Tests for tools/dbt_lint.py: each rule fires on a bad model and stays quiet on a clean one.

The fixture is a small layered dbt project that follows best practice:
    models/staging/stg_orders.sql, stg_customers.sql   (read sources)
    models/marts/clean.sql                             (reads staging models)
Each test adds one model (default: models/marts/m.sql) and checks which rule codes fire for it.
"""
from pathlib import Path

import pytest

from tools.dbt_lint import lint_project, main

SCHEMA_YML = """
version: 2
sources:
  - name: raw
    tables:
      - name: orders
      - name: customers
models:
  - name: stg_orders
    description: One row per order.
    columns:
      - name: id
        data_tests: [unique, not_null]
      - name: customer_id
      - name: amount
      - name: status
  - name: stg_customers
    description: One row per customer.
    columns:
      - name: id
        tests: [unique, not_null]
      - name: first_name
      - name: last_name
  - name: clean
    description: Orders with customer names.
    columns:
      - name: order_id
        data_tests: [unique, not_null]
      - name: customer_id
      - name: full_name
      - name: amount
"""

STG_ORDERS = """
with source as (
    select * from {{ source('raw', 'orders') }}
),
renamed as (
    select id, customer_id, amount, status from source
)
select * from renamed
"""

STG_CUSTOMERS = """
with source as (
    select * from {{ source('raw', 'customers') }}
),
renamed as (
    select id, first_name, last_name from source
)
select * from renamed
"""

CLEAN = """
with orders as (
    select * from {{ ref('stg_orders') }}
),
customers as (
    select * from {{ ref('stg_customers') }}
),
final as (
    select
        o.id as order_id,
        c.id as customer_id,
        coalesce(c.first_name, '') || coalesce(c.last_name, '') as full_name,
        cast(o.amount as decimal(18, 2)) as amount
    from orders as o
    left join customers as c on o.customer_id = c.id
    where o.status is not null
)
select * from final
"""


def make_project(tmp_path: Path, models: dict[str, str], extra_yml: str = "") -> Path:
    """models maps a path under models/ (with or without folder, without .sql) to SQL text."""
    (tmp_path / "dbt_project.yml").write_text("name: t\nmodel-paths: ['models']\nseed-paths: ['seeds']\n")
    for d in ("models/staging", "models/marts", "seeds"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    (tmp_path / "seeds" / "raw_payments.csv").write_text("id\n1\n")
    (tmp_path / "models" / "schema.yml").write_text(SCHEMA_YML)
    if extra_yml:
        (tmp_path / "models" / "extra.yml").write_text(extra_yml)
    base = {"staging/stg_orders": STG_ORDERS, "staging/stg_customers": STG_CUSTOMERS, "marts/clean": CLEAN}
    for rel, sql in {**base, **models}.items():
        p = tmp_path / "models" / f"{rel}.sql"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(sql)
    return tmp_path


def codes(tmp_path: Path, sql: str, rel: str = "marts/m", extra_yml: str = "") -> set[str]:
    findings = lint_project(make_project(tmp_path, {rel: sql}, extra_yml))
    return {f.code for f in findings if f.file == f"models/{rel}.sql"}


# ---------------------------------------------------------------- baseline

def test_clean_layered_project_has_no_errors_or_warnings(tmp_path):
    findings = lint_project(make_project(tmp_path, {}))
    assert [str(f) for f in findings if f.severity != "INFO"] == []


# ---------------------------------------------------------------- conversion and SQL rules

@pytest.mark.parametrize("code, sql", [
    ("DBT001", "select 1 as a;"),
    ("DBT002", "select * from {{ ref('does_not_exist') }}"),
    ("DBT003", "select * from {{ source('raw', 'nope') }}"),
    ("DBT004", "select * from raw.orders"),
    ("DBT004", "select * from orders"),
    ("DBT005", "with o as (select * from {{ ref('stg_orders') }}) select id from o"),
    ("DBT006", "select * from {{ ref('stg_orders') }}"),
    ("SQL001", "select from where ((("),
    ("SQL002", "select id from {{ ref('stg_orders') }} where status = null"),
    ("SQL003", "select id, name as id from {{ ref('stg_orders') }}"),
    ("SQL004", "select customer_id, sum(amount) as total from {{ ref('stg_orders') }}"),
    ("SQL005", "select o.id from {{ ref('stg_orders') }} o left join {{ ref('clean') }} c on o.id = c.order_id where c.amount > 0"),
    ("SQL006", "select id from {{ ref('stg_orders') }} union select order_id from {{ ref('clean') }}"),
    ("SQL007", "select id from {{ ref('stg_orders') }} where id not in (select order_id from {{ ref('clean') }})"),
    ("SQL008", "select first_name || last_name as n from {{ ref('stg_customers') }}"),
    ("SQL009", "select customer_id, first(status) as s from {{ ref('stg_orders') }} group by customer_id"),
    ("SQL010", "select cast(amount as decimal) as a from {{ ref('stg_orders') }}"),
    ("SQL011", "with s as (select * from {{ ref('stg_orders') }} order by id) select id from s"),
    ("SQL012", "select count(*) as n from {{ ref('stg_orders') }}"),
    ("INF001", "select $$RUN_DATE as d from {{ ref('stg_orders') }}"),
    ("INF001", "select SYSDATE as d from {{ ref('stg_orders') }}"),
    ("INF002", "select date_diff(a, b, 'DD') as d from {{ ref('stg_orders') }}"),
    ("INF003", "select strptime(ordered_at, 'YYYY-MM-DD HH24:MI:SS') as t from {{ ref('stg_orders') }}"),
    ("CNV001", "-- UNSUPPORTED: Router DEFAULT group (P2)\nselect id from {{ ref('stg_orders') }}"),
])
def test_rule_fires(tmp_path, code, sql):
    assert code in codes(tmp_path, sql)


def test_seed_ref_is_valid(tmp_path):
    assert "DBT002" not in codes(tmp_path, "select id from {{ ref('raw_payments') }}")


def test_is_null_filter_on_left_join_is_allowed(tmp_path):
    # `where c.x is null` is the anti-join idiom, not an accidental inner join.
    sql = "select o.id from {{ ref('stg_orders') }} o left join {{ ref('clean') }} c on o.id = c.order_id where c.order_id is null"
    assert "SQL005" not in codes(tmp_path, sql)


def test_window_aggregate_is_not_a_missing_group_by(tmp_path):
    sql = "select id, sum(amount) over (partition by customer_id) as running from {{ ref('stg_orders') }}"
    assert "SQL004" not in codes(tmp_path, sql)


def test_keywords_inside_strings_and_comments_are_ignored(tmp_path):
    sql = "-- uses DECODE semantics\nselect 'IIF(' as label from {{ ref('stg_orders') }}"
    assert "INF002" not in codes(tmp_path, sql)


def test_select_star_from_final_cte_is_allowed(tmp_path):
    sql = "with final as (select id from {{ ref('stg_orders') }}) select * from final"
    assert "DBT006" not in codes(tmp_path, sql)


# ---------------------------------------------------------------- dbt best-practice rules

IMPORT = "with o as (select * from {{ ref('stg_orders') }}) "


@pytest.mark.parametrize("code, rel, sql", [
    ("BP001", "marts/BadName", IMPORT + "select id from o"),
    ("BP002", "marts/stg_misplaced", "with s as (select * from {{ source('raw', 'orders') }}) select id from s"),
    ("BP002", "staging/orders_no_prefix", "with s as (select * from {{ source('raw', 'orders') }}) select id from s"),
    ("BP003", "marts/m", "with s as (select * from {{ source('raw', 'orders') }}) select id from s"),
    ("BP004", "staging/stg_m", "with s as (select * from {{ ref('stg_orders') }}) select id from s"),
    ("BP004", "intermediate/int_m", "with c as (select * from {{ ref('clean') }}) select order_id from c"),
    ("BP005", "marts/m", "with s as (select * from {{ source('raw', 'orders') }}), o as (select * from {{ ref('stg_orders') }}) "
                         "select s.id from s join o on s.id = o.id"),
    ("BP006", "marts/m", "select 1 as a"),
    ("BP007", "marts/m", "select id from {{ ref('stg_orders') }}"),
    ("BP008", "marts/m", IMPORT + ", c as (select * from {{ ref('stg_customers') }}) select o.id from o, c"),
    ("BP013", "marts/m", IMPORT + "select o.id from o " + " ".join(f"join o as o{i} on o.id = o{i}.id" for i in range(7))),
    ("BP014", "marts/m", IMPORT + "select distinct id from o"),
])
def test_best_practice_rule_fires(tmp_path, code, rel, sql):
    assert code in codes(tmp_path, sql, rel)


M_YML = """
version: 2
models:
  - name: m
    columns:
      - name: id
      - name: not_produced
"""


def test_yaml_rules_fire(tmp_path):
    found = codes(tmp_path, IMPORT + "select id from o", extra_yml=M_YML)
    assert {"BP009", "BP010", "BP011"} <= found


def test_yaml_documents_missing_model(tmp_path):
    findings = lint_project(make_project(tmp_path, {}, "version: 2\nmodels:\n  - name: ghost\n"))
    assert any(f.code == "BP012" and "ghost" in f.message for f in findings)


def test_output_columns_followed_through_select_star(tmp_path):
    # clean.sql ends in `select * from final`; its documented columns must be resolved through the CTE.
    findings = lint_project(make_project(tmp_path, {}))
    assert not any(f.code == "BP011" for f in findings)


def test_staging_may_ref_a_seed(tmp_path):
    sql = "with s as (select * from {{ ref('raw_payments') }}) select id from s"
    assert "BP004" not in codes(tmp_path, sql, "staging/stg_payments")


def test_inline_suppression(tmp_path):
    sql = "-- dbt-lint: ignore BP007, DBT006\nselect * from {{ ref('stg_orders') }}"
    found = codes(tmp_path, sql)
    assert "BP007" not in found and "DBT006" not in found and "DBT005" in found


# ---------------------------------------------------------------- reference project (read-only) and CLI

# The hand-written reference project is a false-positive guard. It is only ever READ, never modified.
# Its known best-practice gaps are listed here explicitly, so any other finding fails the test.
REFERENCE_EXPECTED = {
    # True positive: schema.yml documents `total_order_amount`, but customers.sql outputs `customer_lifetime_value`.
    ("models/customers.sql", "BP011"),
    # Staging models are documented without a description.
    ("models/staging/stg_customers.sql", "BP009"),
    ("models/staging/stg_orders.sql", "BP009"),
    ("models/staging/stg_payments.sql", "BP009"),
}


def test_reference_jaffle_shop_findings_are_known():
    ref = Path(__file__).resolve().parents[1] / "reference" / "jaffle_shop_duckdb"
    if not ref.exists():
        pytest.skip("reference project not cloned")
    found = {(f.file, f.code) for f in lint_project(ref) if f.severity != "INFO"}
    assert found == REFERENCE_EXPECTED


def test_exit_code(tmp_path):
    root = make_project(tmp_path, {"marts/bad": "select * from orders"})
    assert main([str(root)]) == 1
    (root / "models" / "marts" / "bad.sql").unlink()
    assert main([str(root)]) == 0
    assert main([str(root), "--strict"]) == 0


def test_inf002_date_diff_only_for_informatica_argument_order():
    from tools.dbt_lint import strip_comments_and_strings, text_rules
    def codes(sql):
        return [f.code for f in text_rules("m.sql", sql, strip_comments_and_strings(sql))]
    assert "INF002" in codes("select DATE_DIFF(a, b, 'DD') from t")
    assert "INF002" not in codes("select date_diff('millisecond', b, a) from t")
