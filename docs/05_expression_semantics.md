# 05 · Expression semantics (Informatica → DuckDB)

Code: `converter/expressions.py`. Tests: `tests/test_expressions.py` (every case runs in DuckDB).
On the sample, **150 of 152 expression ports translate**. The 2 flagged ports are the cross-row counters `EXP_CUSTOMER_ORDER_NUM.CUSTOMER_ORDER_NUMBER` in CORE and ENRICHED (C17, P1). All Filter, Router and Joiner conditions translate.

## How it works
1. **Tokenizer:** numbers, `'strings'` (`''` = a quote), identifiers, `$$PARAMS`, operators, `--`/`//` comments; `\r\n` is whitespace. Anything else (e.g. `:LKP.`) → `Unsupported`.
2. **Parser:** recursive descent with Informatica precedence: `OR < AND < NOT < = <> != ^= < relational < || < + - < * / % < unary`. Output: a small AST (`Num Str Null Bool Ref Param Star Call Unary Binary`).
3. **Translator:** AST → SQL, with a tiny type inference (`bool/number/text/date`) used where the translation depends on the type. Every binary operation is parenthesised.
4. **Ports of one transformation** (`translate_ports`): variables are evaluated in display order and **inlined** into later expressions; outputs are evaluated after all variables. A variable that reads itself or a later variable reads the *previous row* → `Unsupported` (cross-row, C17).

## Functions and operators

| Informatica | DuckDB | Known differences / decisions | Status |
|---|---|---|---|
| `IIF(c,a,b)` | `CASE WHEN c THEN a ELSE b END` | NULL `c` → else (A7) | ✅ tested with NULL |
| `IIF(c,a)` | else = `0` (number), `''` (text), `NULL` (date) | Informatica's per-type default false value | ✅ |
| booleans | comparisons stay boolean in conditions; as values they become `CAST(… AS INTEGER)` (TRUE=1) | a number used as a condition becomes `(x <> 0)`; text as a condition → unsupported | ✅ |
| `ISNULL(x)` | `(x IS NULL)` | | ✅ |
| `NOT`, `AND`, `OR` | same | three-valued logic, same as Informatica | ✅ |
| `= <> != ^= < <= > >=` | same (`!=`, `^=` → `<>`) | NULL compared → NULL | ✅ |
| `+ - * / %` | same | DuckDB `/` is true division (`1250/100 = 12.5`), matching high-precision-off doubles. Division by zero: DuckDB returns NULL, Informatica's behaviour unverified; every division in the sample is guarded | ✅ |
| `a \|\| b` | `CASE WHEN a IS NULL AND b IS NULL THEN NULL ELSE concat(a,b) END` | NULL acts as `''` unless both are NULL. Not in the sample | ✅ |
| `UPPER LOWER LTRIM RTRIM` (1 arg) | same | | ✅ |
| `SUM MAX MIN COUNT AVG` | same; `COUNT(*)` kept distinct from `COUNT(col)` | only allowed inside an Aggregator | ✅ |
| `TRUNC(date[, fmt])` | `date_trunc('day'\|'month'\|'year'\|…, x)` | dispatch on the argument type; **never** numeric `trunc` for dates | ✅ |
| `TRUNC(number)` | `trunc(x)` | 2-arg numeric → unsupported | ✅ |
| `TO_CHAR(date, mask)` | `strftime(CAST(x AS TIMESTAMP), mask')` | mask converted token by token (`YYYY YY RR MM DD HH24 HH12 HH MI SS MON MONTH DY DAY AM PM`); unknown letters → unsupported | ✅ |
| `TO_DATE(str, mask)` | `strptime(s, mask')` | **`YY` for years 69–99: DuckDB gives 19xx, Informatica 20xx** (A8, strict xfail test). Sample dates are 2016–2026, so unaffected | ⚠ |
| `DATE_DIFF(d1,d2,'DD'\|'HH'\|'MI'\|'SS')` | `date_diff('millisecond', d2, d1) / <ms per unit>.0` | **d1 − d2** (positive when d1 is later) and **fractional** like Informatica; DuckDB's `date_diff('day')` would count boundaries instead. `MM`/`YY` units → unsupported | ✅ |
| `$$PARAM` | `CAST('{{ var("param", "<XML default>") }}' AS <type>)` | the XML default (`12/31/2025 00:00:00`) becomes ISO | ✅ |
| `DECODE`, `ROUND`, `SUBSTR`, `INSTR`, `ADD_TO_DATE`, `TO_INTEGER`, `LOOKUP`, … | — | not in the sample → `Unsupported` (tested) | ⛔ flagged |
| self-referencing variable | — | cross-row state (C17) → `Unsupported`; Step 6 may add the window-function pattern | ⛔ flagged |

## Notable results on the sample
- `EXP_MARK_FIRST_CUSTOMER.IS_FIRST_CUSTOMER` inlines to `IIF(LOCATION_ID = LOCATION_ID AND … , 0, 1)`: **0** for every row with non-NULL keys, 1 otherwise (F3, faithful).
- `EXP_ORDERS.ORDERED_AT_DAY` = `strptime(strftime(ordered_at, '%d-%m-%y'), '%d-%m-%y')`: the date without its time.
- `EXP_RECENCY1/2`: `DATE_DIFF(TRUNC($$RUN_DATE), TRUNC(LAST_ORDERED_AT), 'DD')` → whole days, positive.

## Not done here (by design)
- Port datatype is not enforced on expression results (high precision off, A11/C21). Rounding happens at the target cast.
- Output-port default values (`ERROR(...)`) are ignored (A15/C22).
