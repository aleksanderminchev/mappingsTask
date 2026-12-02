# PowerCenter → dbt converter


## How to run

### Requirements

| | |
|---|---|
| **Python** | **3.13** recommended; this is the only version tested (3.13.17). The code needs at least **3.10** (it uses `X \| None` type syntax). 3.10–3.12 should work but have not been tested; dbt-core's own supported Python range also applies. |
| **Packages** | `requirements.txt`. Tested with dbt-core 1.12.8, dbt-duckdb 1.11.1, duckdb 2.0.1, sqlglot 30.37, PyYAML 6.0.4, pytest 9.2. |
| **Database** | None to install: DuckDB runs in-process. |
| **git** | Only to download the Jaffle Shop test data (optional). |
| **Tested on** | Windows 11 with PowerShell 5.1, cmd.exe and Git Bash. The Linux/macOS commands below are the standard equivalents but were **not run** for this submission. |

### 1. Set up once: create and activate a virtual environment

Run these from the repository root. Only the activation line differs between terminals.

| Machine / terminal | Create the environment | Activate it |
|---|---|---|
| Linux / macOS: bash, zsh | `python3 -m venv .venv` | `source .venv/bin/activate` |
| Linux / macOS: fish | `python3 -m venv .venv` | `source .venv/bin/activate.fish` |
| Windows: PowerShell | `py -3.13 -m venv .venv` | `.venv\Scripts\Activate.ps1` |
| Windows: cmd.exe | `py -3.13 -m venv .venv` | `.venv\Scripts\activate.bat` |
| Windows: Git Bash | `py -3.13 -m venv .venv` | `source .venv/Scripts/activate` |

Then, in any terminal:

```
python -m pip install -r requirements.txt
```

Troubleshooting:
- **PowerShell refuses to run `Activate.ps1`** ("running scripts is disabled"): run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first. This only affects the current window.
- **No `py` launcher on Windows:** use `python -m venv .venv`.
- **Some Linux distributions need the venv module installed first**, e.g. `sudo apt install python3-venv` on Debian/Ubuntu.
- **Without activating**, call the environment's Python directly: `.venv/bin/python` on Linux/macOS, `.venv\Scripts\python.exe` on Windows.

### 2. Convert, lint, test

After activation, these commands are the same in every terminal. Forward slashes work on Windows too.

```
# Convert: prints REVIEW / UNSUPPORTED warnings, writes the dbt project and conversion_report.md
python -m converter FLOWLINE_DEMO_JAFFLESHOP.xml --out output/dbt_project

# Only print the REVIEW warnings (no files written)
python -m converter FLOWLINE_DEMO_JAFFLESHOP.xml

# Conversion linter (0 errors expected; warnings triaged in docs/06_lint_triage.md)
python tools/dbt_lint.py output/dbt_project

# All tests (the end-to-end validation is skipped unless step 4 is set up)
python -m pytest
```

`--out` only replaces a folder the converter created itself (it leaves a marker file). It refuses to overwrite any other non-empty folder.

### 3. Optional: run the generated models on test data

The generated project contains no data. To run it, use the newer Jaffle Shop CSVs, which match the XML's RAW sources. These commands are the same in every terminal:

```
git clone https://github.com/dbt-labs/jaffle-shop reference/jaffle_shop_new
python tools/build_with_data.py output/dbt_project reference/jaffle_shop_new/seeds/jaffle-data work
```

 The tool copies the project into `work/`, loads each CSV as a `raw.raw_*` table typed from `_sources.yml`, and runs `dbt build`. `work/` must be new, empty, or created by an earlier run of this tool; it refuses to delete anything else.

### 4. Optional: validate against the Jaffle Shop reference

The reference must be built from a **copy** of `reference/jaffle_shop_new`, so the clone is never modified. In the copy:
1. Relax `require-dbt-version` in `dbt_project.yml`.
2. Add a DuckDB profile.
3. Run:
   ```
   dbt deps
   dbt seed --vars "{load_source_data: true}"
   dbt build
   ```
   Double quotes work in every terminal, including cmd.exe, which does not treat single quotes as quoting.

Then compare the two databases with the 37 checks:

```
python scripts/validate.py work/warehouse.duckdb <path to reference .duckdb>
```

Or regenerate, build and validate from scratch through pytest. Only the syntax for setting the environment variable differs:

| Terminal | Command |
|---|---|
| bash, zsh, Git Bash | `JAFFLE_REF_DB=/path/to/reference.duckdb python -m pytest tests/test_e2e.py` |
| fish | `env JAFFLE_REF_DB=/path/to/reference.duckdb python -m pytest tests/test_e2e.py` |
| PowerShell | `$env:JAFFLE_REF_DB = "C:\path\to\reference.duckdb"; python -m pytest tests/test_e2e.py` |
| cmd.exe | `set "JAFFLE_REF_DB=C:\path\to\reference.duckdb"`, then `python -m pytest tests/test_e2e.py` |

### Layout

| Folder | Contents |
|---|---|
| `converter/` | parser → graph → expressions → sqlgen → dbt_writer, plus `review.py` and `safety.py` |
| `tools/` | the linter and the data loader |
| `scripts/validate.py` | the 37 validation checks |
| `tests/` | all tests |
| `docs/` | step-by-step notes |

## Assumptions and what I chose not to handle

**Main assumptions** (full list with reasons: `docs/assumptions.md`):
- **Faithful to the XML, not to the intent.** Values follow the connectors, so the XML's wiring errors are reproduced: swapped `X` / `X_CENTS` money columns, a 3-way rotation in `CUSTOMER_360`, a band that compares cents with 50. Every value written to a differently named column, and every type/scale/length loss, is printed as a **REVIEW** warning (21 on the sample) and written into the model header.
- Master Outer join = `detail LEFT JOIN master` (all detail rows kept). Variable ports are evaluated in order and inlined; outputs after variables.
- `Enable high precision` is OFF in the sessions, so port precision is not enforced mid-pipeline; values are rounded only when cast to the target column type.
- Mapping parameters become dbt vars declared once under `vars:` in `dbt_project.yml`. `$$RUN_DATE` → `run_date`, default `2025-12-31` from the XML. The ENRICHED session names a parameter file that is not in the XML, so pass the real date with `dbt build --vars "{run_date: '...'}"`.
- Targets are rebuilt as tables. A target pre-SQL that only truncates that same table (as in every sample target) is equivalent and accepted; any other pre/post SQL, SQL override or session-level override is never applied and is flagged.
- Every model has an **enforced dbt contract** built from the XML target definition, so dbt checks column names and types at build time. Generated projects pin `require-dbt-version: >=1.10.0, <2.0.0`.
- Sorter order is dropped (SQL tables are unordered); only cross-row ports depend on it, and those are flagged.

**Not handled, and why** (`docs/deferred.md`, `docs/01_priorities.md`). The cut line was chosen by what the sample needs and what can be verified within ~4 hours: all 6 staging and 5 core targets first (P0), validated against the reference; the 5 ENRICHED targets second (no reference exists, so invariants only).
- **Cross-row variable ports** (the running `CUSTOMER_ORDER_NUMBER`): flagged, column NULL. Needs a window function over the upstream Sorter keys; out of time.
- **Port datatype enforcement mid-pipeline** and **output-port default values / `ERROR()`**: require modelling PowerCenter's internal type and error handling.
- **Lookup, Update Strategy, Sequence, Normalizer, mapplets, SQL overrides**: not in the sample. A model needing one becomes a flagged stub with no rows; raw SQL from the XML is never copied.
- **Aggregator without group-by / last-row ports**: not in the sample; flagged.
- **Persistent mapping variables** (`ISPARAM=NO`, incremental state): every port that reads one is flagged; a dbt incremental model would be needed.
- **One table loaded by several target instances or mappings**: conversion stops with an error instead of writing one model over another.
- **Session and workflow logic** (load order, append, the command task running an external script).
- **Intermediate models**: ENRICHED models repeat their shared CTEs (up to 36 per model). Splitting them is the next improvement.

## Where the converter is most likely to produce wrong output

Ranked; details and tests in `docs/08_risk_review.md`, results in `docs/07_validation_results.md`.

1. **Cross-row variable ports** (running counters, previous-row values): flagged as NULL, not converted. Common in real mappings.
2. **Port datatypes are only applied at the target.** PowerCenter converts each expression result to its port type (always for integers; for decimals with high precision ON). A mapping relying on that will drift silently. Pinned by an xfail test.
3. **Joins on non-unique keys multiply rows** (as in PowerCenter). A Master Outer join used like a lookup can fan out without any warning.
4. **Faithful but surprising output**: the swaps above are reproduced by design and look plausible. Read the REVIEW warnings.
5. **Rounding into the target**: exact halves round away from zero (like Oracle), but a double such as 0.285 becomes 0.28. Oracle's result is unverified. `TAX_PAID_CENTS` loses its decimals in 61,296 of 61,948 rows (faithful to the XML).
6. **Two-digit years** (`TO_DATE(…,'YY')`, years 69–99): DuckDB gives 19xx, PowerCenter 20xx. Pinned by an xfail test.
7. **The run date**: recency and RFM columns depend on `run_date`; the production value comes from a parameter file that is not in the XML.
8. **The validation is partly circular**: 10 of the 37 checks compare with the reference *after* applying the transformation I read from the XML. Paths the data never reaches (Router APAC/EMEA/DEFAULT, NULL keys) are checked only on hand-written fixtures; ENRICHED margins, shares and RFM scores only by invariants.

**Security** (`docs/09_security_review.md`, `tests/test_security.py`). The generated SQL contains no data values, so there is nothing to parameterise; the risk is XML text reaching `.sql`/`.yml` files that dbt renders with Jinja. Names are validated, literals escaped, Jinja delimiters refused or neutralised, raw SQL never copied, expressions size- and depth-limited, workflow secrets never read. A dedicated security pass found and fixed a real injection through the model header (a mapping name with an encoded newline), plus resource-exhaustion and tooling issues. Remaining: `dbt build` runs whatever is in the project, so review generated code and use a least-privilege account.

## Where a coding agent got something wrong, and how I caught it

Most of the agent's mistakes fell into a few patterns, and I caught them in different ways.

The first problems were about the requirements. The agent tried to fetch the assignment page, but the page needs JavaScript to load, so the fetch returned only the title. The agent wrote its first plan without the real requirements. It did tell me about this, so I pasted the full assignment text into the repository, and we checked the plan against it. Comparing the two showed that the plan had missed the rule about not hard coding the Jaffle Shop output. We added that rule, plus a test that runs the converter on a small made up mapping. A later draft of the plan said it was better to convert all 16 targets with some features flagged than fewer targets done properly. That goes against what the assignment asks for, so I restated that only the most important parts need to be built. The principle became accuracy over coverage: every output is either correct or clearly flagged, never approximated.

Some mistakes were about the agent's working environment. Twice it changed into the reference project folder while running commands, and that moved the whole session there. The first time, I thought the reference project had been modified and asked for the changes to be reverted. We checked git and nothing had changed. The agent noticed the second time itself. From then on it used full paths and only ran the reference project from a separate copy. It also told me there was no git repository yet. It had checked the parent folder instead of the project folder, and I pointed out that a repository was already cloned there. When it reported how long each step took, it used the system clock, which said nine minutes for a step. That says nothing about real development effort, so I asked for estimated developer time instead.

Some mistakes were in the numbers and the output. The agent counted transformations per mapping by hand and got two mappings wrong. The overall total still matched, which hid the error. It found this when it recounted with a script before relying on the numbers. It learned that a correct total does not mean the parts are correct. The first version of the converter also flagged an unsupported column in four models when only two of them actually used it, because the four models shared the same intermediate step. Flagging too much hides the real problems, so the agent added tracking of which columns actually reach each target. It made that tracking cautious, so that anything uncertain still counts as a dependency. Later, while adding dbt contracts, the agent found that one model had been published with no documented columns. The code looked up the target by its instance name instead of its table name. Neither the linter nor the tests had caught it. It was fixed, and there is now a test that every model documents every column. In a separate review of other XML problems, the agent found that if two targets loaded the same table, the second model would silently overwrite the first. The converter now stops before writing anything when that happens.

Some mistakes were in tests and tooling. Two tests had wrong expectations. One assumed the mappings appear in the XML in the order they run. The other was a security test whose failure at first looked like malicious code leaking into the SQL. When we read the generated file, the payload was not in it at all, because the converter refuses that text completely. We fixed the tests instead of the code, and the lesson was to read the failure before deciding which side is wrong. A linter rule flagged a correct DuckDB date function as if it were the Informatica version, so we narrowed the rule to match only the Informatica argument order. During one edit, the agent also corrupted a source file by writing invisible control characters into it. The next command failed straight away, and the agent rewrote the small file cleanly.

The most serious mistake was about security. The agent reported that text from the XML could never reach executable SQL or template code. That was not true: the mapping and instance names were written into each model's header without being cleaned. A name containing an encoded line break could have injected a live template command into every generated model. I caught this by asking for a dedicated security review. The agent then went through every place the converter writes text and proved the problem with a working example. The fix validates names up front and cleans all text written to comments, reports and the terminal, with regression tests to keep it fixed. The same review found and fixed three more problems: memory and CPU blowup from deeply repeated or nested expressions (very deep nesting also crashed the parser), Unicode characters getting into the SQL, and a test tool that deleted its work folder without checking. The lesson was to protect every place text is written, not only the inputs you happen to think of.

I also added a linter for the generated dbt project early in the process. It runs after every regeneration, so mistakes the agent repeated were caught automatically instead of by reading the output.

## Prompts used

Raw logs: docs/prompts_log.md. Agent conversation export: `2026-12-03-005137-local-command-caveatthe-command-below-was-run-d.txt`.
# Prompts log (verbatim, in order)

Raw material for the README section "Prompts used, starting with the initial prompt". Append every new user prompt below.

---

## Session 1: planning (2026-12-02)

### Prompt 1 (initial prompt)
```
Create a list of steps to Execute this assignment https://you.ashbyhq.com/Infinite%20Lambda/assignment/b4580d93-8328-4e7c-bfc1-81a9f89dfedf save it in a .MD file for context reuse when starting the LLM here. Make it so that the agent/llm follows and executes every step one after another.
1. Understand the XML (no code yet
2. Compare with Jaffle Shop
3. Plan the design (ask it to wait for your approval)
4. Parser and graph
5. Expression translator (on its own, because this is where most bugs will be)
6. SQL generation and dbt output
7. Validate against the reference
8. Review the converter as a skeptical senior engineer. Where is it most likely to produce SQL that is wrong but looks right? Think about join types, lookup semantics where several rows match, aggregation with no group-by ports, NULL behaviour in expressions, data type casting, and sorter or router behaviour. Add failing or xfail tests that document these cases.
9.9. README

Draft README.md with these sections: How to run, Assumptions and not handled, Where output is likely wrong, Where the agent got things wrong (leave this for me to fill in), Prompts used (leave this for me to paste), and Process outline. Base it on what we actually built and the docs/ files. Keep it short and factual.
Improve the step promps after going though a review of the requirements on the page I supplied. Note down any inconsistencies with what i have give you as step instructions, Add any if you deem necessary. DOnt make code for right now. Just engage in planning the work process
```

### Prompt 2
```
Also in teh execution plan mark down when a step is down also remember that there is a max 4 hour investement into the project so not everything has to be implemented add a priority into the projecft as well.
```

### Prompt 3
```
Dont set a max time limit on a step but during the XML understanding phase also put in what is needed and prioritize the most important. Treat the entire thing as a chain of steps to do also. In the original( create a .MD file of the original project task so you can use it as a reference) tassk requirement it is stated taht not everything has to be implemented only the most important and accuracy is needed
```

### Prompt 4
```
<pasted the original assignment text — see ASSIGNMENT.md §A>
Orignal assignment  text.
```

### Prompt 5
```
Read Assingment.MD check if something is missing in Execution plan.MD. Create a linter if possible which can find general SQL dbt issues which can happen with the conversion.
```

### Prompt 6
```
Add as linting rules best practises for the dbt models as well.
```

### Prompt 7 (sent after interrupting the previous request)
```
Add as linting rules best practises for the dbt models as well. Revert teh changet to the referrence project. I dont want you to do any changes to the reference projects themselves/
```

## Session 2: execution

### Prompt 8
```
Read ASSIGNMENT.md and EXECUTION_PLAN.md, then execute Step 1
```

### Prompt 9
```
 There is a repo clonned in So double check you are wrong on that, Again time is imagine this how long would a normal development process would take dont use the system clock.  Keep any paswords, secrets out of docs.  For step 2 i think i have to use the newer Jaffle Shop for staging and to fill in the tables while the reference project creates dbt models with CSV so its just an example project that basicly i have to achieve a simillar solution. Please verify the seeds and the dbt models of the reference project if they are correct. Simillar result should be achieved here as well.
```

### Prompt 10
```
I would still reduce the time for the steps by about 50% since i would like to get through all of them in terms of completing some implementation and verifying it. Procceed to
```

### Prompt 11
```
Am i wrong but shouldnt it just make dbt models based on Build a converter, in any language you choose, that reads a PowerCenter mapping XML and produces an equivalent dbt model. My question is data inside required part of the task?
```

### Prompt 12
```
so using https://github.com/dbt-labs/jaffle-shop is not required to run the project only to test out the if the xml converter works properly and gets all the fields correct?
Tell me which swaps you ahve to do for 1.,2. Repeat shared steps, 3. Give me a list of the enriched tables and i can see if it is required. 4. Yes, 5. Yes.
```

### Prompt 13
```
1. Why are subtotal and subtotal_cents flipped??? same goes for the rest?
2.A option
3. Not sure if we need the enriched tables do they provide needed information for the main tables?
```

### Prompt 14
```
1. So if i undestand correctly subtotal_cents in the final wil be equal to subtotal/100, and subtotal should also be in its own data column. ANd the xml column which is subtotla_cents shouldnt be subtotal same goes for the rest.?
3. Give basic checks to the enriched tables, mark them converted but no reference to check againts
```

### Prompt 15
```
1. Follow te connectors and print/give a warning for each one. Make sure when a value goes into a target column with a different name to give that warning. Implement the type review warnings as well
[pasted spec] the value and the column are different kinds (text, number or date/time); the column has fewer decimal places than the value (scale is lost); text is longer than the column's length.
Don't warn on whole-number precision for double ports or for integer values going into narrower integer columns, because that creates noise and real overflows already fail the model. Never change the SQL because of these warnings. Use the same REVIEW format as the cross-wiring warning, naming the port, the target column and both types. Add tests on a small XML with different names, covering each rule plus a case that must not warn. Then run it on the sample and list the warnings. I expect PERISHABLE_SALES_FLAG and HIGH_VALUE_ORDERS to be flagged, so tell me if anything else is flagged or if either is missing.
```

### Prompt 16
```
Proceed to step 5
```

### Prompt 17
```
Continue to step 6? DO you have to do prepared statements for this sql models so that inputting sql in the converter  data a sql statement potentially destroying the conversions or doing more daamge?
```

### Prompt 18
```
Proceed to step 7
```

### Prompt 19
```
Proceed to step 8
```

### Prompt 20
```
Proceed to step 9
```

### Prompt 21
```
Run a security analysis as well on the converter if anything in that area can be missed.
```

### Prompt 22
```
Add how to run sections on differnt machines ( linux, windows) and different terminals. Add a python version as well.
```

### Prompt 23
```
Apply the converter fixes for general XML issues similar to mismatched column names, and dbt contracts, vars, require-dbt-version
```


## Process outline

I worked with the agent in steps. First I had it write a step by step plan from the assignment (`EXECUTION_PLAN.md`), with priorities, because not everything could be built in about four hours. The agent then carried out one step at a time and wrote its findings to `docs/`. It stopped for my approval at the design step and the README step, and I checked each step's output before moving on.

1. **Plan and linter.** Turned the assignment into a step plan and built a linter (36 rules) for common SQL and dbt mistakes in converted code.
2. **Understand the XML.** Listed all 98 transformations and found the traps: swapped money columns, the direction of Master Outer joins, and the cross-row counter. Then decided what to build first and what to leave out.
3. **Compare with Jaffle Shop.** Ran and checked both reference projects. Chose the newer Jaffle Shop as test data, and wrote down how each target would be checked before writing any code.
4. **Design.** Values follow the connectors in the XML, each target table becomes one dbt model, and every transformation type has written rules. Approved by me before coding.
5. **Parser and graph.** Read the XML into a typed model, built the dependency graph with checks for cycles and loose ends, and added REVIEW warnings for cross-wired columns and type loss.
6. **Expressions.** Translated Informatica expressions to DuckDB SQL. 150 of the 152 ports in the sample convert; the other two are flagged. Every expression test runs in DuckDB.
7. **SQL and dbt output.** Generated the SQL and the dbt project, added protection against injection, and made sure only models a problem actually affects are flagged. `dbt build` passes and the linter reports no errors.
8. **Validation.** 37 checks against the reference, all as expected.
9. **Risk review.** Reviewed the converter as a sceptical senior engineer: 15 ranked risks, pinned with tests or with expected failure tests where the converter is known to differ.
10. **README.** This file.

After that I asked for a dedicated security review, which found and fixed one injection and three other issues. A final robustness pass made the converter stop when one table is loaded twice, flag persistent variables and session overrides, and add dbt contracts, project vars and a required dbt version.

