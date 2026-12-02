"""SQL generation: genericity fixture run in DuckDB, safety guards, end to end."""
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
import yaml

from converter.dbt_writer import convert
from converter.parser import parse
from converter.safety import UnsafeName, ident, safe_text

ROOT = Path(__file__).parents[1]
TINY = Path(__file__).parent / "fixtures" / "tiny_mapping.xml"
SAMPLE = ROOT / "FLOWLINE_DEMO_JAFFLESHOP.xml"
JAFFLE_DATA = ROOT / "reference" / "jaffle_shop_new" / "seeds" / "jaffle-data"


def render(sql: str) -> str:
    """Minimal Jinja stand-in for running a generated model directly in DuckDB."""
    sql = re.sub(r"\{\{\s*source\('(\w+)',\s*'(\w+)'\)\s*\}\}", r"\1.\2", sql)
    sql = re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", r"\1", sql)
    return re.sub(r"\{\{\s*var\(\"\w+\",\s*\"([^\"]*)\"\)\s*\}\}", r"\1", sql)


def convert_text(xml_text: str, tmp_path: Path):
    src = tmp_path / "in.xml"
    src.write_text(xml_text, encoding="cp1252")
    out = tmp_path / "project"
    models, reviews = convert(parse(src), out, "tiny")
    return out, models, reviews


def tiny_db():
    con = duckdb.connect()
    con.execute("create schema shop")
    con.execute("create table shop.clients(cid varchar, cname varchar)")
    con.execute("insert into shop.clients values ('c1','Ann'),('c2','Bob'),('c3','Cy'),('c4','Dee')")
    con.execute("create table shop.purchases(pid varchar, client_ref varchar, amount decimal(10,2))")
    con.execute("insert into shop.purchases values ('p1','c1',80),('p2','c1',50),('p3','c2',30),"
                "('p4','c4',null),('p5','c9',70)")
    return con


def run_model(out: Path, name: str, con) -> list[tuple]:
    sql = (next(out.rglob(f"{name}.sql"))).read_text()
    return sorted(con.execute(render(sql)).fetchall(), key=str)


# ───────────── genericity (R3) ─────────────

def test_tiny_mapping_end_to_end(tmp_path):
    out, models, _ = convert_text(TINY.read_text(encoding="cp1252"), tmp_path)
    assert [m.name for m in models] == ["client_totals"] and not models[0].flags
    rows = run_model(out, "client_totals", tiny_db())
    assert rows == [
        ("c1", "Ann", Decimal("130.00"), 2),   # router G_BIG; NULL amount → 0 → filtered out
        ("c2", "Bob", Decimal("30.00"), 1),    # router G_SMALL
        ("c3", "Cy", None, None),              # Master Outer keeps the detail (client) row; DEFAULT group
        ("c4", "Dee", None, None),             # only purchase filtered → no aggregate row → DEFAULT
    ]                                          # c9 (purchase without a client) is dropped by Master Outer


def test_unconnected_default_group_drops_rows(tmp_path):
    text = TINY.read_text(encoding="cp1252")
    text = re.sub(r'\s*<CONNECTOR FROMINSTANCE="RTR_SIZE" FROMFIELD="\w+3"[^>]*/>', "", text)
    out, _, _ = convert_text(text, tmp_path)
    assert [r[0] for r in run_model(out, "client_totals", tiny_db())] == ["c1", "c2"]


def test_converter_contains_no_sample_names():
    repo = parse(SAMPLE)
    names = {t for t in repo.targets} | {s for (_, s) in repo.sources}
    names |= {f.name for t in repo.targets.values() for f in t.fields if "_" in f.name}
    code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "converter").glob("*.py")).upper()
    found = sorted(n for n in names if re.search(rf"\b{re.escape(n.upper())}\b", code))
    assert found == [] and "JAFFLE" not in code


# ───────────── safety: XML text never becomes executable SQL/Jinja ─────────────

def test_identifiers_are_validated_and_quoted():
    assert ident("CUSTOMER_ID") == "customer_id"
    assert ident("ORDER") == '"order"'               # reserved word
    assert ident("AMT$") == '"amt$"'
    for bad in ["x; drop table t", 'a"b', "a b", "{{x}}", ""]:
        with pytest.raises(UnsafeName):
            ident(bad)


def test_malicious_port_name_fails_loudly(tmp_path):
    text = TINY.read_text(encoding="cp1252").replace('NAME="AMT_OK"', 'NAME="AMT_OK; DROP TABLE x"')
    text = text.replace('FROMFIELD="AMT_OK"', 'FROMFIELD="AMT_OK; DROP TABLE x"')
    text = text.replace('TOFIELD="AMT_OK"', 'TOFIELD="AMT_OK; DROP TABLE x"')
    with pytest.raises(UnsafeName):
        convert_text(text, tmp_path)


def test_string_literal_is_escaped_not_executed(tmp_path):
    payload = "x&apos;&apos;); drop table shop.clients; --"
    text = TINY.read_text(encoding="cp1252").replace(
        'EXPRESSION="v_AMT"', f'EXPRESSION="IIF(CLIENT_REF = &apos;{payload}&apos;, 0, v_AMT)"')
    out, _, _ = convert_text(text, tmp_path)
    con = tiny_db()
    run_model(out, "client_totals", con)
    assert con.execute("select count(*) from shop.clients").fetchone()[0] == 4


def test_jinja_in_literal_is_refused(tmp_path):
    text = TINY.read_text(encoding="cp1252").replace(
        'EXPRESSION="v_AMT"', 'EXPRESSION="IIF(CLIENT_REF = &apos;{{ run_query(1) }}&apos;, 0, v_AMT)"')
    out, models, _ = convert_text(text, tmp_path)
    sql = next(out.rglob("client_totals.sql")).read_text()
    assert "run_query" not in sql                  # the literal is refused, not copied anywhere
    assert any("Jinja" in f.reason for f in models[0].flags)


def test_raw_sql_override_is_never_copied(tmp_path):
    text = TINY.read_text(encoding="cp1252").replace(
        '<TABLEATTRIBUTE NAME="Sql Query" VALUE=""/>',
        '<TABLEATTRIBUTE NAME="Sql Query" VALUE="DELETE FROM purchases"/>')
    out, models, _ = convert_text(text, tmp_path)
    assert "DELETE" not in next(out.rglob("client_totals.sql")).read_text()
    assert any("Sql Query" in f.reason for f in models[0].flags)


def test_description_is_flattened_in_yaml(tmp_path):
    text = TINY.read_text(encoding="cp1252").replace(
        '<TARGETFIELD DATATYPE="varchar2" NAME="CLIENT_ID"',
        '<TARGETFIELD DESCRIPTION="id {{ run_query(1) }}&#xA;x" DATATYPE="varchar2" NAME="CLIENT_ID"')
    out, _, _ = convert_text(text, tmp_path)
    schema = yaml.safe_load((out / "models" / "marts" / "_schema.yml").read_text()
                            if (out / "models" / "marts").exists()
                            else (out / "models" / "staging" / "_schema.yml").read_text())
    desc = schema["models"][0]["columns"][0]["description"]
    assert "{{" not in desc and "\n" not in desc


def test_safe_text():
    assert safe_text("a\n-- b {% x %} {{y}}") == "a -- b { % x % } { {y} }"


def test_refuses_to_overwrite_a_foreign_folder(tmp_path):
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "keep.txt").write_text("mine")
    with pytest.raises(FileExistsError):
        convert_text(TINY.read_text(encoding="cp1252"), tmp_path)
    assert (tmp_path / "project" / "keep.txt").exists()


# ───────────── the sample, end to end ─────────────

@pytest.fixture(scope="module")
def sample_project(tmp_path_factory):
    out = tmp_path_factory.mktemp("sample") / "dbt_project"
    models, reviews = convert(parse(SAMPLE), out, "flowline_demo_jaffleshop")
    return out, models, reviews


def test_sample_flags_only_the_cross_row_counter(sample_project):
    _, models, reviews = sample_project
    assert len(models) == 16 and not any(m.stub for m in models)
    flagged = {m.name: [f.port for f in m.flags] for m in models if m.flags}
    assert flagged == {"orders": ["CUSTOMER_ORDER_NUMBER"], "order_financials": ["CUSTOMER_ORDER_NUMBER"]}
    assert len(reviews) == 21


def test_linter_reports_no_errors(sample_project):
    out, _, _ = sample_project
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "dbt_lint.py"), str(out), "--json"],
                         capture_output=True, text=True)
    findings = __import__("json").loads(res.stdout)
    assert [f for f in findings if f["severity"] == "ERROR"] == []


@pytest.mark.skipif(not JAFFLE_DATA.exists(), reason="newer Jaffle Shop test data not cloned into reference/")
def test_dbt_build_on_jaffle_data(sample_project, tmp_path):
    sys.path.insert(0, str(ROOT / "tools"))
    from build_with_data import build
    out, _, _ = sample_project
    result = build(out, JAFFLE_DATA, tmp_path / "work")
    assert result.returncode == 0, result.stdout[-3000:]
    assert "ERROR=0" in result.stdout


# ───────────── duplicate targets, persistent variables, overrides ─────────────

from converter.sqlgen import ConversionError  # noqa: E402

SECOND_TARGET = (
    '<INSTANCE NAME="CLIENT_TOTALS" TRANSFORMATION_NAME="CLIENT_TOTALS" TRANSFORMATION_TYPE="Target Definition" TYPE="TARGET"/>',
    '<INSTANCE NAME="CLIENT_TOTALS" TRANSFORMATION_NAME="CLIENT_TOTALS" TRANSFORMATION_TYPE="Target Definition" TYPE="TARGET"/>\n'
    '        <INSTANCE NAME="CLIENT_TOTALS1" TRANSFORMATION_NAME="CLIENT_TOTALS" TRANSFORMATION_TYPE="Target Definition" TYPE="TARGET"/>')


def with_mapping_extra(xml: str, extra: str) -> str:
    return xml.replace("    </MAPPING>", extra + "\n    </MAPPING>")


def test_same_target_loaded_twice_fails_before_writing(tmp_path):
    text = with_mapping_extra(TINY.read_text(encoding="cp1252").replace(*SECOND_TARGET),
                              '<CONNECTOR FROMINSTANCE="SQ_CLIENTS" FROMFIELD="CID" TOINSTANCE="CLIENT_TOTALS1" TOFIELD="CLIENT_ID"/>')
    with pytest.raises(ConversionError, match="loaded by both"):
        convert_text(text, tmp_path)
    assert not (tmp_path / "project").exists()          # nothing written, nothing overwritten


@pytest.mark.parametrize("isparam,flagged", [("YES", False), ("NO", True)])
def test_persistent_mapping_variable_is_flagged_parameter_is_a_var(tmp_path, isparam, flagged):
    text = with_mapping_extra(TINY.read_text(encoding="cp1252").replace(
        'EXPRESSION="v_AMT"', 'EXPRESSION="v_AMT + $$BONUS"'),
        f'<MAPPINGVARIABLE DATATYPE="decimal" DEFAULTVALUE="5" ISPARAM="{isparam}" NAME="$$BONUS" PRECISION="10" SCALE="0"/>')
    out, models, _ = convert_text(text, tmp_path)
    reasons = " ".join(f.reason for f in models[0].flags)
    project = yaml.safe_load((out / "dbt_project.yml").read_text())
    if flagged:
        assert "persistent state" in reasons and "vars" not in project
    else:
        assert not models[0].flags and project["vars"] == {"bonus": "5"}


@pytest.mark.parametrize("pre_sql,flagged", [
    ("TRUNCATE TABLE SHOP.CLIENT_TOTALS", False),        # same as dbt rebuilding the table
    ("truncate table CLIENT_TOTALS;", False),
    ("DELETE FROM SHOP.CLIENT_TOTALS WHERE 1=1", True),
    ("TRUNCATE TABLE SHOP.CLIENT_TOTALS; DROP TABLE X", True),
])
def test_target_pre_sql(tmp_path, pre_sql, flagged):
    text = TINY.read_text(encoding="cp1252").replace(
        '<INSTANCE NAME="CLIENT_TOTALS" TRANSFORMATION_NAME="CLIENT_TOTALS" TRANSFORMATION_TYPE="Target Definition" TYPE="TARGET"/>',
        '<INSTANCE NAME="CLIENT_TOTALS" TRANSFORMATION_NAME="CLIENT_TOTALS" TRANSFORMATION_TYPE="Target Definition" TYPE="TARGET">'
        f'<TABLEATTRIBUTE NAME="Pre SQL" VALUE="{pre_sql}"/></INSTANCE>')
    out, models, _ = convert_text(text, tmp_path)
    assert any("Pre SQL" in f.reason for f in models[0].flags) == flagged
    assert pre_sql.split()[0] not in next(out.rglob("client_totals.sql")).read_text().split("\n\n", 1)[1]


def test_session_override_is_flagged(tmp_path):
    text = TINY.read_text(encoding="cp1252").replace("    </MAPPING>", """    </MAPPING>
    <SESSION NAME="s_CLIENT_TOTALS" MAPPINGNAME="m_CLIENT_TOTALS">
        <SESSTRANSFORMATIONINST SINSTANCENAME="SQ_PURCHASES" TRANSFORMATIONNAME="SQ_PURCHASES">
            <ATTRIBUTE NAME="Source Filter" VALUE="AMOUNT &gt; 10"/>
        </SESSTRANSFORMATIONINST>
    </SESSION>""")
    out, models, _ = convert_text(text, tmp_path)
    assert any("session property 'Source Filter'" in f.reason for f in models[0].flags)
    assert "AMOUNT > 10" not in next(out.rglob("client_totals.sql")).read_text()


# ───────────── dbt conventions in the generated project ─────────────

def test_project_has_version_pin_vars_and_contracts(sample_project):
    out, models, _ = sample_project
    project = yaml.safe_load((out / "dbt_project.yml").read_text())
    assert project["require-dbt-version"] == [">=1.10.0", "<2.0.0"]
    assert project["vars"] == {"run_date": "2025-12-31 00:00:00"}
    assert not any('var("run_date",' in p.read_text() for p in out.rglob("*.sql"))   # no inline defaults
    repo = parse(SAMPLE)
    documented = {}
    for schema in out.rglob("_schema.yml"):
        for m in yaml.safe_load(schema.read_text())["models"]:
            assert m["config"]["contract"]["enforced"] is True
            documented[m["name"]] = len(m["columns"])
    # every model documents every column of its target table (ORDER_FINANCIALS1 regression)
    assert documented == {m.name: len(repo.targets[m.table].fields) for m in models}
