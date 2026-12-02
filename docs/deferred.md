# Deferred / not handled (P2), with reasons

From `01_priorities.md` §A. Each item becomes an UNSUPPORTED marker and warning if the converter encounters it.

- **C21 · Port precision/scale enforced mid-pipeline** (e.g. `decimal(10,0)` on a money sum). Why: with high precision OFF it is probably not enforced (A11). Implementing it means modelling PowerCenter's internal type system. Risk documented.
- **C22 · Output-port default values / `ERROR()` row rejection.** Why: these only apply on calculation errors, and row-level rejection doesn't fit a single SELECT.
- **C23 · Aggregator without group-by / last-row ports.** Why: not present in this XML. The converter flags it instead of guessing.
- **C24 · Lookup, Update Strategy, Sequence Generator, Normalizer, SQL overrides, mapplets.** Why: not present in this XML. A model that needs one becomes a flagged stub with no rows; SQL overrides are never copied and are flagged. (Sorter Distinct and a connected Router DEFAULT turned out to be cheap and are implemented and tested.)
- **C25 · Session semantics** (append vs truncate, load order, pre/post SQL, the command task). Why: dbt rebuilds tables. The command task runs an external script that is not in the XML.
- **C17 · Cross-row variable ports** (running counter `CUSTOMER_ORDER_NUMBER`). Why: P1 stretch, out of time; needs a window function over the upstream Sorter keys. Flagged, column NULL.
- **Intermediate models** for the shared ENRICHED pipeline (design option B). Why: option A chosen for simplicity; the next improvement.
