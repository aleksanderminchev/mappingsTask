# Execution Plan: Informatica PowerCenter XML → dbt converter

> **For the agent reading this at session start:**
> 1. Read `ASSIGNMENT.md` (the original task: it wins any conflict with this file), then this file, then `docs/`.
> 2. The work is a **chain**: each step consumes the outputs of the previous one and produces the inputs of the next. Run the steps **in order, one at a time**. Resume at the first step that isn't ✅ in the Progress log.
> 3. **Start a step:** set its `Status:` line to `◐ IN PROGRESS`, then check that its **Inputs** exist. If an input is missing, go back to the step that produces it. Do not improvise.
> 4. **Finish a step:** check its **Done when** criteria and write its **Outputs**. Then mark it done in **both** places:
>    - the step's `Status:` line → `✅ DONE (YYYY-MM-DD HH:MM)`,
>    - the Progress log row → ✅, start and end time, minutes, a one-line summary, and items deferred.
>    Then write the **Handoff** note (what the next step needs to know) at the bottom of the step's output doc.
> 5. Stop at every **⛔ GATE** and wait for explicit user approval.
> 6. Do not write converter code before Step 4. (The conversion linter in `tools/` was built during planning, in Step 0. It is not converter code.)
>
> **Tooling already in place (Step 0):** `.venv/` (Python 3.13, with dbt-core 1.12, dbt-duckdb, sqlglot, duckdb and pytest installed), `requirements.txt`, `tools/dbt_lint.py` plus `tests/test_dbt_lint.py`.
> Run everything with `.venv/Scripts/python.exe` (Windows). Run the tests with `.venv/Scripts/python.exe -m pytest -q`.

---

## Guiding principles (from `ASSIGNMENT.md`)

0. **Genericity (R3): no hard-coding.** The converter must derive every model from the XML. Do **not** put table names, column names or Jaffle Shop SQL in converter code. Mapping-specific values may appear only in tests and fixtures. To prove it, the tests include at least one small **synthetic mapping XML**, separate from the Jaffle Shop one, that the converter handles correctly.
1. **Accuracy over coverage.** The assignment says: "Handle what you reasonably can in the time. We care more about how you reason about the problem than about full coverage." So:
   - Every SQL statement the converter emits must be **correct, or visibly flagged**. Never emit plausible-looking SQL for logic we haven't understood or tested.
   - Anything not implemented becomes a `-- UNSUPPORTED: <what> (<why>)` marker in the SQL, a warning, and an entry in `docs/deferred.md`.
   - **Fewer targets converted correctly beats all targets converted approximately.**
2. **Prioritise on purpose.** Step 1 produces a ranked backlog (`docs/01_priorities.md`). Every later step works through that backlog **top-down** and stops at the cut line. The scope is a decision recorded in the docs, not whatever happens to be finished.
3. **Overall budget: 4 hours in total. There are no per-step time limits.** Time is measured as **estimated developer effort**: how long a normal developer, working with an agent, would realistically spend on the step. **Do not use the system clock**; agent wall-clock time is not meaningful. Write the estimate (in minutes) for every step in the Progress log, with a short basis. At each ⛔ GATE, report the total time used and the time left, and suggest moving the P0/P1 cut line if the plan won't fit. When roughly 30 minutes are left, finish the item in progress and go to Step 9 (README).
4. **Evidence over assertion.** Correctness claims are backed by tests that run SQL in DuckDB, or by the comparison with the reference.
5. **Explainable code (R15).** The user must be able to explain every line. Keep modules small, use plain Python and few dependencies, and put a short docstring on each module explaining the PowerCenter concept it handles. No clever abstractions.

**Priority levels** (assigned per item in Step 1, and used by every later step):
- **P0 (must):** the most important logic. Implement it and verify it.
- **P1 (should):** implement it if P0 is done and verified.
- **P2 (won't, this time):** not implemented. Flag it as UNSUPPORTED and list it in `docs/deferred.md`, with the reason.

## Working rules (apply to every step)

- Write findings to `docs/` as you go. Later steps and the README are built from those files, not from memory.
- Mark guesses `ASSUMPTION:` and collect them in `docs/assumptions.md`.
- Append **every** user prompt, verbatim, to `docs/prompts_log.md`, in order. The README must list prompts "starting with your initial prompt" (R13). The planning-session prompts are already logged there.
- When the user corrects the agent, or a test or validation catches an agent error, record it in `docs/agent_mistakes.md`: date, what was wrong, **how it was caught**, and the fix (R12).
- Small commits, one per step. The project folder is **already a git repo** (remote `origin` on GitHub). Commit only when the user asks, and never push without approval. Don't stage the line-ending-only change to the XML, or the `README.md` deletion, unless the user says to.
- **No secrets in any committed file or doc.** The XML contains credentials (in the command task). Never copy passwords, connection strings or tokens into docs, code, tests or logs. Refer to them only as "credentials present, not reproduced".
- **`reference/` is read-only.** Never edit, format, run `dbt build`/`dbt seed` in it, or write any file inside it. That includes `target/`, `logs/` and the `.duckdb` file, which dbt creates. To run the reference, copy it to the scratchpad or to an ignored `work/` folder first, and run it there. Don't `cd` into it either; use absolute paths. Before each commit, check that `git -C reference/jaffle_shop_duckdb status --porcelain` is empty.

## The chain

```
[0] Planning + tooling (done) ────► ASSIGNMENT.md, EXECUTION_PLAN.md, tools/dbt_lint.py
   │
ASSIGNMENT.md + XML
   │
   ▼
[1] Understand XML + prioritise ──► 01_xml_inventory.md, 01_function_inventory.md, 01_priorities.md
   ▼
[2] Compare with Jaffle Shop ─────► 02_reference_comparison.md (validation strategy per target)
   ▼
[3] Design  ⛔ approval ───────────► 03_design.md (architecture, semantic rules, confirmed cut line)
   ▼
[4] Parser and graph ─────────────► converter/model.py, parser.py, graph.py + tests
   ▼
[5] Expression translator ────────► converter/expressions.py + tests, 05_expression_semantics.md
   ▼
[6] SQL generation and dbt output ► converter/sqlgen.py, dbt_writer.py, output/dbt_project/
   ▼
[7] Validate ─────────────────────► scripts/validate.py, 07_validation_results.md
   ▼
[8] Skeptical review ─────────────► tests/test_known_risks.py, 08_risk_review.md
   ▼
[9] README  ⛔ approval ───────────► README.md
```

---

## Step 1: Understand the XML, decide what's needed, and prioritise (no code)
**Status:** ✅ DONE (2026-12-02 17:36)

**Inputs:** `ASSIGNMENT.md`, `FLOWLINE_DEMO_JAFFLESHOP.xml`, and the Informatica docs linked in `ASSIGNMENT.md` §A (mappings overview, transformation guide).
**Goal:** know exactly what the XML does, what a converter needs to handle it, and which parts matter most. Record how you got up to speed (R7).

Do:
0. **Get up to speed.** For each transformation type in the XML (Source Qualifier, Expression, Joiner, Sorter, Aggregator, Router, Filter, Union), read its page in the Informatica Transformation Guide. Write 3–5 lines per type in `docs/00_learning_notes.md`: what it does, the properties that change its output, and any surprises, such as Master Outer meaning "keep all detail rows" or an Aggregator without group-by returning the last row. **Cite the doc URL** for each claim, because Step 3's semantic rules rely on these notes.
1. Read the XML structure: `REPOSITORY > FOLDER > SOURCE / TARGET / MAPPING (TRANSFORMATION, INSTANCE, CONNECTOR) / SESSION / WORKFLOW`. Use throwaway one-off inspection commands only (grep, or a scratch script in the scratchpad), not project code.
2. For **each mapping**, write the data flow: source → each transformation → target, with the ports that flow between them (from `CONNECTOR` elements). Draw a mermaid diagram if it helps. Start each mapping section with a **3–5 sentence plain-English summary** of what it does in business terms, for example "builds one row per customer with first and last order date and lifetime spend" (R1: "work out what the mapping does").
3. For each transformation, record its type and the **properties that change what it does**:
   - Joiner: join type, which side is **master** and which is **detail**, join condition, sorted input.
   - Aggregator: group-by ports (or none), aggregate expressions, sorted input.
   - Expression: every output and variable port expression, verbatim. Keep variable ports in their own list.
   - Sorter: keys, direction, **Distinct**, case sensitivity, null ordering.
   - Router: groups, conditions, **DEFAULT** group, and which group feeds which target.
   - Filter: condition. Union: input groups and how ports map to outputs. Source Qualifier: confirm there are no overrides.
4. Build the **function and operator inventory**: every function and operator used in expressions, with counts and the mapping/transformation it appears in.
5. Record datatypes (precision and scale) and session/workflow details (run order, load type).
6. Note anything odd: unconnected ports, dead branches, targets written by several mappings.
7. **Decide what's needed: the capability list.** From the steps above, list every capability the converter must have to reproduce this XML. For example: "Joiner Master Outer", "Aggregator without group-by", "DECODE", "TO_DATE with format X", "Router DEFAULT group", "Union", "cross-mapping ref()". For each capability, record:
   - **where it is used**: which targets depend on it, and how many times it occurs,
   - **importance**: how many targets break without it, and whether downstream targets depend on those targets (the STG → mart chain),
   - **risk of silent error**: how likely a naive translation is to look right but be wrong,
   - **effort**: S / M / L.
8. **Prioritise.** Assign P0 / P1 / P2 to each capability, and from that to each **target**:
   - P0 = what's needed to convert the most important targets *correctly*. Usually: the staging chain that the marts depend on, the core marts, and any high-risk semantics those use.
   - Rank the 16 targets in conversion order (dependencies first, then business importance).
   - Draw a **cut line**: what we expect to fit in the 4 hours at the accuracy we need. Everything below it is P2 → UNSUPPORTED or deferred.
   - Explain every ranking decision in one line.

**Outputs:**
- `docs/00_learning_notes.md`
- `docs/01_xml_inventory.md` (per mapping: flow, transformations, properties)
- `docs/01_function_inventory.md`
- `docs/01_priorities.md`: the capability table (capability · used by · importance · risk · effort · P0/P1/P2), the ranked target list, the cut line, and the rationale.

**Done when:** every transformation instance in the XML is in the inventory (the counts match `ASSIGNMENT.md` §C), every capability has a priority, and every target sits above or below the cut line.
**Handoff to Step 2:** the ranked target list, plus the P0 capabilities to look for in the reference.

---

## Step 2: Compare with Jaffle Shop
**Status:** ✅ DONE (2026-12-02)

**Inputs:** `docs/01_priorities.md`, `docs/01_xml_inventory.md`, `reference/jaffle_shop_duckdb/`.
**Goal:** know which targets can be checked against the reference, and how to check the rest.

Do:
1. Read the reference: models, `schema.yml`, seeds, `dbt_project.yml`, `profiles.yml`.
2. ⚠️ The XML follows the **newer** Jaffle Shop; the reference is the **classic** one. Build a table: XML target → reference model → **match / partial / no counterpart**.
3. Compare business logic for the targets that match (for example `CUSTOMERS`/`CUSTOMER_360` vs `customers`: first order, lifetime value, order count).
4. **Validation strategy per target, starting with P0:** which input data to use (reference seeds, newer Jaffle Shop seeds, or small synthetic fixtures), and whether to compare with the reference output or with hand-written expected rows.
5. If the comparison changes any priority, for example because a P0 target turns out to be impossible to validate, update `docs/01_priorities.md` and say what changed.

**Outputs:** `docs/02_reference_comparison.md`.
**Done when:** every P0 and P1 target has a stated validation approach.
**Handoff to Step 3:** the validation strategy and any priority changes.

---

## Step 3: Plan the design ⛔ GATE
**Status:** ✅ DONE (approved 2026-12-02)

**Inputs:** the outputs of Steps 1 and 2.
**Goal:** an agreed architecture and scope before any code. Keep it to one or two pages.

Propose, in `docs/03_design.md`:
1. **Pipeline:** XML → parser → typed model (dataclasses) → DAG per mapping → expression translator → SQL generator → dbt project writer.
2. **dbt layout:** one model per target. Choose between one CTE per transformation and intermediate models, and justify the choice. `sources.yml` for `RAW_*`; `ref()` for `STG_*` read by the mart mappings.
   Follow dbt layering so the linter's best-practice rules (`BP*`) pass:
   - `STG_*` targets go in `models/staging/` as `stg_*`, read **only** `source()`, and use import CTEs.
   - Mart targets go in `models/marts/` and read **only** `ref()`.
   - Every model ends in `select * from final`.
   - Every model has a description and a primary-key test in YAML.
   Where the XML's structure conflicts with this (for example a mart mapping that reads a RAW source directly), keep the XML's semantics. Suppress the rule in that model and justify it in the triage file.
3. **Semantic rules for every P0/P1 capability**, each stated explicitly, with the PowerCenter behaviour and the SQL translation. These must include, wherever Step 1 found them:
   - Master Outer Join keeps **all detail rows**, so it becomes `detail LEFT JOIN master`. Verify this against the PowerCenter docs.
   - Aggregator with no group-by: Informatica returns the **last row** for non-aggregated ports, and **0 rows** on empty input (SQL returns 1).
   - Router: DEFAULT = no other group matched, with NULL-safe conditions. A row can go to several groups.
   - Sorter: drop the ORDER BY unless something after it depends on the order. Distinct becomes `SELECT DISTINCT`.
   - Union becomes `UNION ALL`.
   - NULL handling in `||`, `DECODE` and `IIF`.
   - Oracle → DuckDB type map.
4. **How unsupported items are shown:** the marker format, warnings, and `docs/deferred.md`.
5. **CLI:** `python -m converter <xml> --out <dir>`.
6. **Test strategy:** expression tests that run in DuckDB, parser tests, a **synthetic mapping XML** that proves the converter is generic (R3), end-to-end `dbt build`, and validation against the reference.
7. **Confirmed scope:** the cut line from `01_priorities.md` (adjusted if needed), and the time used so far against the 4-hour budget.

**Outputs:** `docs/03_design.md`.
**⛔ STOP. Present the design, the scope and cut line, the open questions, and the time used. Wait for approval. Do not start Step 4 without it.**
**Handoff to Step 4:** the approved design and scope.

---

## Step 4: Parser and graph
**Status:** ✅ DONE (2026-12-02)

**Inputs:** `docs/03_design.md` (approved), `docs/01_xml_inventory.md`.
**Goal:** a typed model and a DAG per mapping, enough to support the P0/P1 scope.

Do (in this order):
1. Parse the XML (Windows-1252 encoding, `powrmart.dtd` DOCTYPE; do not fetch the DTD).
2. Dataclasses: `Source, Target, Mapping, Transformation, Port (name, datatype, precision, scale, porttype, expression), Connector`.
3. Resolve `INSTANCE` names to transformation definitions. Build a DAG per mapping from `CONNECTOR`s and sort it topologically. **Fail loudly** on cycles or dangling connectors.
4. Cross-mapping dependencies (STG targets → mart sources).
5. Tests: the counts match the Step 1 inventory, and every property that P0 semantics depend on (join type, master/detail side, group-by ports, router groups) is parsed correctly.
6. Below the cut line: session and workflow parsing, reusable transformations and shortcuts. Defer them.

**Outputs:** `converter/model.py`, `converter/parser.py`, `converter/graph.py`, `tests/test_parser.py`.
**Done when:** the tests pass.
**Explain-back (R15):** in the chat, give the user a short walkthrough of each new module (what it does, the key function, one design choice) so they can explain it in the interview.
**Handoff to Step 5:** the parsed expression strings for all P0/P1 ports are available.

---

## Step 5: Expression translator (on its own step, because most bugs will be here)
**Status:** ✅ DONE (2026-12-02)

**Inputs:** `docs/01_function_inventory.md`, `docs/01_priorities.md`, the semantic rules in `docs/03_design.md`, the parser from Step 4.
**Goal:** Informatica expressions → DuckDB SQL, **correct for every P0 function and operator, flagged for everything else.**

Do:
1. Write a real tokenizer and parser that produces an AST (recursive descent or `lark`). No regex substitution.
2. Implement functions in priority order from the inventory. Known traps, each needing a test with NULL inputs:
   - `IIF`: a NULL condition takes the else branch.
   - `DECODE`: NULL matches NULL, so use `IS NOT DISTINCT FROM`.
   - `||` and `CONCAT`: NULL acts as an empty string in Informatica, but returns NULL in DuckDB.
   - `TO_DATE` / `TRUNC` / `ADD_TO_DATE` / `DATE_DIFF`: format strings, argument order and sign.
   - Integer division and the half-up behaviour of `ROUND`.
   - Variable ports and their evaluation order.
3. Any function or construct below the cut line, or unknown: emit an `UNSUPPORTED` marker plus a warning. Never pass it through silently.
4. Tests: table-driven, **run the SQL in DuckDB and assert on the result**, with NULL and boundary inputs.

**Outputs:** `converter/expressions.py`, `tests/test_expressions.py`, `docs/05_expression_semantics.md` (function · translation · known differences · status).
**Done when:** every P0 function has passing DuckDB-executed tests.
**Explain-back (R15):** walk the user through the tokenizer, parser and translator, and explain the NULL-semantics decisions.
**Handoff to Step 6:** which functions are supported and which are flagged.

---

## Step 6: SQL generation and dbt output
**Status:** ✅ DONE (2026-12-02)

**Inputs:** Steps 3–5, and the ranked target list in `docs/01_priorities.md`.
**Goal:** a runnable dbt project where every model is correct or visibly flagged.

Do (**targets in ranked order**, each one finished and running before the next):
1. Walk the mapping DAG and emit CTEs following the design. Apply the Step 3 semantic rules for joins, aggregators, routers, sorters and unions.
2. Write one dbt model per target, with `ref()` / `source()` and `sources.yml`. Targets below the cut line get a stub model containing an `UNSUPPORTED` header that explains what is missing, or are left out with a note. Never generate a half-converted model that runs without a flag.
3. Write `dbt_project.yml`, a DuckDB `profiles.yml`, and seeds or fixtures according to the Step 2 strategy.
4. Give each model a header comment: the source mapping, the transformations, and any flags.
5. Write the CLI entry point (`converter/__main__.py`).
6. **Genericity test (R3):** write a small hand-made mapping XML in `tests/fixtures/` (for example source → expression → filter → aggregator → target, with made-up table names). Convert it, run it in DuckDB, and assert on the result. Grep the converter code for Jaffle Shop table and column names; there must be none.
7. **Run the conversion linter** after every regeneration: `.venv/Scripts/python.exe tools/dbt_lint.py output/dbt_project`.
   - **ERROR** findings must be fixed in the **converter** (never by hand-editing the generated SQL).
   - Every **WARN** must be either fixed, or justified in one line in `docs/06_lint_triage.md` (rule · model · why it is acceptable, or which xfail test covers it). This applies to the conversion rules (`SQL*`, `INF*`) and to the dbt best-practice rules (`BP*`: layering, naming, import CTEs, descriptions, primary-key tests, documented columns that match the output).
   - If you suppress a rule in a model (`-- dbt-lint: ignore <CODE>`), the converter must write that comment, and the reason must be in the triage file.
   - **INFO** findings (`CNV001` UNSUPPORTED markers, `SQL011` dropped ORDER BY, `SQL012` global aggregate) must match what `docs/01_priorities.md` says is cut or flagged. An unexpected one is a bug.
   - Add a pytest that runs the linter on the generated project and asserts there are 0 ERRORs.
   - The linter itself (`sqlglot` + regex) is described in the docstring of `tools/dbt_lint.py`. Add a rule there if a new silent-error pattern comes up.
8. **dbt tests and docs derived from the XML (P1):** the assignment notes that dbt models "can attach tests and documentation". Generate `schema.yml` from the XML, not by hand:
   - `KEYTYPE="PRIMARY KEY"` → `unique` + `not_null`,
   - `NULLABLE="NOTNULL"` → `not_null`,
   - `DESCRIPTION` → column and model descriptions.
   This also clears the linter's `DBT005`.
9. If time allows: `output/conversion_report.md` (per target: transformations, flags, lint summary). Optionally run `sqlfluff lint --dialect duckdb` for style; that is P2.

**Outputs:** `converter/sqlgen.py`, `converter/dbt_writer.py`, `converter/__main__.py`, `output/dbt_project/`, `docs/06_lint_triage.md`.
**Done when:** `dbt build` succeeds on DuckDB for every P0 target, the linter reports **0 ERRORs** with every WARN triaged, and every target that isn't P0 is either converted correctly or flagged.
**Explain-back (R15):** walk the user through how one target's DAG becomes CTEs, using one Joiner and one Aggregator as examples.
**Handoff to Step 7:** the list of generated targets and the flags on each.

---

## Step 7: Validate against the reference
**Status:** ✅ DONE (2026-12-02)

**Inputs:** `docs/02_reference_comparison.md`, `output/dbt_project/`.
**Goal:** evidence that P0 targets are correct, not just that they run.

Do:
1. Run the **newer** reference (`reference/jaffle_shop_new`, clone `https://github.com/dbt-labs/jaffle-shop` if it's missing) from a **copy**: scratchpad or `work/`, git-ignored, never inside `reference/` itself. In the copy, relax `require-dbt-version`, add a DuckDB profile, run `dbt deps`, then `dbt seed --vars '{load_source_data: true}'`, then `dbt build`. Then run the generated project and compare, following `docs/02_reference_comparison.md` §3 (the "=", "≈" and "Δ expected" columns).
2. For each P0 target (then P1), follow its validation strategy: compare row counts, key sets, and column values using `EXCEPT` in both directions, against the reference or hand-written expected rows.
3. Sort every difference into one of three kinds:
   - a **converter bug**: fix it, and add a regression test,
   - an **expected difference** from the classic vs newer Jaffle Shop mismatch: document it,
   - an **XML ambiguity**: document it.
4. Make the comparison re-runnable (`scripts/validate.py` or `tests/test_e2e.py`).

**Outputs:** `scripts/validate.py` or `tests/test_e2e.py`, and `docs/07_validation_results.md` (target · status · explanation).
**Done when:** every P0 target is validated or its difference is explained.
**Handoff to Step 8:** the differences found and the areas that were hard to validate.

---

## Step 8: Review the converter as a skeptical senior engineer
**Status:** ✅ DONE (2026-12-02)

**Inputs:** the converter code, `docs/07_validation_results.md`, `docs/03_design.md`, `docs/06_lint_triage.md`, and the linter output.

Use the linter as a starting point: every triaged WARN in `docs/06_lint_triage.md` is a candidate risk. If the review finds a new pattern that the linter could detect from the SQL text, add a rule to `tools/dbt_lint.py` with a test. Patterns that need runtime data stay as xfail tests.
**Goal:** find where the converter is most likely to produce SQL that is **wrong but looks right**, and pin each case with a **failing or `xfail` test** that has a reason string.

Review these areas, starting with those that affect P0 targets:
- **Join types:** master/detail swap on Master Outer, NULL join keys, many-to-many joins duplicating rows, chained joins changing the grain.
- **Lookup semantics:** the XML has **no Lookup transformations**. Write down the multiple-match policy, and check the Master Outer joins that act like lookups (a non-unique master key duplicates detail rows).
- **Aggregation with no group-by ports:** the last-row value of non-aggregated ports, and 0 rows vs 1 row on empty input.
- **NULLs in expressions:** concatenation, DECODE, IIF, comparisons, `SUM` of all NULLs, `COUNT(col)` vs `COUNT(*)`.
- **Data type casting:** NUMBER precision and scale, integer division, date formats, implicit casts, truncation to target precision.
- **Sorter / Router:** dropped ORDER BY, Distinct, the DEFAULT group with NULL conditions, rows going to several groups.
- **Others found in Step 1:** Union port order and types, variable-port order, load type, encoding.

**Outputs:** `tests/test_known_risks.py`, and `docs/08_risk_review.md` (risks ranked by likelihood × impact, each linked to its test).
**Handoff to Step 9:** the ranked risk list.

---

## Step 9: README ⛔ GATE
**Status:** ◐ AWAITING APPROVAL (README drafted 2026-12-02)

**Inputs:** everything in `docs/`, the Progress log, `ASSIGNMENT.md`.

Write `README.md` with **these sections only**. Keep it short and factual, built from what was actually built (the assignment asks for a *short* README):

1. **How to run (R9):** setup (`python -m venv .venv` and `pip install -r requirements.txt`), convert, the conversion linter, `dbt build`, tests, validation, and how to get the reference project.
2. **Assumptions and what I chose not to handle (R10):** `docs/assumptions.md`, plus the P2 items and the cut line from `docs/01_priorities.md` and `docs/deferred.md`, **with the reason for each cut** (why these and not others).
3. **Where the converter is most likely to produce wrong output (R11):** `docs/08_risk_review.md` and `docs/07_validation_results.md`.
4. **Where a coding agent got something wrong, and how I caught it (R12):** *leave empty for the user* (raw notes in `docs/agent_mistakes.md`).
5. **Prompts used, starting with the initial prompt (R13):** *leave empty for the user to paste* (raw log in `docs/prompts_log.md`). Remind the user to export the full conversation, for example with Claude Code's `/export`, and commit it as a file, such as `docs/agent_conversation.md`.
6. **Process outline (R14):** the chain of steps, one line each, with what each produced and the time spent.

**Packaging (R18):** make sure `.gitignore` excludes `.venv/`, `reference/` (it is a nested clone), `.duckdb` files, `target/`, `logs/` and `__pycache__/`. Ask the user whether to submit as a GitHub repo or a zip. Do not push without approval.

**Outputs:** `README.md`. Before presenting it, go through the requirements checklist in `ASSIGNMENT.md` §B (R1–R18) and report each one as met, partly met or missing.
**⛔ STOP: present the README, the checklist result and the total time used.**

---

## Inconsistencies and open questions (from the review of the step instructions)

1. **Assignment captured** in `ASSIGNMENT.md` §A, with a requirements checklist in §B. Points it added to this plan:
   - **No hard-coding** (R3): a genericity rule plus a synthetic-XML test.
   - **Getting up to speed** (R7): `docs/00_learning_notes.md`.
   - **README:** "how you caught it" (R12), prompts starting with the initial one, and the full conversation export (R13).
   - **Explainable code** (R15) and **packaging** (R18).
   - The assignment's wording is "reasoning over full coverage", not literally "accuracy". The plan reads it as "correct or flagged, never approximated", which serves "a clear view of where it breaks".
   - The assignment says "an equivalent dbt model" (singular). This XML has 3 mappings and 16 targets, so the plan produces one dbt model per target.
2. **The reference doesn't match the XML. Resolved in Step 2:** the newer Jaffle Shop (`reference/jaffle_shop_new`) provides the input data and is the logic counterpart for STAGING and CORE. The classic `jaffle_shop_duckdb` is the example of the project shape (CSV seeds → staging → marts + tests on DuckDB). Both were verified correct (see `docs/02_reference_comparison.md` §1).
3. **Step 8 asks about lookups, but the XML has none.** It is covered as a written policy, plus a check of Master Outer joins that behave like lookups.
4. **Union (2)** and **cross-mapping dependencies** (STG → marts) were missing from the original steps. Both are now added.
5. **Master Outer Join (10 times)** is the most likely "looks right but wrong" bug, so it must be P0 in the design and the review.
6. **Accuracy over coverage:** an earlier draft preferred converting all 16 targets. That conflicted with the assignment and has been reversed. Unconverted targets are now flagged, not approximated.
7. **Step "9.9"** is assumed to mean Step 9.
8. **Stack assumed:** Python + dbt-duckdb + pytest (see `ASSIGNMENT.md` §D).
9. **Gaps found in the second review of `ASSIGNMENT.md` (now fixed in the steps):**
   - **R1:** a plain-English summary of what each mapping does (Step 1).
   - **"Attach tests and documentation":** `schema.yml` tests and descriptions derived from XML keys, nullability and descriptions (Step 6).
   - **R15:** an explain-back after Steps 4, 5 and 6, so the user can explain every module.
   - **R9:** an environment setup step (`requirements.txt`, `.venv`).
   - **R16:** the conversion linter, plus lint triage feeding the risk review (Steps 6 and 8).
10. **Optional:** the assignment offers a contact for questions. The classic vs newer Jaffle Shop mismatch could be checked with them. Otherwise, document it as an assumption.

---

## Progress log

Update a row when a step starts (◐ and start time) and when it finishes (✅, end time, minutes, summary, deferred items).
Status key: ☐ TODO · ◐ IN PROGRESS · ✅ DONE · ⏭ SKIPPED (with reason)

| # | Step | Status | Start | End | Minutes | Summary | Deferred / flagged |
|---|---|---|---|---|---|---|---|
| 0 | Planning + conversion linter | ✅ | 2026-12-02 | 2026-12-02 | ~20 (estimate, halved per user: planning, linter) | Plan, ASSIGNMENT.md, prompt and mistake logs; `tools/dbt_lint.py`: 22 conversion and SQL rules plus 14 dbt best-practice rules, 49 tests passing. On the read-only reference project there are 4 known warnings, one of them a real docs/code mismatch upstream. | – |
| 1 | Understand XML and prioritise | ✅ | 2026-12-02 | 2026-12-02 | ~38 (estimate, halved per user: XML analysis, docs research, 4 docs) | Inventory of all 98 transformations; 7 cross-cutting traps found (connector swaps, Master Outer direction, cross-row variable ports, unconnected Router DEFAULT, 2-digit-year date, target precision, default values); 25 capabilities prioritised; cut line P0 = 6 staging + 5 core targets | C21–C25 → P2 (port precision mid-pipeline, ERROR() defaults, agg without group-by, unsupported transformation types, session append semantics) |
| 2 | Compare with Jaffle Shop | ✅ | 2026-12-02 | 2026-12-02 | ~25 (estimate, halved per user: run and verify 2 references, mapping) | Newer Jaffle Shop seeds = input; both references verified correct (classic: 1 docs bug; newer: 2 design weaknesses); per-target validation table with expected differences (483 item-less orders dropped, money unit swaps, IS_PERISHABLE always 0, global order counter) | Synthetic fixtures added as P0 for Router/Union/Master-Outer/F3 paths that real data never reaches |
| 3 | Design ⛔ | ✅ | 2026-12-02 | 2026-12-02 | ~10 (estimate) | docs/03_design.md approved: follow connectors exactly + REVIEW warnings, shared CTEs repeated per model (option A), ENRICHED generated with basic checks only, no data in output | Intermediate models → README improvement |
| 4 | Parser and graph | ✅ | 2026-12-02 | 2026-12-02 | ~25 (estimate: parser, graph, REVIEW warnings added by user request) | converter/model.py, parser.py, graph.py, review.py, __main__.py; 24 new tests (73 total) pass; sample gives 21 REVIEW warnings (19 cross-wiring, 2 scale-loss) | Scale loss from `double` ports is undetectable (the XML gives them scale 0) |
| 5 | Expression translator | ✅ | 2026-12-02 | 2026-12-02 | ~25 (estimate) | converter/expressions.py: tokenizer → recursive-descent AST → DuckDB SQL, type-aware TRUNC/TO_CHAR/booleans, variable-port inlining; 150/152 sample ports translate (2 = cross-row counter, flagged); 59 DuckDB-executed tests (132 total + 1 strict xfail for A8); mutation check: 2 injected bugs → 6 failures | DECODE/ROUND/etc. flagged (not in sample); DATE_DIFF MM/YY units flagged |
| 6 | SQL gen and dbt output | ✅ | 2026-12-02 | 2026-12-02 | ~45 (estimate: generator, writer, safety guards added on user question, fixtures) | converter/sqlgen.py, dbt_writer.py, safety.py, CLI `--out`; 16 models generated, `dbt build` on newer Jaffle data PASS=34 ERROR=0; linter 0 errors (16 BP010 triaged); genericity fixture covers SQ/EXP/FIL/AGG/JNR(MO)/SRT/RTR(+DEFAULT)/UNION; injection guards (identifiers, literals, Jinja, raw SQL, overwrite) tested; port lineage keeps flags only where the value reaches the target; 147 tests + 1 xfail | C17 counter flagged (orders, order_financials); intermediate models not done |
| 7 | Validate | ✅ | 2026-12-02 | 2026-12-02 | ~20 (estimate) | scripts/validate.py: 37 checks (=, ≈, Δ, invariants) all as expected; tests/test_e2e.py runs it when JAFFLE_REF_DB is set; docs/07_validation_results.md. No converter bugs; one wrong expectation corrected (ORDER_TOTAL rounding) | Unreached paths only covered by fixtures; ENRICHED by invariants |
| 8 | Skeptical review | ✅ | 2026-12-02 | 2026-12-02 | ~15 (estimate) | docs/08_risk_review.md: 15 risks ranked; tests/test_known_risks.py: 7 pinned behaviours + 4 strict xfails (each confirmed to fail on its assertion); converter now flags case-insensitive joins/distinct and non-default transformation scope | R2 port-type enforcement and R1 cross-row state remain unimplemented |
| 9 | README ⛔ | ◐ awaiting approval | 2026-12-02 | | ~10 (estimate) | README.md drafted (agent-mistakes and prompts sections left for the user); .gitignore extended; R1–R18 checklist reported | |
| | **Total (budget 240 min)** | | | | | | |
