# Original Assignment: Reference

> The agent uses this file to check its work against the original task. If anything in `EXECUTION_PLAN.md` conflicts with this file, **this file wins**.
> Source: Infinite Lambda take-home assignment (Ashby). Section A is the user's paste of the original text.

---

## A. Original assignment text (verbatim)

**Take-home exercise: Informatica PowerCenter to dbt converter**

This exercise is part of our interview process for the Product Engineer role. Plan for about four hours of work. You have one week from receipt to return it.

### What we are asking

Build a small tool that converts an Informatica PowerCenter mapping into an equivalent dbt model. We have attached one sample PowerCenter mapping file in XML to work from. Download the demo XML workflow here: https://github.com/infinitelambda/flowline-pwc-demo

The workflow is based on the dbt Jaffle Shop demo project, which is public. You can check it out for more context: run it, look at its models, and check your converter's output against it. Build a converter that derives the dbt model from the XML. Do not hard-code the jaffle shop output, because we are assessing the conversion logic, not the final SQL.

You are not expected to know either tool in advance. Part of what we want to see is how you get up to speed on an unfamiliar system, so the reading below is enough to start.

### Background

Informatica PowerCenter is an ETL tool. A mapping describes how data moves from source tables to target tables through a chain of transformations (filters, joins, lookups, aggregations, and so on). Mappings can be exported as XML, which is the format we have given you.

- Mappings overview: https://docs.informatica.com/data-integration/powercenter/10-5/designer-guide/mappings/mappings-overview.html
- Transformation guide: https://docs.informatica.com/data-integration/powercenter/10-5/transformation-guide/preface.html

dbt transforms data already in a warehouse using SQL. A dbt model is a single SQL select statement in a .sql file that dbt turns into a table or view. Models can reference each other, and you can attach tests and documentation.

- What is dbt: https://docs.getdbt.com/docs/introduction
- About dbt models: https://docs.getdbt.com/docs/build/models
- SQL models: https://docs.getdbt.com/docs/build/sql-models
- Quickstart guides: https://docs.getdbt.com/guides
- Jaffle shop reference project (runs locally with DuckDB in about a minute): https://github.com/dbt-labs/jaffle_shop_duckdb

### The task

- Read the sample PowerCenter XML and work out what the mapping does.
- Build a converter, in any language you choose, that reads a PowerCenter mapping XML and produces an equivalent dbt model.
- Include tests. You can check your output against the jaffle shop reference project.
- Handle what you reasonably can in the time. We care more about how you reason about the problem than about full coverage.

### Using coding agents

We expect you to use coding agents such as Claude Code or Cursor. This is how the team works day to day, and we want to see how you use them. If you do not have access to a tool, tell us and we may be able to provide access or refund you for your spend.

### What to submit

A GitHub repository (public, or private with access granted to [GitHub handles]) or a zipped folder, with a short README that covers:

- How to run it.
- What you assumed, and what you chose not to handle.
- Where the converter is most likely to produce wrong output.
- Where a coding agent got something wrong, and how you caught it.
- The prompts you gave the coding agent, starting with your initial prompt. If your tool can export the full agent conversation, include it as a file in the repository.
- A short outline of the process you followed with the agent to build the solution.

### What we are looking for

- You understand the code you submit and can explain any part of it.
- Sensible handling of the conversion, with a clear view of where it breaks.
- Clear reasoning in the README.

### Logistics

- Effort: about 04 hours. Please do not over-invest.
- Deadline: one week from receipt.
- Questions: contact Chau @ chau@infinitelambda.com

---

## B. Requirements checklist (taken from §A; the agent ticks these off at Step 9)

| # | Requirement | Source in §A | Plan step |
|---|---|---|---|
| R1 | Work out what the mapping does from the XML | The task, bullet 1 | 1 |
| R2 | Converter in any language: reads a PowerCenter mapping XML → equivalent dbt model(s) | What we are asking; The task | 4–6 |
| R3 | **Generic conversion logic. Do not hard-code the Jaffle Shop output.** | What we are asking | all (see the Genericity rule) |
| R4 | Include tests | The task, bullet 3 | 4, 5, 7, 8 |
| R5 | Check the output against `jaffle_shop_duckdb` | The task, bullet 3 | 2, 7 |
| R6 | Handle what's reasonable; **reasoning over coverage** | The task, bullet 4 | 1 (priorities), all |
| R7 | Show how you got up to speed on an unfamiliar system | What we are asking | 1 (learning notes) |
| R8 | Use a coding agent, and show how | Using coding agents | all (logs) |
| R9 | README: how to run | What to submit | 9 |
| R10 | README: assumptions + what you chose not to handle | What to submit | 9 |
| R11 | README: where the output is most likely wrong | What to submit | 8, 9 |
| R12 | README: where the agent got something wrong **and how you caught it** | What to submit | 9 (user) |
| R13 | README: prompts, **starting with the initial prompt**; plus the full conversation export as a file, if possible | What to submit | 9 (user) |
| R14 | README: short process outline | What to submit | 9 |
| R15 | You can explain every part of the code: keep it small and readable | What we are looking for | 4–6 |
| R16 | A clear view of where it breaks | What we are looking for | 7, 8 |
| R17 | About 4 hours; do not over-invest | Logistics | all |
| R18 | Submit as a GitHub repo (public, or private with access) or a zip | What to submit | 9 |

## C. Facts verified from the provided files

- `FLOWLINE_DEMO_JAFFLESHOP.xml` (from `infinitelambda/flowline-pwc-demo`): 1 workflow, 3 sessions, 3 mappings (`m_FL_JS_STAGING_FULL`, `m_FL_JS_MARTS_CORE`, `m_FL_JS_MARTS_ENRICHED`), 6 RAW sources, 16 targets.
  Transformations: Source Qualifier 28, Expression 25, Joiner 16 (10 Master Outer, 6 Normal), Sorter 15, Aggregator 9, Router 2, Filter 1, Union 2. **No Lookups.** No Source Qualifier SQL overrides.
- `reference/jaffle_shop_duckdb`: the **classic** dbt Jaffle Shop on DuckDB (customers, orders, payments). It is the reference named in the assignment, and it is used as the **example of the project shape** (CSV seeds → staging → marts + tests). Verified correct (28/28; one docs bug).
- `reference/jaffle_shop_new`: the **newer** dbt Jaffle Shop (`dbt-labs/jaffle-shop`, commit `5beb145`, read-only clone). Its raw seeds match the XML's RAW sources by table and column name, so it is the **input data** and the **logic counterpart** for STAGING and CORE. Verified correct (43/43 + 6 seeds). See `docs/02_reference_comparison.md`.

## D. Decisions and open items

- [x] Language: free choice → **Python** (assumed; confirm at the Step 3 gate).
- [x] Warehouse: not specified → **DuckDB**, because the reference project uses it.
- [x] Input data: newer Jaffle Shop seeds; the generated project mirrors the classic reference's shape (decided with the user in Step 2).
- [ ] Submission: GitHub repo or zip. The project folder is already a git repo with a GitHub remote. Decide at Step 9. The reference project is a nested git clone: don't commit it; document how to clone it instead.
