# 01 · Function and operator inventory

Taken from every Expression/Aggregator port expression, Filter condition, Router group condition and Joiner condition, in all 3 mappings: 136 non-trivial expressions. This is the complete list. Step 5 implements **these and nothing else**. Anything else is UNSUPPORTED.

## Functions

| Function | Count | Used in | Priority | Translation notes |
|---|---|---|---|---|
| `IIF(c,a,b)` | 65 | every mapping (nested up to 4 levels deep) | P0 | `CASE WHEN c THEN a ELSE b END`; a NULL `c` takes the else branch |
| `ISNULL(x)` | 34 | CORE, ENRICHED (incl. FIL_LOCS) | P0 | `(x IS NULL)` |
| `SUM(x)` | 29 | 9 Aggregators, incl. `SUM(IIF(...))` | P0 | `SUM` (an aggregate around an expression) |
| `MAX(x)` | 7 | Aggregators | P0 | `MAX` |
| `COUNT(x)` / `COUNT(*)` | 6 | Aggregators (`COUNT(*)` once: CORE.AGG_ITEMS_BY_ORDER) | P0 | keep `COUNT(col)` and `COUNT(*)` distinct |
| `MIN(x)` | 2 | AGG_ORDERS_BY_CUSTOMER, AGGTRANS | P0 | `MIN` |
| `UPPER`, `LTRIM`, `RTRIM` (1 arg) | 2 each | STAGING.EXP_PRODUCTS | P0 | the same names in DuckDB |
| `TRUNC(date)` | 5 | STAGING.EXP_LOCATIONS, ENRICHED.EXP_RECENCY1/2 | P0 (staging) / P1 (recency) | `date_trunc('day', x)`. Must **not** become numeric `trunc()` |
| `TO_CHAR(date,'DD-MM-YY')` | 1 | STAGING.EXP_ORDERS | P0 | `strftime(x, '%d-%m-%y')`, converting the format mask |
| `TO_DATE(str,'DD-MM-YY')` | 1 | STAGING.EXP_ORDERS | P0 | `strptime(s, '%d-%m-%y')`, converting the mask; the 2-digit year is an assumption |
| `DATE_DIFF(d1,d2,'DD')` | 2 | ENRICHED.EXP_RECENCY1/2 | P1 | `date_diff('day', d2, d1)`: the arguments are **reversed** |
| `$$RUN_DATE` (mapping parameter) | 2 | ENRICHED.EXP_RECENCY1/2 | P1 | `cast('{{ var("run_date", "2025-12-31") }}' as timestamp)`; the default comes from the XML `MAPPINGVARIABLE` |

**Not present** (so not needed): `DECODE`, `||`/`CONCAT`, `SUBSTR`, `INSTR`, `ADD_TO_DATE`, `ROUND`, `TO_INTEGER`, `TO_DECIMAL`, `LOOKUP`/`:LKP`, `ERROR()` in expressions (it only appears as an output-port **default value**), `AVG`, `FIRST`, `LAST`.

## Operators

| Operator | Count | Notes |
|---|---|---|
| `=` | 44 | NULL = anything → NULL; inside IIF that takes the else branch. Same in SQL |
| `/` | 18 | division of doubles/decimals (high precision off). DuckDB `/` returns double. **Every division is guarded** with `IIF(x=0,0,…)` except the `/100` conversions |
| `>=`, `>`, `<=`, `<` | 10, 2, 2, 1 | numeric comparisons |
| `*`, `+`, `-` | 5, 5, 2 | arithmetic |
| `AND`, `OR`, `NOT` | 5, 1, 1 | the same in SQL (three-valued logic) |

Literals: string literals in single quotes (`'JAFFLE'`, `'HIGH'`, `'Unknown'`, …), and integer and decimal literals (`100`, `0.15`, `9999`). There are line breaks (`\r\n`) inside expressions, so the tokenizer must treat them as whitespace.

## Port references
- Expressions reference input ports, earlier variable ports, and (for variable ports carrying values across rows, F3) **their own previous value** (`v_ORDER_SEQUENCE + 1`).
- Join conditions are always `a = b` equalities on a single key.
