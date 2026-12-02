"""Expression translator tests. Every SQL result is executed in DuckDB.

Rows are given as {port: (informatica_datatype, value)}; the helper builds a
one-row table with those columns and evaluates the translated expression.
"""
from datetime import datetime
from pathlib import Path

import duckdb
import pytest

from converter.expressions import (Translator, Unsupported, convert_date_mask, parameter_default, parameter_sql,
                                   parse_expression, tokenize, translate, translate_condition,
                                   translate_ports)
from converter.model import Field
from converter.parser import parse

DUCK = {"string": "VARCHAR", "decimal": "DECIMAL(18,4)", "double": "DOUBLE",
        "integer": "INTEGER", "date/time": "TIMESTAMP"}


def run(expr: str, row: dict | None = None, *, condition=False, **kw):
    row = row or {"DUMMY": ("integer", 0)}
    types = {k: t for k, (t, _) in row.items()}
    cols = ", ".join(f"CAST(? AS {DUCK[t]}) AS {k.lower()}" for k, (t, _) in row.items())
    sql = (translate_condition if condition else translate)(expr, types=types, **kw)
    return duckdb.execute(f"WITH t AS (SELECT {cols}) SELECT {sql} FROM t",
                          [v for _, v in row.values()]).fetchone()[0]


def num(v):
    return {"X": ("decimal", v)}


# ───────────── IIF and NULL handling ─────────────

@pytest.mark.parametrize("x,expected", [(2, "big"), (0, "small"), (None, "small")])
def test_iif_null_condition_takes_else(x, expected):
    assert run("IIF(X > 1, 'big', 'small')", num(x)) == expected


@pytest.mark.parametrize("rate,region", [(0.2, "EMEA"), (0.15, "EMEA"), (0.1, "APAC"),
                                         (0.05, "AMER"), (None, "AMER")])
def test_nested_iif(rate, region):
    expr = "IIF(TAX_RATE >= 0.15,'EMEA', IIF(TAX_RATE >= 0.09,'APAC','AMER'))"
    assert run(expr, {"TAX_RATE": ("decimal", rate)}) == region


def test_iif_two_args_defaults_by_type():
    assert run("IIF(X > 1, 5)", num(0)) == 0
    assert run("IIF(X > 1, 'a')", num(0)) == ""


@pytest.mark.parametrize("flag,expected", [(2, "y"), (0, "n"), (None, "n")])
def test_numeric_condition_is_nonzero(flag, expected):
    assert run("IIF(FLAG, 'y', 'n')", {"FLAG": ("integer", flag)}) == expected


@pytest.mark.parametrize("x,expected", [(None, 1), (3, 0)])
def test_isnull_as_value_is_integer(x, expected):
    assert run("ISNULL(X)", num(x)) == expected


def test_not_isnull_condition():
    assert run("NOT ISNULL(X)", num(None), condition=True) is False
    assert run("NOT ISNULL(X)", num(1), condition=True) is True


def test_comparison_with_null_is_null_value():
    assert run("X = 1", num(None)) is None


# ───────────── operators ─────────────

@pytest.mark.parametrize("expr,expected", [
    ("1 + 2 * 3", 7), ("(1 + 2) * 3", 9), ("-2 * 3", -6), ("10 - 4 - 3", 3),
    ("7 % 3", 1), ("8 / 2 / 2", 2),
])
def test_arithmetic_precedence(expr, expected):
    assert run(expr) == expected


def test_integer_division_is_not_truncated():
    assert run("SUBTOTAL_IN/100", {"SUBTOTAL_IN": ("integer", 1250)}) == 12.5


def test_and_binds_tighter_than_or():
    row = {"A": ("integer", 2), "B": ("integer", 0)}
    assert run("IIF(A = 1 OR A = 2 AND B = 3, 1, 0)", row) == 0
    assert run("IIF((A = 1 OR A = 2) AND B = 0, 1, 0)", row) == 1


@pytest.mark.parametrize("a,b,expected", [("x", "y", "xy"), ("x", None, "x"),
                                          (None, "y", "y"), (None, None, None)])
def test_concat_null_as_empty_unless_both_null(a, b, expected):
    assert run("A || B", {"A": ("string", a), "B": ("string", b)}) == expected


def test_not_equal_spellings():
    for op in ("<>", "!=", "^="):
        assert run(f"IIF(X {op} 1, 1, 0)", num(2)) == 1


def test_string_escape_comment_and_crlf():
    assert run("IIF(1 = 1, 'it''s', 'no') -- trailing comment\r\n") == "it's"


# ───────────── string functions ─────────────

def test_string_functions():
    row = {"S": ("string", "  Ab  ")}
    assert run("UPPER(LTRIM(RTRIM(S)))", row) == "AB"
    assert run("LTRIM(S)", row) == "Ab  "
    assert run("UPPER(S)", {"S": ("string", None)}) is None


# ───────────── dates ─────────────

TS = datetime(2024, 9, 1, 15, 30, 45)


def test_trunc_date_to_day_and_month():
    row = {"D": ("date/time", TS)}
    assert run("TRUNC(D)", row) == datetime(2024, 9, 1)
    assert run("TRUNC(D, 'MM')", row) == datetime(2024, 9, 1)
    assert run("TRUNC(D, 'YYYY')", row) == datetime(2024, 1, 1)


@pytest.mark.parametrize("x,expected", [(2.7, 2), (-2.7, -2)])
def test_trunc_number_is_not_date_trunc(x, expected):
    assert run("TRUNC(X)", {"X": ("double", x)}) == expected


def test_to_char_to_date_roundtrip_drops_time():
    row = {"ORDERED_AT": ("date/time", TS)}
    assert run("TO_CHAR(ORDERED_AT, 'DD-MM-YY')", row) == "01-09-24"
    assert run("TO_DATE(TO_CHAR(ORDERED_AT, 'DD-MM-YY'), 'DD-MM-YY')", row) == datetime(2024, 9, 1)
    assert run("TO_DATE(TO_CHAR(ORDERED_AT, 'DD-MM-YY'), 'DD-MM-YY')",
               {"ORDERED_AT": ("date/time", None)}) is None


@pytest.mark.xfail(strict=True, reason="A8: Informatica 'YY' uses the current century (2075); "
                                        "DuckDB %y maps 69-99 to 19xx")
def test_to_date_two_digit_year_75():
    assert run("TO_DATE('01-01-75', 'DD-MM-YY')").year == 2075


def test_date_mask_conversion():
    assert convert_date_mask("MM/DD/YYYY HH24:MI:SS") == "%m/%d/%Y %H:%M:%S"
    with pytest.raises(Unsupported):
        convert_date_mask("Q-YYYY")


@pytest.mark.parametrize("d1,d2,expected", [
    (datetime(2025, 12, 31), datetime(2025, 12, 1), 30),     # d1 later → positive
    (datetime(2025, 12, 1), datetime(2025, 12, 31), -30),
    (datetime(2025, 1, 2, 12), datetime(2025, 1, 1), 1.5),   # fractional, not boundary count
    (None, datetime(2025, 1, 1), None),
])
def test_date_diff_days_sign_and_fraction(d1, d2, expected):
    row = {"D1": ("date/time", d1), "D2": ("date/time", d2)}
    assert run("DATE_DIFF(D1, D2, 'DD')", row) == expected


def test_date_diff_month_unit_is_unsupported():
    with pytest.raises(Unsupported, match="DATE_DIFF unit"):
        run("DATE_DIFF(D1, D2, 'MM')", {"D1": ("date/time", TS), "D2": ("date/time", TS)})


def test_parameter_as_dbt_var_with_xml_default():
    """The model reads the var; its XML default is declared once in dbt_project.yml."""
    p = Field("$$RUN_DATE", "date/time", default="12/31/2025 00:00:00")
    assert parameter_sql(p) == "CAST('{{ var(\"run_date\") }}' AS TIMESTAMP)"
    assert parameter_default(p) == ("run_date", "date", "2025-12-31 00:00:00")


def test_recency_expression_with_parameter():
    expr = "IIF(ISNULL(LAST_ORDERED_AT), 9999, DATE_DIFF(TRUNC($$RUN_DATE), TRUNC(LAST_ORDERED_AT), 'DD'))"
    t = Translator(types={"LAST_ORDERED_AT": "date/time"},
                   params={"$$RUN_DATE": "TIMESTAMP '2025-12-31 00:00:00'"})
    t.param_types = {"$$RUN_DATE": "date/time"}
    sql = t.value(parse_expression(expr))
    for ts, expected in [(datetime(2025, 12, 1, 18), 30), (None, 9999)]:
        got = duckdb.execute(f"SELECT {sql} FROM (SELECT CAST(? AS TIMESTAMP) AS last_ordered_at)",
                             [ts]).fetchone()[0]
        assert got == expected


# ───────────── aggregates ─────────────

def agg(expr, values):
    sql = translate(expr, types={"X": "decimal"}, allow_aggregates=True)
    return duckdb.execute(f"SELECT {sql} FROM (SELECT unnest(?::DECIMAL(18,4)[]) AS x)",
                          [values]).fetchone()[0]


def test_count_star_vs_count_column():
    assert agg("COUNT(*)", [1, None, 3]) == 3
    assert agg("COUNT(X)", [1, None, 3]) == 2


def test_sum_of_iif():
    assert agg("SUM(IIF(X > 1, 1, 0))", [1, 2, 3, None]) == 2


def test_min_max():
    assert agg("MIN(X)", [3, None, 1]) == 1
    assert agg("MAX(X)", [3, None, 1]) == 3


def test_aggregate_outside_aggregator_is_unsupported():
    with pytest.raises(Unsupported, match="outside an Aggregator"):
        translate("SUM(X)", types={"X": "decimal"})


# ───────────── unsupported is never silent ─────────────

@pytest.mark.parametrize("expr,match", [
    ("DECODE(X, 1, 'a', 'b')", "function DECODE"),
    ("ROUND(X, 2)", "function ROUND"),
    ("NO_SUCH_PORT + 1", "unknown port"),
    ("TRUNC(X, 1, 2)", "TRUNC"),
    (":LKP.LKP_X(X)", "unexpected character"),
    ("IIF(X > 1", "expected RP"),
])
def test_unsupported(expr, match):
    with pytest.raises(Unsupported, match=match):
        translate(expr, types={"X": "decimal"})


def test_tokenizer_keeps_double_dollar_parameter():
    assert [t.kind for t in tokenize("$$RUN_DATE + 1")] == ["PARAM", "OP", "NUM", "EOF"]


# ───────────── variable ports ─────────────

def F(name, porttype, datatype="decimal", expression=""):
    return Field(name, datatype, 18, 4, porttype=porttype, expression=expression)


def test_variables_are_inlined_in_order():
    fields = [F("PRICE", "INPUT"), F("COST", "INPUT"),
              F("OUT_MARGIN", "OUTPUT", expression="IIF(PRICE = 0, 0, v_PROFIT / PRICE)"),
              F("v_COST_CL", "LOCAL VARIABLE", expression="IIF(ISNULL(COST), 0, COST)"),
              F("v_PROFIT", "LOCAL VARIABLE", expression="PRICE - v_COST_CL")]
    sql = translate_ports(fields)["OUT_MARGIN"].sql
    got = duckdb.execute(f"SELECT {sql} FROM (SELECT 10.0 AS price, NULL::DECIMAL AS cost)").fetchone()[0]
    assert got == 1          # cost NULL → 0, so margin = 10/10


def test_previous_value_pattern_compares_the_row_with_itself():
    """F3: v_PREV is set BEFORE the comparison, so the comparison is X = X."""
    fields = [F("CUSTOMER_ID", "INPUT", "string"),
              F("v_PREV", "LOCAL VARIABLE", "string", "CUSTOMER_ID"),
              F("v_FLAG", "LOCAL VARIABLE", "integer", "IIF(v_PREV = CUSTOMER_ID, 0, 1)"),
              F("IS_FIRST", "OUTPUT", "integer", "v_FLAG")]
    sql = translate_ports(fields)["IS_FIRST"].sql
    for cid, expected in [("c1", 0), (None, 1)]:
        got = duckdb.execute(f"SELECT {sql} FROM (SELECT ?::VARCHAR AS customer_id)", [cid]).fetchone()[0]
        assert got == expected


def test_self_referencing_variable_is_unsupported():
    fields = [F("K", "INPUT", "string"),
              F("v_SEQ", "LOCAL VARIABLE", expression="IIF(K = 'a', v_SEQ + 1, 1)"),
              F("SEQ", "OUTPUT", expression="v_SEQ")]
    port = translate_ports(fields)["SEQ"]
    assert port.sql is None and "v_SEQ before it is set" in port.reason


def test_pass_through_ports_are_not_translated():
    fields = [F("A", "INPUT/OUTPUT"), F("B", "OUTPUT", expression="A * 2")]
    assert list(translate_ports(fields)) == ["B"]


# ───────────── the sample: every expression is translated or flagged ─────────────

def test_sample_expressions_translate_except_cross_row_counters():
    repo = parse(Path(__file__).parents[1] / "FLOWLINE_DEMO_JAFFLESHOP.xml")
    ok, flagged = 0, []
    for m in repo.mappings:
        params = {k: parameter_sql(v) for k, v in m.parameters.items()}
        ptypes = {k: v.datatype for k, v in m.parameters.items()}
        for inst in m.instances.values():
            if inst.kind not in ("Expression", "Aggregator"):
                continue
            for p in translate_ports(inst.fields, params=params, param_types=ptypes,
                                     allow_aggregates=inst.kind == "Aggregator").values():
                if p.sql is None:
                    flagged.append((inst.name, p.name))
                else:
                    ok += 1
    assert ok == 150
    assert flagged == [("EXP_CUSTOMER_ORDER_NUM", "CUSTOMER_ORDER_NUMBER")] * 2
