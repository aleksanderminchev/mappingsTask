# 08 · Risk review: where the output is most likely wrong but looks right

Ranked by likelihood × impact for **other mappings** this converter might be given (the sample's results are in `07_validation_results.md`). Tests: `tests/test_known_risks.py` (passing = pinned PowerCenter behaviour, strict xfail = known divergence), plus the tests named.

| # | Risk | Likelihood × impact | Status | Test |
|---|---|---|---|---|
| R1 | **Cross-row variable ports** (a variable that reads its previous value: running counters, "previous row" comparisons). Needs row order from an upstream Sorter. | High × high (common in PowerCenter) | **Flagged**: column = NULL + UNSUPPORTED. "Set before compare" patterns that only *look* cross-row are inlined faithfully (F3, e.g. `IS_FIRST_CUSTOMER` = 0) | `test_r1_cross_row_counter_is_translated` (xfail); `test_expressions.py::test_previous_value_pattern_compares_the_row_with_itself` |
| R2 | **Port datatypes not enforced mid-pipeline.** PowerCenter converts each expression result to the port type (integer ports, and decimals when high precision is ON). The converter only casts at the target. The sample runs with high precision OFF and its integer ports receive whole numbers, so it is unaffected; another mapping may not be. | Medium × high (silent numeric drift) | **Not handled** (A11, C21) | `test_r2_integer_port_type_is_enforced` (xfail) |
| R3 | **Join grain.** A non-unique key on either side multiplies rows. PowerCenter does the same, so the SQL is faithful, but Master Outer joins used as "lookups" on a non-unique key silently fan out. No Lookup transformation exists in the sample; the policy if one appears: flagged as unsupported type (R11), since its multiple-match policy (first/last/any/error) has no direct SQL equivalent. | Medium × high | Faithful; not detected | `test_r3_duplicate_master_key_duplicates_rows_like_powercenter` |
| R4 | **Join direction and NULL keys.** Master Outer = keep all **detail** rows; easy to invert. NULL keys never match. | Medium × high | Correct; validated (483 dropped orders) and pinned | `test_r4_null_join_key_never_matches`; `test_sqlgen.py::test_tiny_mapping_end_to_end` (inner-join mutation caught) |
| R5 | **Aggregator without group-by / non-aggregated ports.** PowerCenter returns the last row's value and no row on empty input. | Low in sample (none), medium elsewhere × medium | **Flagged** (the SQL still runs: 1 row, NULL column) | `test_r5_*` (1 pass, 2 xfail) |
| R6 | **Rounding when writing to the target.** Casting to `DECIMAL(p,s)` rounds half away from zero like Oracle, but doubles such as 0.285 are really 0.28499… and become 0.28. Oracle's result for the same double is unverified. Affects `TAX_PAID_CENTS` (61,296 rows lose decimals, faithful to the XML). | Medium × low | Faithful as far as verified | `test_r6_double_to_decimal_rounding_in_duckdb` |
| R7 | **Faithful but surprising logic.** The converter follows connectors, so XML wiring errors (swapped money columns, cents compared with 50, a 3-way rotation) are reproduced exactly. Output looks plausible and is "wrong" for the business. | Certain in sample × high | **REVIEW warnings** printed and written to each model header (21 on the sample) | `test_review.py` |
| R8 | **2-digit years.** `TO_DATE(…,'YY')` with years 69–99: DuckDB gives 19xx, PowerCenter 20xx. | Low (sample 2016–2026) × high | Known divergence (A8) | `test_expressions.py::test_to_date_two_digit_year_75` (xfail) |
| R9 | **Router.** A row goes to every group whose condition is TRUE; NULL conditions go to DEFAULT only; an unconnected DEFAULT drops rows. | Low × medium | Correct; pinned | `test_r9_row_matching_two_groups_goes_to_both`; `test_sqlgen.py::test_unconnected_default_group_drops_rows` |
| R10 | **Properties the SQL ignores**: case-insensitive join comparison, case-insensitive Sorter Distinct, Transformation Scope other than All Input/Row, Sorter order (dropped: SQL tables are unordered). | Low in sample (all joins case-sensitive) × medium | **Flagged** (added in this step); order only matters for R1, which is flagged | `test_r10_case_insensitive_join_is_flagged` |
| R11 | **Unsupported transformation types** (Lookup, Normalizer, Update Strategy, Sequence, …). | Medium × high | Model becomes a **stub with no rows** and an UNSUPPORTED header, never plausible-looking rows | `test_r11_unknown_transformation_type_gives_flagged_stub` |
| R12 | **Union port matching by position** (input group port i → output port i, XML order). Wrong if an export ever lists ports out of designer order. | Low × high | Not detected | `test_sqlgen.py::test_tiny_mapping_end_to_end` (3 groups) |
| R13 | **Flag suppression by lineage.** A port-level flag is dropped when lineage says the value cannot reach the target. A lineage bug would hide a real flag. Made conservative (conditions and group-by keys count; unparsable expressions depend on everything). | Low × high | Mitigated | `test_sqlgen.py::test_sample_flags_only_the_cross_row_counter` |
| R14 | **Validation is partly circular.** The "≈" checks encode my reading of the XML; they prove consistency with that reading, not with a real PowerCenter run. ENRICHED columns (margins, shares, RFM) are checked by invariants only. | — | Stated in `07_validation_results.md` | — |
| R15 | **Division by zero.** DuckDB returns NULL; PowerCenter's behaviour is unverified. Every division in the sample is guarded except `/100`. | Low × medium | Unverified (A19) | — |

## Not risks after review
- `COUNT(*)` vs `COUNT(col)`, `IIF` with NULL conditions, `||` with NULLs, `DATE_DIFF` sign and fractions, `TRUNC` on dates vs numbers: implemented and tested in `test_expressions.py`.
- Filter with a NULL condition drops the row (same as SQL `WHERE`).
- Session load type (append vs truncate): targets are rebuilt as dbt tables (A12); the XML's pre-SQL truncates them anyway.
- Encoding: the XML declares Windows-1252 and is parsed as such.

## Handoff to Step 9
README "Where the converter is most likely to produce wrong output": R1, R2, R3, R7, R6, R8, R14 (in that order).

## Added after Step 9
| # | Risk | Status | Test |
|---|---|---|---|
| R16 | **A table loaded by several target instances or mappings** was silently written as one model over another (reproduced in a temp folder). | **Fixed**: conversion stops before writing anything. | `test_sqlgen.py::test_same_target_loaded_twice_fails_before_writing` |
| R17 | **Persistent mapping variables** (`ISPARAM=NO`) were treated like parameters: incremental logic would silently become a full reload. | **Fixed**: flagged where used. | `test_persistent_mapping_variable_is_flagged_parameter_is_a_var` |
| R18 | **Instance- and session-level overrides** (pre/post SQL, SQL override, source filter, table/owner names) were never read. | **Fixed**: flagged (never applied); a self-truncate pre-SQL is accepted. None other is set in the sample. | `test_target_pre_sql`, `test_session_override_is_flagged` |
| R19 | **The run date comes from a parameter file not in the XML** (ENRICHED session). Recency/RFM use the XML default. | Documented; override with `--vars` | — |
| R20 | **Bad-row handling differs**: the sessions never stop on errors (reject file, bulk load, no rollback); dbt fails the whole model on an overflow, and DuckDB `VARCHAR` has no length, so over-long text passes where Oracle would reject the row. | Documented; REVIEW `text-length` warns on declared types only | — |
