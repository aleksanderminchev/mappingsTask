# 00 · Learning notes: PowerCenter semantics that affect conversion

How I got up to speed (R7):
- I read the XML directly, using throwaway scripts in the scratchpad that dump transformations, ports, connectors and sessions.
- I checked every behaviour the conversion depends on against Informatica documentation.

`docs.informatica.com` returns **HTTP 403** to automated fetches, so the official pages could not be read directly. The claims below were confirmed through web search results that quote those pages; the cited URL is the page each search result points to. Claims marked **UNVERIFIED** are working assumptions, recorded in `assumptions.md` and covered by tests in Step 8.

## Transformations

**Source Qualifier.** This represents the rows read from a source. In this XML every Source Qualifier has no SQL override, no source filter, `Select Distinct = NO` and 0 sorted ports. So each one is a plain `select <connected ports> from source`.

**Expression.** Works row by row.
- Ports are evaluated in this order: **input ports, then variable ports (in display order, top to bottom), then output ports.** Variable ports can reference input ports and *earlier* variable ports. ([port order](https://docs.informatica.com/data-integration/powercenter/10-5/transformation-guide/working-with-transformations/local-variables/guidelines-for-configuring-variable-ports/port-order.html))
- **Variable ports keep their value across rows.** That's how "previous row" logic and counters are built. Numeric variables start at 0. ([local variables](https://onlinehelp.informatica.com/bdm/1021/en/cc-develop-transf-guide/Local_Variables.html))
- **Surprise:** a `v_PREV_X = X` port placed *above* the port that compares `v_PREV_X = X` has already been overwritten by the time the comparison runs. The comparison is then always TRUE, except when there are NULLs. This XML has exactly that ordering, twice (see `01_xml_inventory.md`).

**Joiner.**
- One input is **master** and the other is **detail**. In the XML, master ports carry `PORTTYPE="…/MASTER"`.
- **Normal** = inner join.
- **Master Outer = keep ALL detail rows** plus the matching master rows; unmatched master rows are discarded. In SQL that is `detail LEFT JOIN master`. ([Informatica DQ 10.5, master outer join](https://docs.informatica.com/data-quality-and-governance/informatica-data-quality/10-5/developer-transformation-guide/joiner-transformation/join-types/master-outer-join.html); [Join Types example: equivalent to a right outer join with detail preserved](https://onlinehelp.informatica.com/bdm/1021/en/cc-develop-transf-guide/Join_Types.html))
- **Surprise:** the name sounds like "keep the master". It does the opposite.
- **NULL keys never match**, which is the same as SQL `=`. ([defining a join condition](https://docs.informatica.com/data-integration/powercenter/10-5/transformation-guide/joiner-transformation/defining-a-join-condition.html))
- By default, the first source added becomes the detail ([join condition 10.5.1](https://docs.informatica.com/data-integration/powercenter/10-5-1/transformation-guide/joiner-transformation/defining-a-join-condition.html)). Always read the `MASTER` flags; never infer the sides from port order.

**Aggregator.**
- Group-by ports define the groups.
- A port that is neither grouped nor aggregated returns the **last row** of the group.
- With no group-by ports, all input rows form one group. ([components of the aggregator](https://docs.informatica.com/data-integration/powercenter/10-5/transformation-guide/aggregator-transformation/components-of-the-aggregator-transformation.html))
- In this XML all 9 Aggregators have group-by ports, and none sends a non-aggregated port downstream, so last-row semantics **never apply here**.
- NULL handling in `SUM`/`COUNT`/`MIN`/`MAX` (NULLs ignored) is **UNVERIFIED**. It is assumed to match SQL.

**Sorter.**
- Orders rows. With `Distinct = YES` it also removes duplicates; that is `NO` in all 15 Sorters here.
- `Case Sensitive` and `Null Treated Low` change the order.
- The order only matters when something downstream depends on row order. Here that is the two Expressions with variable ports that carry values across rows. Everywhere else a Sorter is a no-op in SQL.

**Router.**
- Each output group has a condition, and a row goes to **every** group whose condition is TRUE.
- The DEFAULT group gets rows that matched no group, including rows where a condition is NULL. **UNVERIFIED** (the official page could not be reached); this is the widely documented behaviour.
- Both Routers here have an **unconnected DEFAULT group**, so those rows are dropped.

**Filter.** Keeps rows where the condition is TRUE. A NULL condition drops the row, which is the same as SQL `WHERE`. **UNVERIFIED**.

**Union** (a Custom transformation, `TEMPLATENAME="Union Transformation"`). Merges input groups and keeps **all rows, duplicates included**, so it is `UNION ALL`. Ports are matched by position within each group (see the `OUTPUTGROUP` and `GROUP` attributes). **UNVERIFIED**; this is standard documented behaviour.

## Transformation language (functions used in this XML)

| Function | PowerCenter behaviour (verification status) | DuckDB note |
|---|---|---|
| `IIF(c, a, b)` | Returns `b` when `c` is FALSE **or NULL** (UNVERIFIED) | `CASE WHEN c THEN a ELSE b END` behaves the same way |
| `ISNULL(x)` | TRUE if x is NULL | `x IS NULL` |
| `TRUNC(date)` | Truncates a date to the day by default (UNVERIFIED) | `date_trunc('day', x)`, **not** `trunc()` |
| `TO_CHAR(date, fmt)` / `TO_DATE(str, fmt)` | Oracle-style format masks; `YY` = 2-digit year. How the century is chosen is **UNVERIFIED** (assumed to be the current century) | `strftime`/`strptime` with `%d-%m-%y`. DuckDB maps `%y` 00–68 to 2000–2068 |
| `DATE_DIFF(d1, d2, 'DD')` | Days from d2 to d1, i.e. positive when d1 is later (UNVERIFIED sign) | `date_diff('day', d2, d1)`: the argument order is reversed |
| `UPPER`/`LTRIM`/`RTRIM` | Same as SQL | Same |
| `$$RUN_DATE` | Mapping parameter. Default in the XML is `12/31/2025 00:00:00`. The session points to a parameter file that was not provided | Becomes a dbt `var('run_date', '2025-12-31')` |
| `/` | With **high precision OFF** (all 3 sessions), decimals are processed as double | DuckDB `/` returns double |

## Session settings that matter
- `Enable high precision = NO` in all sessions. Decimal port precision and scale are effectively not enforced mid-pipeline; values are cast when they are written to the target columns.
- Targets: `Insert`, **Truncate = NO**, Bulk load. So the real job appends. dbt models are full rebuilds (truncate and insert). ASSUMPTION: each run starts from empty targets.
- The workflow order is Start → STAGING → CORE → ENRICHED → a command task that runs an external `sqlplus` script creating report views. That script is not in the XML, so it is out of scope. It also contains an embedded database password, which is deliberately not reproduced here.

## Handoff
Step 3's semantic rules build on the confirmed items above: Master Outer, NULL join keys, variable-port order and persistence, Aggregator groups. The UNVERIFIED items go to `assumptions.md` and get xfail or edge tests in Step 8.
