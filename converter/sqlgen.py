"""One dbt model (SQL text) per target instance.

Every transformation instance upstream of the target becomes one CTE, in
topological order. A CTE's columns are the instance's output port names.
An input port's value is found by following its CONNECTOR back to the
(instance, port) that feeds it: names are never matched across instances.

Semantics per type: docs/03_design.md §4. Anything not handled becomes a NULL
column or a stub model with an UNSUPPORTED marker, never a silent guess.
Raw SQL from the XML (SQL overrides, source filters, pre/post SQL) is never
copied into the output.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from . import graph
from .expressions import (Translator, Unsupported, parameter_sql, parse_expression,
                          translate_ports)
from .model import Field, Instance, Mapping, Table
from .safety import check_name, ident, safe_text

SUPPORTED = {"Source Qualifier", "Expression", "Filter", "Sorter", "Aggregator",
             "Joiner", "Router", "Union"}
_RAW_SQL_ATTRIBUTES = ("Sql Query", "Source Filter", "User Defined Join", "Pre SQL", "Post SQL")
_JOIN_SQL = {"Normal Join": "inner join", "Master Outer Join": "left join",
             "Detail Outer Join": "right join", "Full Outer Join": "full outer join"}


class ConversionError(Exception):
    """The mapping cannot be converted at all (fails loudly)."""


# ───────────────────────────── types ─────────────────────────────

def duck_type(f: Field) -> str:
    """Oracle (sources/targets) and Informatica (ports) datatypes → DuckDB."""
    d = f.datatype.lower()
    if d in ("varchar2", "varchar", "nvarchar2", "char", "nchar", "string", "nstring", "text", "clob"):
        return "VARCHAR"
    if d in ("date", "timestamp", "date/time") or d.startswith("timestamp"):
        return "TIMESTAMP"
    if d in ("integer", "small integer"):
        return "INTEGER"
    if d == "bigint":
        return "BIGINT"
    if d in ("double", "real", "float"):
        return "DOUBLE"
    if d in ("number", "number(p,s)", "decimal", "numeric"):
        if 0 < f.precision <= 38:
            return f"DECIMAL({f.precision},{min(f.scale, f.precision)})"
        return "DOUBLE"
    raise ConversionError(f"unknown datatype {f.datatype!r} on {f.name}")


# ───────────────────────────── result ─────────────────────────────

@dataclass
class Flag:
    instance: str
    port: str | None
    reason: str

    def __str__(self) -> str:
        where = f"{self.instance}.{self.port}" if self.port else self.instance
        return f"UNSUPPORTED {where}: {safe_text(self.reason)}"


@dataclass
class Model:
    name: str
    mapping: str
    target: str                 # target instance name in the mapping
    layer: str
    sql: str
    flags: list[Flag] = field(default_factory=list)
    transformations: list[str] = field(default_factory=list)
    stub: bool = False
    table: str = ""             # target table (definition) name


# ───────────────────────────── builder ─────────────────────────────

class ModelBuilder:
    def __init__(self, mapping: Mapping, target: Instance, relation: Callable[[Instance], str]):
        self.m = mapping
        self.target = target
        self.relation = relation           # Source Definition instance → "{{ source(..) }}"/"{{ ref(..) }}"
        self.ctes: list[tuple[str, str]] = []
        self.out: dict[tuple[str, str], tuple[str, str]] = {}   # (instance, port) → (cte, column)
        self.flags: list[Flag] = []
        # A parameter whose default cannot be used is left out, so every port that
        # reads it is flagged UNSUPPORTED ("mapping parameter … has no value").
        self.params = {k: sql for k, v in mapping.parameters.items()
                       if v.porttype != "VARIABLE" and (sql := _param(v))}
        # Persistent mapping variables carry state between runs (e.g. the last loaded
        # timestamp for incremental loads). Using their default would silently reload
        # everything, so every port that reads one is flagged instead.
        self.param_errors = {k: f"mapping variable {k} is persistent state between runs (ISPARAM=NO); "
                                "incremental logic is not converted (a dbt incremental model would be needed)"
                             for k, v in mapping.parameters.items() if v.porttype == "VARIABLE"}
        self.param_types = {k: v.datatype for k, v in mapping.parameters.items()}

    # --- lineage helpers ---
    def feeder(self, inst: str, port: str) -> tuple[str, str] | None:
        """(cte, column) holding the value of input port inst.port, or None if unconnected."""
        for c in self.m.connectors:
            if c.to_instance == inst and c.to_field == port:
                loc = self.out.get((c.from_instance, c.from_field))
                if loc is None:
                    raise ConversionError(f"{self.m.name}: {c.from_instance}.{c.from_field} is used "
                                          f"by {inst}.{port} before it is produced")
                return loc
        return None

    def single_upstream(self, inst: Instance, ports: list[Field]) -> str:
        ctes = {loc[0] for p in ports if (loc := self.feeder(inst.name, p.name))}
        if len(ctes) != 1:
            raise ConversionError(f"{self.m.name}: {inst.name} reads from {len(ctes)} pipelines "
                                  f"({', '.join(sorted(ctes)) or 'none'}); expected exactly one")
        return ctes.pop()

    def col(self, inst: Instance, port: str, qualifier: str = "") -> str:
        loc = self.feeder(inst.name, port)
        if loc is None:
            return "NULL"
        return f"{qualifier}{ident(loc[1])}"

    def emit(self, inst: Instance, cte: str, body: str, ports: list[str]) -> None:
        self.ctes.append((cte, body))
        for p in ports:
            self.out[(inst.name, p)] = (cte, p)

    def flag(self, inst: Instance, port: str | None, reason: str) -> None:
        self.flags.append(Flag(inst.name, port, reason))

    def check_overrides(self, inst: Instance) -> None:
        """Raw SQL or table overrides on the instance or in a session are never applied:
        flag them. A target's pre-SQL that only truncates that target is equivalent to
        dbt rebuilding the table, so it is accepted."""
        found = [(a, v, "instance") for a, v in inst.attributes.items() if a in _RAW_SQL_ATTRIBUTES and v.strip()]
        found += [(a, v, "session") for a, v in self.m.session_overrides.get(inst.name, [])]
        for attr, value, where in found:
            if inst.type == "TARGET" and attr == "Pre SQL" and _truncates(value, inst.transformation_name):
                continue
            self.flag(inst, None, f"{where} property '{attr}' is set; it is never copied or applied")

    def check_attributes(self, inst: Instance) -> None:
        """Flag properties that change results but that the SQL does not implement."""
        self.check_overrides(inst)
        a = inst.definition.attributes
        if a.get("Case Sensitive String Comparison", "YES").upper() == "NO":
            self.flag(inst, None, "case-insensitive join comparison is not implemented (SQL '=' is case-sensitive)")
        if (inst.kind == "Sorter" and a.get("Distinct", "NO").upper() == "YES"
                and a.get("Case Sensitive", "YES").upper() == "NO"):
            self.flag(inst, None, "case-insensitive Sorter Distinct is not implemented (SELECT DISTINCT is case-sensitive)")
        scope = a.get("Transformation Scope", "")
        if scope and scope not in ("All Input", "Row"):
            self.flag(inst, None, f"Transformation Scope '{scope}' is not implemented (treated as All Input)")

    # --- per type ---
    def source_qualifier(self, inst: Instance) -> None:
        attrs = inst.definition.attributes
        for a in _RAW_SQL_ATTRIBUTES:
            if attrs.get(a, "").strip():
                self.flag(inst, None, f"'{a}' is set in the XML; raw SQL is never copied, so this "
                                      "model reads the table without it")
        ports = [f for f in inst.fields if f.is_output]
        sources = {c.from_instance for c in self.m.connectors
                   if c.to_instance == inst.name and self.m.instances[c.from_instance].type == "SOURCE"}
        if len(sources) != 1:
            raise ConversionError(f"{self.m.name}: {inst.name} reads {len(sources)} sources "
                                  "(a Source Qualifier join is not supported)")
        src = self.m.instances[sources.pop()]
        cols = []
        for p in ports:
            c = next((c for c in self.m.connectors if c.to_instance == inst.name and c.to_field == p.name), None)
            if c is None:
                continue
            cols.append(f"{ident(c.from_field)} as {ident(p.name)}")
        distinct = "distinct " if attrs.get("Select Distinct", "NO").upper() == "YES" else ""
        body = f"select {distinct}\n        " + ",\n        ".join(cols) + f"\n    from {self.relation(src)}"
        self.emit(inst, ident(inst.name), body, [p.name for p in ports])

    def expression(self, inst: Instance) -> None:
        inputs = [f for f in inst.fields if f.is_input]
        up = self.single_upstream(inst, inputs)
        lookup = {f.name.upper(): f.name for f in inputs}
        ref = lambda name: self.col(inst, lookup.get(name.upper(), name))
        translated = translate_ports(inst.fields, ref=ref, params=self.params,
                                     param_types=self.param_types,
                                     allow_aggregates=inst.kind == "Aggregator",
                                     param_errors=self.param_errors)
        cols, ports = [], []
        if inst.kind == "Aggregator":
            group_by = [f for f in inst.fields if f.is_input and f.is_output and f.expression_type == "GROUPBY"]
            if not group_by:
                self.flag(inst, None, "Aggregator without group-by ports: PowerCenter returns no row "
                                      "for empty input, SQL returns one")
            downstream = {c.from_field for c in self.m.connectors if c.from_instance == inst.name}
            for f in inst.fields:
                if f.is_input and f.is_output and f.expression_type != "GROUPBY" and f.name in downstream:
                    self.flag(inst, f.name, "non-aggregated port that is not group-by: PowerCenter "
                                            "returns the last row's value (C23)")
                    cols.append(f"-- UNSUPPORTED: {safe_text(inst.name + '.' + f.name)} (last-row value)\n"
                                f"        cast(null as {duck_type(f)}) as {ident(f.name)}")
                    ports.append(f.name)
            gb_sql = [self.col(inst, f.name) for f in group_by]
            cols = [f"{s} as {ident(f.name)}" for s, f in zip(gb_sql, group_by)] + cols
            ports = [f.name for f in group_by] + ports
        else:
            gb_sql = []
            for f in inst.fields:
                if f.is_input and f.is_output:
                    cols.append(f"{self.col(inst, f.name)} as {ident(f.name)}")
                    ports.append(f.name)
        for f in inst.fields:
            p = translated.get(f.name)
            if p is None:
                continue
            if p.sql is None:
                self.flag(inst, f.name, p.reason)
                cols.append(f"-- UNSUPPORTED: {safe_text(inst.name + '.' + f.name + ': ' + p.reason)}\n"
                            f"        cast(null as {duck_type(f)}) as {ident(f.name)}")
            else:
                cols.append(f"{p.sql} as {ident(f.name)}")
            ports.append(f.name)
        body = "select\n        " + ",\n        ".join(cols) + f"\n    from {up}"
        if gb_sql:
            body += "\n    group by " + ", ".join(gb_sql)
        self.emit(inst, ident(inst.name), body, ports)

    def passthrough(self, inst: Instance, where: str = "", distinct: bool = False) -> None:
        ports = [f for f in inst.fields if f.is_input and f.is_output]
        up = self.single_upstream(inst, ports)
        cols = [f"{self.col(inst, f.name)} as {ident(f.name)}" for f in ports]
        body = ("select " + ("distinct " if distinct else "") + "\n        " + ",\n        ".join(cols)
                + f"\n    from {up}" + (f"\n    where {where}" if where else ""))
        self.emit(inst, ident(inst.name), body, [f.name for f in ports])

    def condition(self, inst: Instance, text: str, qualify: Callable[[str], str] | None = None) -> str:
        types = {f.name: f.datatype for f in inst.fields}
        lookup = {f.name.upper(): f.name for f in inst.fields}
        ref = qualify or (lambda name: self.col(inst, lookup.get(name.upper(), name)))
        t = Translator(ref=lambda n: ref(lookup.get(n.upper(), n)), types=types, params=self.params)
        t.param_types = {k.upper(): v for k, v in self.param_types.items()}
        t.param_errors = {k.upper(): v for k, v in self.param_errors.items()}
        return t.condition(parse_expression(text))

    def filter(self, inst: Instance) -> None:
        cond = inst.definition.attributes.get("Filter Condition", "").strip() or "TRUE"
        self.passthrough(inst, where=self.condition(inst, cond))

    def sorter(self, inst: Instance) -> None:
        # ORDER BY is dropped: SQL tables are unordered. Order only matters for
        # cross-row variable ports downstream, which are flagged where they occur.
        distinct = inst.definition.attributes.get("Distinct", "NO").upper() == "YES"
        self.passthrough(inst, distinct=distinct)

    def joiner(self, inst: Instance) -> None:
        a = inst.definition.attributes
        jtype = a.get("Join Type", "Normal Join")
        if jtype not in _JOIN_SQL:
            raise ConversionError(f"{self.m.name}: {inst.name} has join type {jtype!r}")
        master = [f for f in inst.fields if f.is_input and f.is_master]
        detail = [f for f in inst.fields if f.is_input and not f.is_master]
        m_cte, d_cte = self.single_upstream(inst, master), self.single_upstream(inst, detail)
        side = {f.name: "m." for f in master} | {f.name: "d." for f in detail}
        qualify = lambda name: self.col(inst, name, side.get(name, ""))
        on = self.condition(inst, a.get("Join Condition", ""), qualify)
        cols = [f"{qualify(f.name)} as {ident(f.name)}" for f in inst.fields if f.is_output]
        # Master Outer keeps every DETAIL row: detail LEFT JOIN master.
        body = ("select\n        " + ",\n        ".join(cols) +
                f"\n    from {d_cte} as d\n    {_JOIN_SQL[jtype]} {m_cte} as m\n        on {on}")
        self.emit(inst, ident(inst.name), body, [f.name for f in inst.fields if f.is_output])

    def router(self, inst: Instance) -> None:
        inputs = [f for f in inst.fields if f.group == "INPUT" or (f.is_input and not f.is_output)]
        up = self.single_upstream(inst, inputs)
        used = {c.from_field for c in self.m.connectors if c.from_instance == inst.name}
        groups = [g for g in inst.definition.groups if g.type.startswith("OUTPUT")]
        conds = {g.name: self.condition(inst, g.expression) for g in groups if g.type == "OUTPUT"}
        for g in groups:
            ports = [f for f in inst.fields if f.group == g.name]
            if not any(f.name in used for f in ports):
                continue                           # unconnected group: its rows go nowhere
            if g.type == "OUTPUT/DEFAULT":         # rows for which no group condition is TRUE
                where = " and ".join(f"not coalesce({c}, false)" for c in conds.values()) or "true"
            else:
                where = conds[g.name]
            cols = [f"{self.col(inst, f.ref_field)} as {ident(f.name)}" for f in ports]
            body = "select\n        " + ",\n        ".join(cols) + f"\n    from {up}\n    where {where}"
            self.emit(inst, ident(f"{inst.name}__{g.name}"), body, [f.name for f in ports])

    def union(self, inst: Instance) -> None:
        outputs = [f for f in inst.fields if f.group == "OUTPUT" or (f.is_output and not f.is_input)]
        selects = []
        for g in inst.definition.groups:
            if g.type != "INPUT":
                continue
            ports = [f for f in inst.fields if f.group == g.name]
            if len(ports) != len(outputs):
                raise ConversionError(f"{self.m.name}: {inst.name} group {g.name} has {len(ports)} ports, "
                                      f"output has {len(outputs)}")
            if not any(self.feeder(inst.name, p.name) for p in ports):
                continue
            up = self.single_upstream(inst, ports)
            cols = [f"{self.col(inst, p.name)} as {ident(o.name)}" for p, o in zip(ports, outputs)]
            selects.append("select\n        " + ",\n        ".join(cols) + f"\n    from {up}")
        if not selects:
            raise ConversionError(f"{self.m.name}: {inst.name} has no connected input group")
        self.emit(inst, ident(inst.name), "\n    union all\n    ".join(selects), [o.name for o in outputs])

    # --- the model ---
    def build(self) -> Model:
        needed = graph.upstream(self.m, self.target.name)
        order = [n for n in graph.topological_order(self.m) if n in needed]
        layer = "staging" if not any(self.m.instances[n].type == "SOURCE" and "ref(" in
                                     self.relation(self.m.instances[n]) for n in order) else "marts"
        kinds = [(n, self.m.instances[n].kind) for n in order if self.m.instances[n].type == "TRANSFORMATION"]
        model = Model(check_name(self.target.transformation_name).lower(), self.m.name,
                      self.target.name, layer, "", transformations=[f"{n} ({k})" for n, k in kinds],
                      table=self.target.transformation_name)
        missing = sorted({k for _, k in kinds if k not in SUPPORTED})
        if missing:
            model.flags = [Flag(self.target.name, None, f"transformation type(s) not supported: {', '.join(missing)}")]
            model.sql, model.stub = self._stub(model.flags[0].reason), True
            return model
        for name, k in kinds:
            inst = self.m.instances[name]
            self.check_attributes(inst)
            {"Source Qualifier": self.source_qualifier, "Expression": self.expression,
             "Aggregator": self.expression, "Filter": self.filter, "Sorter": self.sorter,
             "Joiner": self.joiner, "Router": self.router, "Union": self.union}[k](inst)
        # Keep a port-level flag only if that port's value reaches this target;
        # shared CTEs can hold unsupported columns that this target never uses.
        self.check_overrides(self.target)
        model.flags = [f for f in self.flags if f.port is None
                       or graph.port_reaches(self.m, f.instance, f.port, self.target.name)]
        model.sql = self._final()
        return model

    def _final(self) -> str:
        t = self.target
        cols = []
        for f in t.fields:
            loc = self.feeder(t.name, f.name)
            value = f"{loc[0]}.{ident(loc[1])}" if loc else "NULL"
            cols.append(f"cast({value} as {duck_type(f)}) as {ident(f.name)}")
        ups = {self.feeder(t.name, f.name)[0] for f in t.fields if self.feeder(t.name, f.name)}
        if len(ups) != 1:
            raise ConversionError(f"{self.m.name}: target {t.name} is fed by {len(ups)} pipelines")
        ctes = [f"{name} as (\n    {body}\n)" for name, body in self.ctes]
        ctes.append("final as (\n    select\n        " + ",\n        ".join(cols) + f"\n    from {ups.pop()}\n)")
        return "with\n\n" + ",\n\n".join(ctes) + "\n\nselect * from final\n"

    def _stub(self, reason: str) -> str:
        cols = ",\n    ".join(f"cast(null as {duck_type(f)}) as {ident(f.name)}" for f in self.target.fields)
        return (f"-- UNSUPPORTED: {safe_text(reason)}. This stub has the target's columns and no rows.\n"
                f"select\n    {cols}\nwhere false\n")


def _truncates(sql: str, table: str) -> bool:
    """True if the statement is exactly `TRUNCATE TABLE [schema.]<table>`."""
    return re.fullmatch(rf"\s*truncate\s+table\s+(?:[\w$#]+\.)?{re.escape(table)}\s*;?\s*",
                        sql, re.IGNORECASE | re.ASCII) is not None


def _param(p: Field) -> str | None:
    try:
        return parameter_sql(p)
    except Unsupported:
        return None


def build_model(mapping: Mapping, target: Instance, relation: Callable[[Instance], str]) -> Model:
    return ModelBuilder(mapping, target, relation).build()
