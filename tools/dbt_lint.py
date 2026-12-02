"""Conversion linter for a generated dbt project (DuckDB).

Why this exists
---------------
`dbt build` only proves the SQL *runs*. Most PowerCenter -> SQL conversion bugs run
fine and return wrong rows. This linter looks for the patterns behind those bugs.
It runs after the converter, before validation:

    python tools/dbt_lint.py output/dbt_project            # text report
    python tools/dbt_lint.py output/dbt_project --strict   # warnings also fail
    python tools/dbt_lint.py output/dbt_project --json

Exit code 1 if any ERROR is found (or any WARN with --strict).

How it works
------------
1. Find the model .sql files and the YAML under the project's model-paths, and the seeds.
2. Replace Jinja with parseable placeholders:
   {{ ref('m') }} -> __ref__m, {{ source('s','t') }} -> __source__s__t.
3. Run text rules (regex, comments and strings stripped) and AST rules (sqlglot, DuckDB dialect).

Rules (code - severity - what it catches)
-----------------------------------------
DBT001 ERROR  Model ends with ';' (dbt wraps the select; a trailing semicolon breaks it).
DBT002 ERROR  ref('x') to a model or seed that does not exist.
DBT003 ERROR  source('s','t') not declared in any sources YAML.
DBT004 ERROR  Hard-coded relation (FROM/JOIN to a table that is not ref/source/CTE).
DBT005 WARN   Model has no entry in any schema YAML (no docs or tests).
DBT006 WARN   SELECT * straight from a ref/source in the final select (columns drift with upstream changes).
SQL001 ERROR  SQL does not parse in the DuckDB dialect.
SQL002 ERROR  Comparison with NULL using = / <> / != (always NULL, never TRUE).
SQL003 ERROR  Duplicate output column names in the final select.
SQL004 ERROR  Aggregate mixed with bare columns and no GROUP BY.
SQL005 WARN   LEFT JOIN, then WHERE filters the right-hand table (silently becomes an INNER join).
SQL006 WARN   UNION (distinct). PowerCenter Union keeps duplicates, so it should be UNION ALL.
SQL007 WARN   NOT IN (subquery): a single NULL in the subquery returns no rows.
SQL008 WARN   || with a nullable column operand: NULL propagates (in Informatica, NULL concatenates as '').
SQL009 WARN   Order-dependent aggregate (first/last/any_value/arg_*) with no ORDER BY inside it.
SQL010 WARN   DECIMAL/NUMERIC without precision (DuckDB default is DECIMAL(18,3), which can round values).
SQL011 INFO   ORDER BY in a CTE or subquery with no LIMIT has no effect (a dropped Sorter?).
SQL012 INFO   Global aggregate (no GROUP BY) returns 1 row on empty input; PowerCenter returns 0.
INF001 ERROR  Informatica-only syntax left in the output ($$PARAM, :LKP., ERROR(), ABORT(), SYSDATE, ...).
INF002 WARN   A function that exists in both languages with different semantics (DECODE, DATE_DIFF, INSTR, IIF, ...).
INF003 ERROR  Oracle/Informatica date format mask (YYYY, HH24, MI) in a strftime/strptime string.
CNV001 INFO   UNSUPPORTED/TODO marker left by the converter (expected; counted so nothing is hidden).

dbt best practices (dbt Labs structure and style guides, dbt-project-evaluator).
Layer = staging (stg_ prefix or staging/ dir) -> intermediate (int_ or intermediate/) -> marts (the rest).
BP001 WARN    Model file name is not lower snake_case.
BP002 WARN    Prefix and folder disagree (stg_ outside staging/, or a model in staging/ without stg_; same for int_).
BP003 WARN    source() used outside the staging layer.
BP004 WARN    Dependency against the layer flow (staging refs another model; intermediate refs a mart).
BP005 WARN    Model mixes source() with ref() to models (stage the source first).
BP006 WARN    Root model: no ref() and no source(), so it has no lineage.
BP007 WARN    ref()/source() used outside an import CTE.
BP008 WARN    Join without ON/USING (implicit cross join).
BP009 WARN    Documented model has no description.
BP010 WARN    No primary-key test (a column with unique + not_null, or unique_combination_of_columns).
BP011 WARN    Schema YAML documents a column the model does not produce.
BP012 WARN    Schema YAML documents a model that does not exist.
BP013 INFO    Large model (>12 CTEs or >6 joins); consider intermediate models.
BP014 INFO    SELECT DISTINCT in the final select (often hides a join fan-out).

Suppress a rule for one model with a comment: `-- dbt-lint: ignore BP003, SQL008`.
Every suppression must be justified in docs/06_lint_triage.md.

The rules are heuristics. A finding means "look here", not "this is wrong".
False positives are acceptable; silent wrong SQL is not.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

ERROR, WARN, INFO = "ERROR", "WARN", "INFO"


@dataclass
class Finding:
    file: str
    line: int
    severity: str
    code: str
    message: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.severity} {self.code} {self.message}"


# --------------------------------------------------------------------------- project

@dataclass
class Project:
    root: Path
    models: dict[str, Path]          # model name -> .sql path
    seeds: set[str]
    sources: set[tuple[str, str]]    # (source_name, table_name), lower-case
    model_docs: dict[str, dict]      # model name -> its entry under `models:` in a YAML file
    model_doc_files: dict[str, str]  # model name -> YAML file (relative) that documents it

    @property
    def documented_models(self) -> set[str]:
        return set(self.model_docs)


def load_project(root: Path) -> Project:
    cfg_file = root / "dbt_project.yml"
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    cfg = cfg or {}
    model_dirs = [root / p for p in cfg.get("model-paths", ["models"])]
    seed_dirs = [root / p for p in cfg.get("seed-paths", ["seeds"])]

    models: dict[str, Path] = {}
    sources: set[tuple[str, str]] = set()
    docs: dict[str, dict] = {}
    doc_files: dict[str, str] = {}
    for d in model_dirs:
        for sql in sorted(d.rglob("*.sql")):
            models[sql.stem.lower()] = sql
        for yml in sorted(list(d.rglob("*.yml")) + list(d.rglob("*.yaml"))):
            data = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
            for src in data.get("sources") or []:
                for tbl in src.get("tables") or []:
                    sources.add((str(src["name"]).lower(), str(tbl["name"]).lower()))
            for m in data.get("models") or []:
                name = str(m["name"]).lower()
                docs[name] = m
                doc_files[name] = yml.relative_to(root).as_posix()
    seeds = {p.stem.lower() for d in seed_dirs for p in d.rglob("*.csv")}
    return Project(root, models, seeds, sources, docs, doc_files)


# --------------------------------------------------------------------------- text helpers

_REF = re.compile(r"\{\{\s*ref\(\s*(?:['\"][^'\"]+['\"]\s*,\s*)?['\"]([^'\"]+)['\"]\s*\)\s*\}\}")
_SOURCE = re.compile(r"\{\{\s*source\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}")
_JINJA_EXPR = re.compile(r"\{\{.*?\}\}", re.S)
_JINJA_BLOCK = re.compile(r"\{%.*?%\}|\{#.*?#\}", re.S)


def _blank(m: re.Match) -> str:
    """Replace a match with the same number of newlines, so line numbers stay correct."""
    return "\n" * m.group(0).count("\n")


def render_jinja(sql: str) -> str:
    sql = _JINJA_BLOCK.sub(_blank, sql)
    sql = _REF.sub(lambda m: f"__ref__{m.group(1).lower()}", sql)
    sql = _SOURCE.sub(lambda m: f"__source__{m.group(1).lower()}__{m.group(2).lower()}", sql)
    sql = re.sub(r"\{\{\s*config\(.*?\)\s*\}\}", _blank, sql, flags=re.S)
    return _JINJA_EXPR.sub("__jinja__", sql)


def strip_comments_and_strings(sql: str) -> str:
    """Blank out comments and string literals (keeping newlines) so regex rules see only code."""
    sql = re.sub(r"/\*.*?\*/", _blank, sql, flags=re.S)
    sql = re.sub(r"--[^\n]*", "", sql)
    return re.sub(r"'(?:[^']|'')*'", lambda m: "''" + _blank(m), sql)


def line_of(text: str, needle: str) -> int:
    """1-based line of the first case-insensitive occurrence of needle (1 if not found)."""
    idx = text.lower().find(needle.lower())
    return text.count("\n", 0, idx) + 1 if idx >= 0 else 1


# --------------------------------------------------------------------------- text rules

INFORMATICA_ONLY = [
    (r"\$\$\w+", "mapping parameter/variable ($$NAME)"),
    (r":LKP\.", "unconnected lookup call (:LKP.)"),
    (r"\bSYSDATE\b", "SYSDATE (use current_timestamp, and decide session vs row time)"),
    (r"\bSESSSTARTTIME\b", "SESSSTARTTIME"),
    (r"\b(ERROR|ABORT)\s*\(", "ERROR()/ABORT() row-rejection function"),
    (r"\b(IS_SPACES|IS_NUMBER|IS_DATE|ADD_TO_DATE|GET_DATE_PART|SET_DATE_PART|REG_MATCH|REG_EXTRACT|REG_REPLACE|TO_CHAR|TO_DECIMAL|TO_INTEGER|LOOKUP)\s*\(",
     "Informatica function with no DuckDB equivalent of that name"),
]
SAME_NAME_DIFFERENT_SEMANTICS = [
    (r"\bDECODE\s*\(", "DECODE: in DuckDB it decodes BLOBs; in Informatica it is a CASE in which NULL matches NULL"),
    (r"\bIIF\s*\(", "IIF: check the NULL-condition branch and the result type"),
    # DuckDB's own date_diff('part', start, end) starts with a string literal; Informatica's does not.
    (r"\bDATE_DIFF\s*\((?!\s*')", "DATE_DIFF: the argument order and sign differ (Informatica: d1, d2, fmt; DuckDB: part, start, end)"),
    (r"\bINSTR\s*\(", "INSTR: Informatica supports start/occurrence arguments; DuckDB takes 2"),
    (r"\bTRUNC\s*\(", "TRUNC: on a date, Informatica truncates to a unit; DuckDB trunc() is numeric only (use date_trunc)"),
    (r"\bISNULL\s*\(", "ISNULL: use `x IS NULL`"),
    (r"\bTO_DATE\s*\(", "TO_DATE: DuckDB has no TO_DATE(str, fmt); use strptime with a converted mask"),
]
ORACLE_MASK = re.compile(r"\b(strftime|strptime)\s*\([^)]*'[^']*(YYYY|HH24|\bMI\b|\bMM\b|\bDD\b|MON)[^']*'", re.I)


def text_rules(rel: str, raw: str, code: str) -> list[Finding]:
    out: list[Finding] = []
    if raw.rstrip().endswith(";"):
        out.append(Finding(rel, raw.rstrip().count("\n") + 1, ERROR, "DBT001", "model ends with ';'"))
    for i, line in enumerate(raw.splitlines(), 1):
        if re.search(r"--.*\b(UNSUPPORTED|TODO)\b|/\*.*\b(UNSUPPORTED|TODO)\b", line):
            out.append(Finding(rel, i, INFO, "CNV001", line.strip()[:120]))
    for i, line in enumerate(code.splitlines(), 1):
        for pat, msg in INFORMATICA_ONLY:
            if re.search(pat, line, re.I):
                out.append(Finding(rel, i, ERROR, "INF001", msg))
        for pat, msg in SAME_NAME_DIFFERENT_SEMANTICS:
            if re.search(pat, line, re.I):
                out.append(Finding(rel, i, WARN, "INF002", msg))
        if re.search(r"\b(DECIMAL|NUMERIC)\b(?!\s*\()", line, re.I):
            out.append(Finding(rel, i, WARN, "SQL010", "DECIMAL/NUMERIC without precision; DuckDB default is (18,3)"))
    for m in ORACLE_MASK.finditer(raw):
        out.append(Finding(rel, raw.count("\n", 0, m.start()) + 1, ERROR, "INF003",
                           f"Oracle-style format mask '{m.group(2)}' in {m.group(1)}(); DuckDB uses %Y-%m-%d %H:%M:%S"))
    return out


# --------------------------------------------------------------------------- AST rules

ORDER_DEPENDENT = tuple(t for t in (getattr(exp, n, None) for n in ("First", "Last", "AnyValue", "ArgMax", "ArgMin")) if t)


def _own_select(node: exp.Expression):
    return node.find_ancestor(exp.Select)


def _is_aggregate_here(node: exp.Expression, select: exp.Select) -> bool:
    """True if node is (or sits inside) a non-window aggregate that belongs to `select`."""
    agg = node if isinstance(node, exp.AggFunc) else node.find_ancestor(exp.AggFunc)
    return bool(agg) and _own_select(agg) is select and not agg.find_ancestor(exp.Window)


def ast_rules(rel: str, sql: str, tree: exp.Expression, project: Project) -> list[Finding]:
    out: list[Finding] = []
    add = lambda sev, code, msg, needle="": out.append(Finding(rel, line_of(sql, needle) if needle else 1, sev, code, msg))

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}

    # DBT002/3/4: every relation must be a ref, source, CTE or seed.
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if not name or isinstance(t.this, exp.Anonymous) or t.find_ancestor(exp.Func):
            continue  # table functions such as read_csv(...)
        if name.startswith("__ref__"):
            target = name[len("__ref__"):]
            if target not in project.models and target not in project.seeds:
                add(ERROR, "DBT002", f"ref('{target}') does not match any model or seed", name)
        elif name.startswith("__source__"):
            src, _, tbl = name[len("__source__"):].partition("__")
            if (src, tbl) not in project.sources:
                add(ERROR, "DBT003", f"source('{src}','{tbl}') is not declared in a sources YAML", name)
        elif t.db or name not in cte_names:
            add(ERROR, "DBT004", f"hard-coded relation '{t.sql()}' (use ref()/source())", t.name)

    # Final select(s) = the outermost query, or each branch of an outermost UNION.
    def leaf_selects(node):
        if isinstance(node, exp.SetOperation):
            return leaf_selects(node.left) + leaf_selects(node.right)
        if isinstance(node, exp.Subquery):
            return leaf_selects(node.this)
        return [node] if isinstance(node, exp.Select) else []
    final_selects = leaf_selects(tree)
    final_ids = {id(s) for s in final_selects}
    for s in final_selects:
        # `select * from final` (a CTE) is the normal dbt idiom; `select *` straight from a ref/source is not.
        src = s.args.get("from_")
        src_name = src.this.name.lower() if src and isinstance(src.this, exp.Table) else ""
        if any(isinstance(e, exp.Star) for e in s.expressions) and src_name and src_name not in cte_names:
            add(WARN, "DBT006", "SELECT * straight from an upstream relation in the final select", src_name)
        names = [e.alias_or_name.lower() for e in s.expressions if e.alias_or_name]
        dups = sorted({n for n in names if names.count(n) > 1})
        if dups:
            add(ERROR, "SQL003", f"duplicate output columns: {', '.join(dups)}", dups[0])

    for node in tree.walk():
        # SQL002: x = NULL / x <> NULL
        if isinstance(node, (exp.EQ, exp.NEQ)) and (isinstance(node.left, exp.Null) or isinstance(node.right, exp.Null)):
            add(ERROR, "SQL002", f"comparison with NULL is never TRUE: `{node.sql('duckdb')}` (use IS [NOT] NULL)", "null")
        # SQL006: UNION distinct
        elif isinstance(node, exp.Union) and node.args.get("distinct"):
            add(WARN, "SQL006", "UNION removes duplicates; PowerCenter Union keeps them (UNION ALL)", "union")
        # SQL007: NOT IN (subquery)
        elif isinstance(node, exp.Not) and isinstance(node.this, exp.In) and node.this.args.get("query"):
            add(WARN, "SQL007", "NOT IN (subquery) returns no rows if the subquery yields a NULL; use NOT EXISTS", "not in")
        # SQL008: || with a bare column operand
        elif isinstance(node, exp.DPipe):
            for side in (node.left, node.right):
                if isinstance(side, exp.Column):
                    add(WARN, "SQL008", f"`{node.sql('duckdb')}`: NULL in {side.sql()} makes the whole value NULL; Informatica treats it as ''", "||")
                    break
        # SQL009: order-dependent aggregates
        elif ORDER_DEPENDENT and isinstance(node, ORDER_DEPENDENT) and not node.find(exp.Order):
            add(WARN, "SQL009", f"`{node.sql('duckdb')}` is non-deterministic without ORDER BY", node.sql("duckdb").split("(")[0])

    for sel in tree.find_all(exp.Select):
        group = sel.args.get("group")
        aggs = [e for e in sel.expressions if any(_is_aggregate_here(a, sel) for a in e.find_all(exp.AggFunc))]
        if aggs and not group:
            bare = [c for e in sel.expressions for c in e.find_all(exp.Column)
                    if _own_select(c) is sel and not _is_aggregate_here(c, sel)]
            if bare:
                add(ERROR, "SQL004", f"aggregate with bare column(s) {', '.join(sorted({c.sql() for c in bare}))} and no GROUP BY "
                                     "(PowerCenter returns the LAST row's value here)", bare[0].name)
            else:
                add(INFO, "SQL012", "global aggregate: SQL returns 1 row on empty input, PowerCenter returns 0", "select")

        # SQL005: LEFT JOIN + WHERE filter on the right-hand table
        where = sel.args.get("where")
        if where:
            for j in sel.args.get("joins") or []:
                if (j.args.get("side") or "").upper() != "LEFT":
                    continue
                alias = j.this.alias_or_name.lower()
                for c in where.find_all(exp.Column):
                    if c.table.lower() == alias and not isinstance(c.parent, exp.Is):
                        add(WARN, "SQL005", f"WHERE filters LEFT JOIN table '{alias}' ({c.sql()}); this drops the unmatched rows (now an inner join)", c.name)
                        break

        # SQL011: ORDER BY without LIMIT inside a CTE/subquery
        if sel.args.get("order") and not sel.args.get("limit") and id(sel) not in final_ids:
            add(INFO, "SQL011", "ORDER BY in a CTE/subquery without LIMIT has no effect; if a Sorter fed an order-dependent step, that step is now wrong", "order by")

    return out


# --------------------------------------------------------------------------- dbt best-practice rules
# Based on the dbt Labs "How we structure our dbt projects" and style guides, and dbt-project-evaluator.
# Layers: staging (stg_, staging/ dir) -> intermediate (int_, intermediate/ dir) -> marts (everything else).

LAYER_RANK = {"staging": 0, "intermediate": 1, "marts": 2}
SNAKE_CASE = re.compile(r"^[a-z][a-z0-9_]*$")


def layer_of(name: str, path: Path) -> str:
    parts = {p.lower() for p in path.parts[:-1]}
    if "staging" in parts or name.startswith("stg_"):
        return "staging"
    if "intermediate" in parts or name.startswith("int_"):
        return "intermediate"
    return "marts"


def _tests_of(node: dict) -> list:
    return list(node.get("data_tests") or []) + list(node.get("tests") or [])


def _test_names(node: dict) -> set[str]:
    return {(t if isinstance(t, str) else next(iter(t))).split(".")[-1] for t in _tests_of(node)}


def output_columns(tree: exp.Expression) -> list[str] | None:
    """Column names the model produces, following `select * from <cte>` up to 5 times. None if unknown."""
    ctes = {c.alias_or_name.lower(): c.this for c in tree.find_all(exp.CTE)}
    node = tree
    for _ in range(5):
        if not isinstance(node, exp.Select):
            return None
        if not any(isinstance(e, exp.Star) for e in node.expressions):
            names = [e.alias_or_name.lower() for e in node.expressions]
            return None if any(not n or "__jinja__" in n for n in names) else names
        src = node.args.get("from_")
        name = src.this.name.lower() if src and isinstance(src.this, exp.Table) else ""
        if name not in ctes:
            return None
        node = ctes[name]
    return None


def best_practice_rules(rel: str, name: str, path: Path, sql: str, tree: exp.Expression,
                        project: Project) -> list[Finding]:
    out: list[Finding] = []
    add = lambda sev, code, msg, needle="": out.append(Finding(rel, line_of(sql, needle) if needle else 1, sev, code, msg))
    layer = layer_of(name, path)
    parts = {p.lower() for p in path.parts[:-1]}

    tables = [t for t in tree.find_all(exp.Table) if t.name]
    refs = [t.name.lower()[len("__ref__"):] for t in tables if t.name.lower().startswith("__ref__")]
    model_refs = [r for r in refs if r in project.models]
    has_source = any(t.name.lower().startswith("__source__") for t in tables)

    # BP001: naming
    if not SNAKE_CASE.match(name) or name != path.stem:
        add(WARN, "BP001", f"model file name '{path.stem}' should be lower snake_case")
    # BP002: prefix must agree with folder
    for folder, prefix in (("staging", "stg_"), ("intermediate", "int_")):
        if (folder in parts) != name.startswith(prefix):
            add(WARN, "BP002", f"'{name}' is in layer '{layer}': models in {folder}/ use the '{prefix}' prefix and vice versa")
    # BP003: source() only in staging
    if has_source and layer != "staging":
        add(WARN, "BP003", f"source() used in a {layer} model; only staging models should read sources", "__source__")
    # BP004: no references to the same or a later layer from staging, none to a later layer elsewhere
    for r in model_refs:
        r_layer = layer_of(r, project.models[r])
        if LAYER_RANK[r_layer] > LAYER_RANK[layer] or (layer == "staging" and r_layer == "staging"):
            add(WARN, "BP004", f"{layer} model refs {r_layer} model '{r}' (dependencies must flow staging -> intermediate -> marts)", f"__ref__{r}")
    # BP005: mixing source() and ref() to models
    if has_source and model_refs:
        add(WARN, "BP005", "model joins source() directly with ref()'d models; stage the source first", "__source__")
    # BP006: root model
    if not refs and not has_source:
        add(WARN, "BP006", "model has no ref() or source(), so it has no lineage")
    # BP007: ref/source outside an import CTE
    for t in tables:
        n = t.name.lower()
        if (n.startswith("__ref__") or n.startswith("__source__")) and not t.find_ancestor(exp.CTE):
            add(WARN, "BP007", f"ref/source '{n.split('__')[-1]}' used outside an import CTE (put it in `with x as (select * from ...)` at the top)", n)
            break
    # BP008: implicit / cross join
    for j in tree.find_all(exp.Join):
        if not j.args.get("on") and not j.args.get("using") and (j.args.get("kind") or "").upper() != "CROSS":
            add(WARN, "BP008", f"join without ON/USING (implicit cross join): `{j.sql('duckdb')[:80]}`", j.this.alias_or_name)

    # YAML-based rules (only if the model is documented; DBT005 covers undocumented models)
    doc = project.model_docs.get(name)
    if doc is not None:
        # BP009: description
        if not str(doc.get("description") or "").strip():
            add(WARN, "BP009", "model has no description in its schema YAML")
        # BP010: primary key test (unique + not_null on one column, or a model-level combination test)
        cols = doc.get("columns") or []
        has_pk = any({"unique", "not_null"} <= _test_names(c) for c in cols) or \
            "unique_combination_of_columns" in _test_names(doc)
        if not has_pk:
            add(WARN, "BP010", "no primary-key test (a column with both unique and not_null)")
        # BP011: documented columns must exist in the output
        produced = output_columns(tree)
        if produced is not None:
            missing = [str(c["name"]).lower() for c in cols if str(c["name"]).lower() not in produced]
            if missing:
                add(WARN, "BP011", f"schema YAML documents columns the model does not produce: {', '.join(missing)}")

    # BP013: size, a sign that the model should be split into intermediate models
    n_ctes = len(list(tree.find_all(exp.CTE)))
    n_joins = len(list(tree.find_all(exp.Join)))
    if n_ctes > 12 or n_joins > 6:
        add(INFO, "BP013", f"large model ({n_ctes} CTEs, {n_joins} joins); consider intermediate models")
    # BP014: DISTINCT in the final select often hides a join fan-out
    if isinstance(tree, exp.Select) and tree.args.get("distinct"):
        add(INFO, "BP014", "SELECT DISTINCT in the final select; check for a join fan-out it may be hiding", "distinct")
    return out


def project_rules(project: Project) -> list[Finding]:
    """Rules that look at the YAML rather than a single model."""
    return [Finding(project.model_doc_files[n], 1, WARN, "BP012", f"schema YAML documents model '{n}', which does not exist")
            for n in sorted(project.model_docs) if n not in project.models]


SUPPRESS = re.compile(r"dbt-lint:\s*ignore\s+([A-Z0-9_, ]+)")


# --------------------------------------------------------------------------- driver

def lint_project(root: Path) -> list[Finding]:
    project = load_project(root)
    findings: list[Finding] = project_rules(project)
    for name, path in project.models.items():
        rel = path.relative_to(root).as_posix()
        raw = path.read_text(encoding="utf-8")
        sql = render_jinja(raw)
        model_findings = text_rules(rel, raw, strip_comments_and_strings(sql))
        if name not in project.documented_models:
            model_findings.append(Finding(rel, 1, WARN, "DBT005", "model is not documented in any schema YAML"))
        try:
            tree = sqlglot.parse_one(sql.rstrip().rstrip(";"), read="duckdb")
        except sqlglot.errors.SqlglotError as e:
            msg = str(e).splitlines()[0]
            model_findings.append(Finding(rel, 1, ERROR, "SQL001", f"does not parse as DuckDB SQL: {msg[:160]}"))
        else:
            model_findings += ast_rules(rel, sql, tree, project)
            model_findings += best_practice_rules(rel, name, path.relative_to(root), sql, tree, project)
        # Per-file suppression: `-- dbt-lint: ignore BP003, SQL008` (must be justified in docs/06_lint_triage.md).
        ignored = {c.strip() for m in SUPPRESS.finditer(raw) for c in m.group(1).split(",") if c.strip()}
        findings += [f for f in model_findings if f.code not in ignored]
    order = {ERROR: 0, WARN: 1, INFO: 2}
    return sorted(findings, key=lambda f: (f.file, order[f.severity], f.line, f.code))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project", type=Path, help="dbt project directory (contains dbt_project.yml)")
    ap.add_argument("--strict", action="store_true", help="fail on WARN as well as ERROR")
    ap.add_argument("--json", action="store_true", help="print the findings as JSON")
    ap.add_argument("--no-info", action="store_true", help="hide INFO findings")
    args = ap.parse_args(argv)

    findings = lint_project(args.project)
    if args.no_info:
        findings = [f for f in findings if f.severity != INFO]
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f)
        counts = {s: sum(f.severity == s for f in findings) for s in (ERROR, WARN, INFO)}
        print(f"\n{counts[ERROR]} error(s), {counts[WARN]} warning(s), {counts[INFO]} info")
    failing = {ERROR, WARN} if args.strict else {ERROR}
    return 1 if any(f.severity in failing for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
