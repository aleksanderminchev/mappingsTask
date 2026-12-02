# Assumptions (collected from all steps)

Format: ID · assumption · why · how it will be checked or covered.

## Step 1
- **A1** · Variable ports are evaluated top to bottom in XML order, and keep their value across rows (numeric variables start at 0). · Confirmed by web search results quoting the Informatica docs (see `00_learning_notes.md`). · Unit test in Step 5 and a risk test in Step 8.
- **A2** · Master Outer = `detail LEFT JOIN master`; master = the ports flagged `/MASTER`. · Confirmed via search results quoting the docs. · Tests in Steps 4 and 8.
- **A3** · Joiner NULL keys never match. · Confirmed via search results. · Same as SQL `=`.
- **A4** · Router: a row goes to every group with a TRUE condition. A NULL or FALSE condition sends it to DEFAULT, and an unconnected DEFAULT drops it. · UNVERIFIED (docs not fetchable); widely documented. · xfail/edge test in Step 8.
- **A5** · Filter drops rows whose condition is NULL. · UNVERIFIED. · Same as SQL `WHERE`.
- **A6** · Union = `UNION ALL`, with no deduplication. · UNVERIFIED. · Test in Step 8.
- **A7** · `IIF` with a NULL condition returns the else value. · UNVERIFIED. · Same as `CASE WHEN`.
- **A8** · `TO_DATE(…,'DD-MM-YY')` places 2-digit years in the current century (20xx). · UNVERIFIED. · DuckDB `%y` gives 2000–2068 for 00–68, which matches for Jaffle Shop dates (2016–2026). A risk test covers years ≥ 69.
- **A9** · `DATE_DIFF(d1, d2, 'DD')` = d1 − d2 in days (positive when d1 is later), **fractional** for times within a day. · UNVERIFIED sign; the sample truncates both dates, so the fraction never shows. · Tested in Step 5.
- **A10** · `TRUNC(date)` with no format truncates to the day. · UNVERIFIED. · A test.
- **A11** · With `Enable high precision = NO`, decimal port precision and scale are not enforced mid-pipeline; values are only rounded when written to target columns. · UNVERIFIED. · Deferred (C21), documented as a risk.
- **A12** · Targets are rebuilt in full each run (dbt `table`), even though the sessions are Insert + Truncate = NO (append). · A deliberate simplification. · README.
- **A13** · `$$RUN_DATE` = the XML default `2025-12-31` (the parameter file isn't provided). It is exposed as a dbt var. · README.
- **A14** · The command task `cmd_FL_JS_CREATE_RPT_VIEWS` (external sqlplus script) is out of scope.
- **A15** · Output-port default values (`ERROR('transformation error')`, `0`) only apply to calculation errors. They are ignored. · Deferred (C22).

## Step 5
- **A16** · Informatica TRUE/FALSE are the integers 1/0; a number used as a condition is TRUE when non-zero. · Documented Informatica behaviour. · Tests in Step 5.
- **A17** · `IIF(c, a)` without an else returns 0 / '' / NULL by result type. · UNVERIFIED (not used in the sample). · Test in Step 5.
- **A18** · `||` treats NULL as '' unless both sides are NULL. · UNVERIFIED (not used in the sample). · Test in Step 5.
- **A19** · Division by zero: DuckDB returns NULL; the Informatica result is not verified. Every division in the sample is guarded by `IIF(x = 0, 0, …)` except `/100`. · Risk listed for the README.

## Step 6
- **A20** · A Sorter's order is dropped; the only consumer of row order in the sample is the cross-row counter, which is flagged. · Design. · README.
- **A21** · Source tables live in a schema named after the XML source `OWNERNAME` (`raw`); STG tables read by other mappings become `ref()`. · Design. · README.
- **A22** · An unsupported port only flags a model when port lineage (connectors, expression references, filter/router/join conditions, group-by keys) shows it can affect that target. · Design. · Tests.

## After Step 9 (robustness and dbt conventions)
- **A23** · A target pre-SQL that is exactly `TRUNCATE TABLE [schema.]<that target>` is equivalent to dbt rebuilding the table and is accepted; any other instance/session pre/post SQL or override is flagged and never applied. · Design. · `tests/test_sqlgen.py::test_target_pre_sql`.
- **A24** · Mapping parameters (`ISPARAM=YES`) are project-wide dbt vars with the XML default; differing defaults for the same name stop the conversion. Persistent variables (`ISPARAM=NO`) are flagged where used. · Design. · Tests.
- **A25** · One dbt model per target table: a table loaded by several target instances or mappings stops the conversion. · Design. · `test_same_target_loaded_twice_fails_before_writing`.
- **A26** · The XML target definition is the model's contract (names, order-independent, and DuckDB types), enforced by dbt at build time. · Design. · Contract mutation check (a changed type fails `dbt build`).
