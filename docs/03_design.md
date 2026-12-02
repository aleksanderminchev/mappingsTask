# 03 · Design (✅ approved 2026-12-02)

Inputs: `01_priorities.md` (capabilities, cut line), `02_reference_comparison.md` (data and validation), `00_learning_notes.md` (semantics).
Budget: about **83 of 240 min** used (Steps 0–2, halved estimates), so about **157 min** remain for Steps 3–9.

## 1. Pipeline

```
XML ──parser.py──► model.py (dataclasses) ──graph.py──► DAG per mapping (topological order)
                                                       │
                      expressions.py (tokenizer → AST → DuckDB SQL)
                                                       │
                     sqlgen.py: one CTE per transformation instance, one model per target
                                                       │
                     dbt_writer.py: models/, sources.yml, schema.yml, seeds config, dbt_project.yml, profiles.yml
                                                       │
                     __main__.py: python -m converter <xml> --out <dir>      (output = dbt code only, no data)
```

All modules are small, plain Python, and use only the stdlib plus `duckdb`/`sqlglot`/`pyyaml`, which are already installed. **No table or column name from Jaffle Shop appears in `converter/`** (genericity, R3).

## 2. The core idea: port-level lineage through connectors

- Every transformation **instance** becomes a CTE named after it in lowercase (e.g. `jnr_add_customers`). Its columns are its **output port names**.
- An input port's value is found by following its `CONNECTOR` back to `(from_instance, from_field)`. So it is always a reference to `from_cte.from_field`. **Names are never matched across instances**, which handles F1 (the swaps) automatically.
- The target's final `select` lists each target column, takes its value from the connector feeding it, and **casts it to the target column type** (C19).

## 3. dbt layout

- **One model per target.** Each model contains the CTEs of every instance upstream of that target in its mapping. Where ENRICHED shares a pipeline across its 5 targets, those CTEs are **duplicated** in each model.
  - Why: each model is then self-contained, readable and testable on its own. Intermediate models would save compute but add naming and layering work. That's P2.
- **Layer:** a mapping that reads only external sources → `models/staging/`; otherwise → `models/marts/`. Model name = the target name in lowercase (`STG_ORDERS` → `stg_orders`, `CUSTOMER_360` → `customer_360`).
- **Relations:** an XML source whose name equals a **target written by another mapping** → `{{ ref('<target lower>') }}`. Otherwise → `{{ source('raw', '<source lower>') }}`. The several Source Qualifier instances of one table become several reads of the same relation.
- **Import CTEs:** each Source Qualifier CTE is `select <connected ports> from {{ ref/source }}` at the top. Models end in `select * from final`. This satisfies the linter's `BP007`.
- **No data in the converter's output.** The deliverable is the dbt code: models, `sources.yml`, `schema.yml`, `dbt_project.yml`. The XML only describes the logic, and in a real migration the raw tables already exist in the warehouse. `sources.yml` records each source column with its `data_type`, **generated from the XML `SOURCEFIELD` types** (Oracle → DuckDB map below).
- **Data is a test/validation concern only.** The end-to-end test and the Step 7 script copy the generated project to a temporary folder, load the newer Jaffle CSVs there as `raw.raw_*` tables (typed from `sources.yml`), then run `dbt build`. The generated project itself never contains or depends on the CSVs.
- `schema.yml`: a description per model ("Converted from mapping X, target Y; transformations: …"). Tests: the XML targets carry **no key metadata**, so no primary-key tests are invented. `BP010` is triaged (see §8).

## 4. Semantic rules (each with its PowerCenter source in `00_learning_notes.md`)

| Transformation | SQL |
|---|---|
| Source Qualifier | `select <ports connected out> from <relation>` |
| Expression | Variable ports are evaluated **in port order**. Each variable's translated SQL is **inlined** into later references (so `v_PREV_X = X` followed by a comparison `v_PREV_X = X` becomes `X = X`, which is faithful to F3). Output ports = translated expressions; I/O ports pass through |
| Expression with a variable that refers to **itself** (cross-row, C17, P1) | Only the pattern `v = IIF(c, v + k, init)` is handled, as a window over the **nearest upstream Sorter's** keys (direction, `Null Treated Low` → `NULLS FIRST/LAST`, `Case Sensitive = NO` → `lower(key)`). `grp = sum(case when c then 0 else 1 end) over (order …)`; group 0 → `k * row_number()`; group n>0 → `init + k * (row_number() - 1)`. Anything else, or no upstream Sorter → the column is `NULL` with an UNSUPPORTED marker |
| Joiner Normal | `detail INNER JOIN master ON cond` |
| Joiner **Master Outer** | `detail LEFT JOIN master ON cond`. Master = the ports flagged `/MASTER`. Each output port is read from the side that owns it |
| Aggregator | `select <group-by ports>, <aggregate exprs> … group by <group-by ports>`. `COUNT(*)` and `COUNT(col)` stay distinct. No group-by, or a non-aggregated non-group port used downstream → UNSUPPORTED (C23) |
| Sorter | A pass-through CTE with no `ORDER BY`. Its keys are kept as metadata for C17. Distinct = YES → UNSUPPORTED (C24) |
| Router | One CTE per **connected** output group: `select <group ports as aliases of the input ports> from input where <cond>`. Unconnected groups (incl. DEFAULT) emit nothing. A connected DEFAULT → UNSUPPORTED |
| Filter | `where <cond>` |
| Union | `UNION ALL` of each input group, with ports matched to the output ports by connector/port order |
| Target | `select cast(<value> as <target type>) as <col>` for each target column |

**Oracle → DuckDB types:** `varchar2/char(n)` → `VARCHAR`; `number(p,s)` → `DECIMAL(p,s)` (precision capped at 38; `number` with p=0 → `DOUBLE`); `date`/`timestamp` → `TIMESTAMP`. Casting the target to `DECIMAL(15,0)` reproduces Oracle's rounding (F6).

**Expression language → DuckDB:** `IIF` → `CASE WHEN … THEN … ELSE … END`; `ISNULL(x)` → `(x IS NULL)`; `TRUNC(d)` → `date_trunc('day', d)`; `TO_CHAR(d,'DD-MM-YY')` → `strftime(d, '%d-%m-%y')`; `TO_DATE(s,'DD-MM-YY')` → `strptime(s, '%d-%m-%y')` (masks converted token by token: `YYYY YY MM DD HH24 MI SS`); `DATE_DIFF(a,b,'DD')` → `date_diff('day', b, a)`; `$$NAME` → `cast('{{ var("name", <XML default>) }}' as <type>)`; `UPPER/LTRIM/RTRIM/SUM/MIN/MAX/COUNT` unchanged; operators unchanged. Anything else → an UNSUPPORTED marker. Never passed through silently.

## 5. How unsupported items are shown
1. The column becomes `cast(null as <type>) as <col>  -- UNSUPPORTED: <what> (<why>)`, or a whole-model header comment.
2. A warning is printed by the CLI.
3. A line goes into `output/conversion_report.md` (per target: transformations, flags).
4. The linter reports `CNV001`, so nothing is hidden.

## 6. Tests
- **Parser** (`tests/test_parser.py`): instance counts per type, master/detail sides, group-by ports, router groups, connector swaps.
- **Expressions** (`tests/test_expressions.py`): table-driven tests that **run the SQL in DuckDB**, including NULL inputs (IIF with a NULL condition, nested IIF, ISNULL, date masks, DATE_DIFF sign).
- **Genericity** (`tests/fixtures/tiny_mapping.xml`): a hand-written mapping with made-up names (source → expression → filter → joiner (MO) → aggregator → router → union → target). Convert it, run it in DuckDB, and assert on exact rows. This also covers the branches the real data never reaches (Router, Union, Master Outer edge rows, NULL paths).
- **End to end:** load test data into a temporary copy of the generated project, run `dbt build` there, and run the linter on the generated project (0 errors). Both run as pytest tests.
- **Validation** (Step 7): compare with the newer reference using `02_reference_comparison.md` §3.
- **Known risks** (Step 8): xfail tests.

## 7. Confirmed scope (cut line, adjusted for the remaining ~157 min)

| Step | Planned effort | Contents |
|---|---|---|
| 3 Design | 10 | this doc |
| 4 Parser + graph | 20 | C1–C5 |
| 5 Expressions | 25 | C6, C7, C15, C16, C18 |
| 6 SQL + dbt | 40 | C8–C14, C19, seeds, writer, CLI, genericity fixture, linter |
| 7 Validate | 30 | P0 targets vs the newer reference; invariants for ENRICHED if they were generated |
| 8 Review | 15 | xfail tests for F2–F7 and the UNVERIFIED assumptions |
| 9 README | 15 | |
| **Total** | **155** | |

- **P0 (must):** all 6 staging + 5 core targets, validated.
- **P1, done only if P0 is validated:** the 5 ENRICHED targets. They come almost for free from the generic converter, but are validated by invariants only. **C17** (cross-row counter): one column each in ORDERS and ORDER_FINANCIALS. Otherwise flagged UNSUPPORTED.
- **P2 (not done):** C21–C25 (see `deferred.md`), intermediate models, `sqlfluff`, a conversion report beyond a simple list.

## 8. Expected linter triage (decided now so Step 6 doesn't stall)
- `BP010` (no primary-key test): the targets have no key metadata in the XML, and inventing keys would be hard-coding. Each one is triaged with a single reason.
- `BP013` (large model): ENRICHED models have up to ~30 CTEs, a consequence of one-model-per-target. Triaged.
- `SQL012`/`SQL011` are not expected (all Aggregators have group-by; there is no ORDER BY).

## 9. Open questions for approval
1. **Faithful vs "intended":** the plan is to reproduce the XML as written. That includes the swaps (F1), the item-less orders dropped by Master Outer (F2), the global running counter (F3), and `IS_PERISHABLE` = 0. Each is documented as an expected difference from the reference. **APPROVED by the user:** follow the connectors exactly, and print a REVIEW warning for every value that goes into a target column with a different name (see §10).
2. **Duplicating shared CTEs per target** (simple, self-contained models) instead of intermediate models. **APPROVED by the user (option A).** Intermediate models are listed as a README improvement.
3. **ENRICHED and C17 as P1 stretch** under the cut line. OK? Fact for the decision: ENRICHED reads only the STG_* targets, and **no mapping reads any ENRICHED target** (they are leaf outputs). Dropping them changes nothing in the 11 P0 tables. **DECIDED by the user:** generate them; give them basic checks only (row counts, no lost rows, totals that add up); mark them in the README as "converted, no reference to check against". C17 stays P1 stretch.
4. Python + dbt-duckdb + pytest, output in `output/dbt_project/`. **APPROVED by the user.**
5. **Data is not part of the converter's output** (changed after the user asked whether data is part of the task). The converter emits dbt code only. Data is loaded only by the tests and the validation script, to prove the generated models are equivalent. **APPROVED by the user.**

## 10. REVIEW warnings (added at the user's request, `converter/review.py`)
Read-only checks on every target column; they **never change the SQL**. Format:
`REVIEW [rule] <mapping>: column <target>.<column> (<column type>) <- port <instance>.<port> (<port type>): <detail>`
- `cross-wiring`: the port name differs from the column name. If the target also has a column named like the port, the message names the port that feeds it ("possible swap").
- `type-kind`: text / number / date-time differ.
- `scale-loss`: a number column has fewer decimal places than the port.
- `text-length`: a text port is longer than the text column.
- Not checked on purpose (noise; real overflows fail the model): whole-number precision of `double` ports, and scale-0 values going into narrower integer columns.
- Known gap: `double` ports carry `SCALE="0"` in the XML, so a double value with decimals going into `number(p,0)` (e.g. a dollar amount into a `_CENTS` column) is not detected by `scale-loss`.

## 11. Safety of generated code (added after the user asked about prepared statements)
Generated models are static SQL; no data value is ever placed into SQL text, so there is nothing to parameterise. The risk is **text from the XML** that ends up in `.sql`/`.yml` files, which dbt renders as Jinja before running. Guards (`converter/safety.py`, tests in `tests/test_sqlgen.py`):
- names must match `[A-Za-z_][A-Za-z0-9_$#]*`, otherwise conversion fails; reserved words are quoted;
- expressions are parsed, never copied: unknown characters (`;`, `:`) are rejected by the tokenizer;
- string literals are escaped (`'` → `''`); literals containing Jinja delimiters are refused (flagged UNSUPPORTED);
- comments and YAML text are flattened to one line with Jinja delimiters broken up;
- raw SQL properties (`Sql Query`, `Source Filter`, `User Defined Join`, `Pre/Post SQL`) are never copied; their presence is flagged;
- parameter defaults must match a strict pattern;
- the writer only deletes an output folder it created itself (marker file);
- XML: ElementTree never fetches external DTDs/entities; expat ≥ 2.4.1 limits entity expansion (installed: 2.8.5).
Extended after the security review (`docs/09_security_review.md`): all mapping/instance names validated up front; every header, comment, report and terminal line sanitised; expression size/depth caps; ASCII-only tokenizer.
Not covered: the privileges of the account dbt runs with. Use a role that can only create the models' tables.
