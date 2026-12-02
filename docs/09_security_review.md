# 09 · Security review of the converter

**Threat model.** The converter may be given a malformed or hostile PowerCenter XML, from another team, a vendor or an old repository export. Its output is a dbt project that someone will run with `dbt build` against a real warehouse. An attacker could aim to:
- run SQL or Jinja when dbt compiles or runs the project;
- read local files;
- exhaust memory or CPU;
- leak secrets held in the XML;
- damage the local filesystem.

**Method.**
1. I listed every path by which XML text reaches an output (SQL, YAML, the report, the terminal, file names) or causes a side effect (deleting files, SQL run by the tools).
2. I attacked each weak path with a **working proof of concept** before fixing it.

The tests are in `tests/test_security.py` (S-numbers), plus the earlier guards in `tests/test_sqlgen.py`.

## Findings

| # | Finding | Severity | Status | Test |
|---|---|---|---|---|
| S1 | **Jinja/SQL injection through the model header.** The `--` header wrote the mapping name, target instance name and transformation list unsanitised. A name containing an encoded newline (`&#xA;`) ended the comment, and `{{ run_query('…') }}` on the next line would execute when dbt compiles the model. **Reproduced:** the proof of concept generated a model containing live Jinja. Step 6 guarded expressions, literals and descriptions, but missed this line. | **High** | **Fixed.** Every mapping and instance name is validated before anything is written, so conversion fails first. Every header, comment, report line and terminal message goes through `safe_text`: one line, control characters and ANSI escapes removed, Jinja delimiters broken up. | `test_s1_*`. Mutation-checked: removing the validation makes 3 tests fail. |
| S2 | **Memory and CPU exhaustion.** Inlining variable ports can grow exponentially: 20 chained `v_i = v_{i-1} + v_{i-1}` ports produced 5 MB of SQL, and 30 would need gigabytes. Deeply nested expressions crashed with `RecursionError`. Port lineage walked the same exponential path. | Medium | **Fixed.** Caps of 200,000 characters of SQL per port, 20,000 characters of expression text and 50 levels of nesting; hitting any cap gives an UNSUPPORTED flag. Lineage is memoised. | `test_s2_*` |
| S3 | **Non-ASCII input.** A Unicode digit (`٣`) was copied into the SQL, and other non-ASCII characters crashed the tokenizer with `AttributeError`. | Low | **Fixed.** The tokenizer accepts ASCII only; anything else is UNSUPPORTED. | `test_s3_unicode_is_rejected` |
| S4 | **XML attacks:** "billion laughs" entity expansion, and external entities (XXE). | — | **Not vulnerable.** expat 2.8.5 refuses the amplification, and ElementTree never resolves external entities or fetches the DTD. Both are pinned by tests so a parser change is noticed. | `test_s4_*` |
| S5 | **Secrets in the XML.** The sample's workflow Command task contains a database password. | — | **Not vulnerable.** The converter never reads sessions, workflows or tasks. The test confirms that no command, connection or pre/post-SQL `VALUE` from those sections appears anywhere in the output; it counts matches and never prints the values. The secret **is** still in the committed sample XML itself (the upstream demo file). | `test_s5_*` |
| S6 | **A test tool could delete any folder.** `tools/build_with_data.py` ran `rmtree` on its work-folder argument unconditionally, so a typo such as `.` would wipe that folder. It also put values from `_sources.yml` straight into SQL. | Medium (local) | **Fixed.** It only deletes folders that carry its own marker file, and names and types read from the YAML must match what the converter writes. `scripts/validate.py` now quotes the `ATTACH` path. | `test_s6_*` |

## Already in place before this review

These came from Step 6 and are still tested:
- names checked against a whitelist and quoted when needed;
- expressions parsed and rebuilt, never copied;
- string literals escaped, and literals containing Jinja refused;
- descriptions flattened to one line;
- raw SQL properties (`Sql Query`, `Source Filter`, `User Defined Join`, `Pre/Post SQL`) never copied, only flagged;
- parameter defaults matched against strict patterns;
- the converter only deletes an output folder it created itself;
- YAML written with `safe_dump`.

## Remaining risks (not fixed, by design or out of scope)

- **Running the output runs code.** `dbt build` executes whatever is in the project folder. The converter writes no macros, hooks or `run_query` calls, but anyone who edits the folder afterwards can add them. Review generated projects as you would code, and run dbt with an account that can only create the models' tables.
- **Very large XML files** are read fully into memory by ElementTree, with no size limit. That's acceptable for exports of a few MB.
- **The sample XML contains a plaintext database credential.** It's the upstream demo file and is already committed. If the repository is public, note where the file comes from, or replace the value in the command task.
- **Semantic errors aren't a security property.** A valid but wrong mapping produces valid but wrong SQL. The REVIEW and UNSUPPORTED warnings are the mitigation (see `08_risk_review.md`).
