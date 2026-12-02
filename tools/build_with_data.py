"""Run a generated dbt project against CSV test data, in a separate work folder.

    python tools/build_with_data.py <generated project> <csv folder> <work folder>

The generated project is copied (it never contains or depends on data). Each
source table declared in models/staging/_sources.yml is created in DuckDB with
the declared column types and loaded from <csv folder>/<table>.csv. Then
`dbt build` runs (models + tests). Test-only tooling: not part of the converter.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import yaml


MARKER = ".build_with_data_workdir"
_NAME = re.compile(r"[a-z_][a-z0-9_]*\Z")
_TYPE = re.compile(r"(VARCHAR|TIMESTAMP|INTEGER|BIGINT|DOUBLE|DECIMAL\(\d{1,2},\d{1,2}\))\Z")


def _safe(value: str, pattern: re.Pattern, what: str) -> str:
    """Names and types from _sources.yml are put into SQL: accept only what the converter writes."""
    if not isinstance(value, str) or not pattern.match(value):
        raise ValueError(f"unexpected {what} in _sources.yml: {value!r}")
    return value


def load_sources(project: Path, csv_dir: Path, db: Path) -> list[str]:
    spec = yaml.safe_load((project / "models" / "staging" / "_sources.yml").read_text())
    loaded = []
    con = duckdb.connect(str(db))
    try:
        for src in spec["sources"]:
            schema = _safe(src.get("schema", src["name"]), _NAME, "schema")
            con.execute(f'create schema if not exists "{schema}"')
            for table in src["tables"]:
                _safe(table["name"], _NAME, "table name")
                for c in table["columns"]:
                    _safe(c["name"], _NAME, "column name")
                    _safe(c["data_type"], _TYPE, "data type")
                csv = csv_dir / f"{table['name']}.csv"
                if not csv.exists():
                    raise FileNotFoundError(f"no test data for source table {table['name']}: {csv}")
                cols = ", ".join(f'cast("{c["name"]}" as {c["data_type"]}) as "{c["name"]}"'
                                 for c in table["columns"])
                con.execute(f'create or replace table "{schema}"."{table["name"]}" as '
                            f"select {cols} from read_csv(?, all_varchar = true, header = true)", [str(csv)])
                loaded.append(f"{schema}.{table['name']}")
    finally:
        con.close()
    return loaded


def build(project: Path, csv_dir: Path, work: Path, args: list[str] | None = None) -> subprocess.CompletedProcess:
    work = work.resolve()
    if work.exists() and any(work.iterdir()):
        # Only ever delete a folder this tool created: a typo must not wipe a real folder.
        if not (work / MARKER).exists():
            raise FileExistsError(f"{work} is not empty and was not created by this tool; refusing to delete it")
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    (work / MARKER).write_text("created by tools/build_with_data.py; deleted on the next run\n")
    shutil.copytree(project, work / "project")
    db = work / "warehouse.duckdb"
    load_sources(work / "project", csv_dir, db)
    dbt = Path(sys.executable).parent / ("dbt.exe" if os.name == "nt" else "dbt")
    env = dict(os.environ, DBT_DUCKDB_PATH=str(db))
    return subprocess.run([str(dbt), *(args or ["build"]), "--profiles-dir", ".", "--no-use-colors"],
                          cwd=work / "project", env=env, capture_output=True, text=True)


if __name__ == "__main__":
    project, csv_dir, work = map(Path, sys.argv[1:4])
    result = build(project, csv_dir, work, sys.argv[4:] or None)
    print(result.stdout[-6000:], result.stderr[-3000:])
    sys.exit(result.returncode)
