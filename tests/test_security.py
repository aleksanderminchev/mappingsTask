"""Security regression tests (docs/09_security_review.md, S-numbers).

Hostile or malformed XML must never turn into executable SQL/Jinja, crash the
converter, exhaust memory, leak workflow secrets or delete unrelated folders.
"""
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from converter.dbt_writer import convert
from converter.expressions import Unsupported, translate, translate_ports
from converter.model import Field
from converter.parser import parse
from converter.review import Review
from converter.safety import UnsafeName, safe_text
from test_sqlgen import SAMPLE, TINY

XML = TINY.read_text(encoding="cp1252")


def convert_text(text: str, tmp_path: Path):
    src = tmp_path / "in.xml"
    src.write_text(text, encoding="cp1252")
    return convert(parse(src), tmp_path / "project", "tiny")


# S1 · names written into comments/headers (found in this review: a real injection)

@pytest.mark.parametrize("old,new", [
    ('<MAPPING NAME="m_CLIENT_TOTALS">', '<MAPPING NAME="m_X&#xA;{{ run_query(\'drop table t\') }}">'),
    ('<INSTANCE NAME="CLIENT_TOTALS"', '<INSTANCE NAME="T&#xA;select 1 --"'),
    ('NAME="FIL_POSITIVE" TRANSFORMATION_NAME="FIL_POSITIVE"', 'NAME="FIL&#xA;{{x}}" TRANSFORMATION_NAME="FIL_POSITIVE"'),
])
def test_s1_hostile_names_are_refused_before_anything_is_written(tmp_path, old, new):
    assert old in XML
    with pytest.raises(UnsafeName):
        convert_text(XML.replace(old, new), tmp_path)
    assert not list((tmp_path / "project").rglob("*.sql"))


def test_s1_every_header_line_is_a_single_comment_line(tmp_path):
    convert_text(XML, tmp_path)
    sql = next((tmp_path / "project").rglob("client_totals.sql")).read_text()
    header = sql.split("\n\nwith")[0].splitlines()
    assert header and all(line.startswith("-- ") for line in header)


def test_s1_terminal_output_has_no_control_characters():
    r = Review("cross-wiring", "m\x1b[31m", "T\nX", "C", "x", "I", "P\r", "y", "detail {{x}}")
    text = str(r)
    assert "\x1b" not in text and "\n" not in text and "\r" not in text and "{{" not in text
    assert safe_text("a b\x00c") == "a b c"


# S2 · resource exhaustion

def test_s2_exponential_variable_inlining_is_capped():
    fields = [Field("A", "decimal", 10, 0, porttype="INPUT"),
              Field("v0", "decimal", 10, 0, porttype="LOCAL VARIABLE", expression="A")]
    fields += [Field(f"v{i}", "decimal", 10, 0, porttype="LOCAL VARIABLE", expression=f"v{i-1} + v{i-1}")
               for i in range(1, 40)]
    fields.append(Field("OUT", "decimal", 10, 0, porttype="OUTPUT", expression="v39"))
    start = time.perf_counter()
    port = translate_ports(fields)["OUT"]
    assert port.sql is None and "larger than" in port.reason
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("expr", ["(" * 3000 + "1" + ")" * 3000, "IIF(" * 100 + "1" + ",1,1)" * 100,
                                  "1" + " + 1" * 10_000])
def test_s2_deep_or_huge_expressions_are_unsupported_not_crashes(expr):
    with pytest.raises(Unsupported):
        translate(expr, types={})


# S3 · non-ASCII input never reaches SQL text

@pytest.mark.parametrize("expr", ["٣ + 1", "² + 1", "é + 1", "$$é", "Á"])
def test_s3_unicode_is_rejected(expr):
    with pytest.raises(Unsupported):
        translate(expr, types={"A": "decimal"})


# S4 · XML parser: entity expansion and external entities

def test_s4_billion_laughs_is_refused(tmp_path):
    ents = '<!ENTITY a "aaaaaaaaaa">' + "".join(
        f'<!ENTITY {n} "{("&" + p + ";") * 10}">' for p, n in zip("abcdefg", "bcdefgh"))
    bomb = tmp_path / "bomb.xml"
    bomb.write_text(f'<?xml version="1.0"?><!DOCTYPE POWERMART [{ents}]><POWERMART>&h;</POWERMART>')
    with pytest.raises(ET.ParseError):
        parse(bomb)


def test_s4_external_entities_are_not_resolved(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    xxe = tmp_path / "xxe.xml"
    xxe.write_text(f'<?xml version="1.0"?><!DOCTYPE POWERMART [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
                   '<POWERMART><REPOSITORY><FOLDER NAME="F"><MAPPING NAME="m">&x;</MAPPING></FOLDER>'
                   '</REPOSITORY></POWERMART>')
    with pytest.raises(ET.ParseError):
        parse(xxe)


# S5 · workflow/session secrets never reach the output

def test_s5_no_workflow_or_session_text_in_the_output(tmp_path):
    # Commands, connection settings and pre/post SQL live in VALUE attributes (command-task
    # VALUEPAIRs, session/config ATTRIBUTEs). Names repeated there are legitimately in the output.
    root = ET.parse(SAMPLE).getroot()
    values = {sub.get("VALUE") for tag in ("TASK", "SESSION", "CONFIG", "WORKFLOW")
              for el in root.iter(tag) for sub in el.iter()
              if sub.tag in ("VALUEPAIR", "ATTRIBUTE") and len(sub.get("VALUE", "")) >= 8}
    assert len(values) > 10                    # the check is not vacuous
    out = tmp_path / "project"
    convert(parse(SAMPLE), out, "sample")
    text = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*") if p.is_file())
    leaked = sum(1 for v in values if v in text)
    assert leaked == 0, f"{leaked} workflow/session attribute value(s) found in the output (not printed)"


# S6 · the test tool never deletes a folder it did not create

def test_s6_build_tool_refuses_to_delete_a_foreign_folder(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
    from build_with_data import build
    work = tmp_path / "mine"
    work.mkdir()
    (work / "keep.txt").write_text("important")
    with pytest.raises(FileExistsError):
        build(tmp_path / "no_project", tmp_path, work)
    assert (work / "keep.txt").exists()
