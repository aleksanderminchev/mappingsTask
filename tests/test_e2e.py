"""End-to-end validation against the newer Jaffle Shop reference.

Needs two things that are not in the repo:
- the newer Jaffle Shop CSVs (reference/jaffle_shop_new, see README), and
- a built reference database, given by the env var JAFFLE_REF_DB
  (built from a COPY of the reference: dbt deps, dbt seed --vars '{load_source_data: true}', dbt build).
Skipped when either is missing.
"""
import os
import sys
from pathlib import Path

import pytest

from converter.dbt_writer import convert
from converter.parser import parse

ROOT = Path(__file__).parents[1]
DATA = ROOT / "reference" / "jaffle_shop_new" / "seeds" / "jaffle-data"
REF_DB = os.environ.get("JAFFLE_REF_DB", "")
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.mark.skipif(not (DATA.exists() and REF_DB and Path(REF_DB).exists()),
                    reason="needs reference/jaffle_shop_new data and JAFFLE_REF_DB")
def test_generated_models_match_reference(tmp_path):
    from build_with_data import build
    from validate import run
    project = tmp_path / "dbt_project"
    convert(parse(ROOT / "FLOWLINE_DEMO_JAFFLESHOP.xml"), project, "flowline_demo_jaffleshop")
    result = build(project, DATA, tmp_path / "work")
    assert result.returncode == 0, result.stdout[-3000:]
    failed = [r for r in run(str(tmp_path / "work" / "warehouse.duckdb"), REF_DB) if not r[-1]]
    assert failed == []
