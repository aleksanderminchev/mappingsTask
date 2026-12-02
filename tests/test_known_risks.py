"""Known risks: where the converter could produce SQL that is wrong but looks right.

Each test is linked from docs/08_risk_review.md (R-numbers).
- A passing test pins behaviour that matches PowerCenter, so a regression is caught.
- A strict xfail pins a known divergence; it starts failing loudly (XPASS) if the
  behaviour changes, so the risk list must then be updated.
"""
import re
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from converter.dbt_writer import convert
from converter.expressions import translate_ports
from converter.model import Field
from converter.parser import parse
from test_sqlgen import TINY, render, tiny_db

XML = TINY.read_text(encoding="cp1252")


def build(tmp_path: Path, xml: str):
    src = tmp_path / "in.xml"
    src.write_text(xml, encoding="cp1252")
    out = tmp_path / "project"
    models, _ = convert(parse(src), out, "tiny")
    return models[0], next(out.rglob("client_totals.sql")).read_text()


def query(sql: str, con, cte: str | None = None):
    sql = render(sql)
    if cte:
        sql = sql.replace("select * from final", f"select * from {cte}")
    return sorted(con.execute(sql).fetchall(), key=str)


# ───────────── joins (R3, R4) ─────────────

def test_r4_null_join_key_never_matches(tmp_path):
    """A purchase with a NULL client is aggregated into a NULL group, which matches no client."""
    con = tiny_db()
    con.execute("insert into shop.purchases values ('p6', null, 500)")
    _, sql = build(tmp_path, XML)
    rows = query(sql, con)
    assert len(rows) == 4 and rows[0][:3] == ("c1", "Ann", Decimal("130.00"))


def test_r3_duplicate_master_key_duplicates_rows_like_powercenter(tmp_path):
    """Joiner outputs every matching pair, as SQL does: a non-unique key changes the grain."""
    con = tiny_db()
    con.execute("insert into shop.clients values ('c1', 'Ann again')")
    _, sql = build(tmp_path, XML)
    assert [r[0] for r in query(sql, con)].count("c1") == 2


def test_r10_case_insensitive_join_is_flagged(tmp_path):
    xml = XML.replace('<TABLEATTRIBUTE NAME="Join Type"',
                      '<TABLEATTRIBUTE NAME="Case Sensitive String Comparison" VALUE="NO"/>\n'
                      '            <TABLEATTRIBUTE NAME="Join Type"')
    model, _ = build(tmp_path, xml)
    assert any("case-insensitive join" in f.reason for f in model.flags)


# ───────────── router (R9) ─────────────

def test_r9_row_matching_two_groups_goes_to_both(tmp_path):
    xml = XML.replace('EXPRESSION="TOTAL &lt; 100"', 'EXPRESSION="TOTAL &lt; 200"')
    _, sql = build(tmp_path, xml)
    assert [r[0] for r in query(sql, tiny_db())].count("c1") == 2


# ───────────── aggregator (R5) ─────────────

NO_GROUP_BY = XML.replace('EXPRESSION="CLIENT_REF" EXPRESSIONTYPE="GROUPBY"', 'EXPRESSIONTYPE="GENERAL"')


def test_r5_aggregator_without_group_by_is_flagged(tmp_path):
    model, _ = build(tmp_path, NO_GROUP_BY)
    reasons = " ".join(f.reason for f in model.flags)
    assert "without group-by" in reasons and "last row" in reasons


@pytest.mark.xfail(strict=True, reason="R5: PowerCenter returns no row from an Aggregator without group-by "
                                        "on empty input; SQL returns one row (flagged, not fixed)")
def test_r5_global_aggregate_on_empty_input_returns_no_row(tmp_path):
    con = tiny_db()
    con.execute("delete from shop.purchases")
    _, sql = build(tmp_path, NO_GROUP_BY)
    assert query(sql, con, cte="agg_by_client") == []


@pytest.mark.xfail(strict=True, reason="R5: PowerCenter returns the last row's value for a non-aggregated "
                                        "port; the converter emits NULL (flagged, C23)")
def test_r5_non_group_by_port_returns_last_row(tmp_path):
    _, sql = build(tmp_path, NO_GROUP_BY)
    rows = query(sql, tiny_db(), cte="agg_by_client")
    assert rows[0][0] is not None


# ───────────── types (R2, R6) ─────────────

@pytest.mark.xfail(strict=True, reason="R2: PowerCenter converts an expression result to the port datatype "
                                        "(integer here); the converter keeps the raw value (A11/C21)")
def test_r2_integer_port_type_is_enforced():
    fields = [Field("A", "integer", 10, 0, porttype="INPUT"),
              Field("HALF", "integer", 10, 0, porttype="OUTPUT", expression="A / 2")]
    sql = translate_ports(fields)["HALF"].sql
    value = duckdb.execute(f"select {sql} from (select 5 as a)").fetchone()[0]
    assert value == int(value)


def test_r6_double_to_decimal_rounding_in_duckdb():
    """Pins DuckDB's behaviour: exact halves round away from zero (like Oracle), but a double
    such as 0.285 is stored as 0.28499… and becomes 0.28. Oracle's result is unverified."""
    row = duckdb.execute("select cast(2.5::double as decimal(15,0)), cast(0.285::double as decimal(12,2))").fetchone()
    assert row == (Decimal("3"), Decimal("0.28"))


# ───────────── cross-row state (R1) ─────────────

@pytest.mark.xfail(strict=True, reason="R1: a variable port that reads its own previous value (running "
                                        "counter) needs row order; it is flagged and emitted as NULL (C17)")
def test_r1_cross_row_counter_is_translated():
    fields = [Field("K", "string", 10, 0, porttype="INPUT"),
              Field("v_PREV", "string", 10, 0, porttype="LOCAL VARIABLE", expression="K"),
              Field("v_SEQ", "decimal", 10, 0, porttype="LOCAL VARIABLE",
                    expression="IIF(v_PREV = K, v_SEQ + 1, 1)"),
              Field("SEQ", "decimal", 10, 0, porttype="OUTPUT", expression="v_SEQ")]
    assert translate_ports(fields)["SEQ"].sql is not None


# ───────────── unsupported types never run silently (R11) ─────────────

def test_r11_unknown_transformation_type_gives_flagged_stub(tmp_path):
    xml = XML.replace('NAME="FIL_POSITIVE" TYPE="Filter"', 'NAME="FIL_POSITIVE" TYPE="Lookup Procedure"')
    model, sql = build(tmp_path, xml)
    assert model.stub and "UNSUPPORTED" in sql
    assert query(sql, tiny_db()) == []          # no rows, not plausible-looking wrong rows
