"""REVIEW warnings for values written into target columns.

These are read-only checks: they never change the generated SQL. Each one
names the target column, the port that feeds it (via its CONNECTOR) and both
types, so a person can decide whether the mapping is wrong.

Rules
- cross-wiring: the port's name differs from the target column's name.
  If the target also has a column named like the port, the message says which
  port feeds that column (this exposes swaps and rotations).
- type-kind:    the port and the column are different kinds (text / number / date-time).
- scale-loss:   a number column has fewer decimal places than the port.
- text-length:  a text port is longer than the text column.

Deliberately NOT checked (noise; real overflows already fail the model):
whole-number precision of double ports, and integer values (scale 0) going
into narrower integer columns.
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import Field, Mapping, Repository
from .safety import safe_text

_TEXT = {"string", "nstring", "text", "varchar2", "varchar", "nvarchar2", "char", "nchar", "clob"}
_NUMBER = {"decimal", "double", "integer", "bigint", "small integer", "real", "float",
           "number", "number(p,s)", "numeric", "int", "smallint"}
_DATETIME = {"date/time", "date", "timestamp"}


def kind(datatype: str) -> str:
    d = datatype.lower()
    if d in _TEXT:
        return "text"
    if d in _NUMBER:
        return "number"
    if d in _DATETIME or d.startswith("timestamp"):
        return "date-time"
    return "unknown"


def type_label(f: Field) -> str:
    k = kind(f.datatype)
    base = f.datatype.split("(")[0]            # "number(p,s)" → "number"
    if k == "number" and f.precision:
        return f"{base}({f.precision},{f.scale})"
    if k == "text" and f.precision:
        return f"{base}({f.precision})"
    return f.datatype


@dataclass(frozen=True)
class Review:
    rule: str
    mapping: str
    target: str
    column: str
    column_type: str
    instance: str
    port: str
    port_type: str
    detail: str

    def __str__(self) -> str:
        return safe_text(f"REVIEW [{self.rule}] {self.mapping}: column {self.target}.{self.column} "
                f"({self.column_type}) <- port {self.instance}.{self.port} ({self.port_type}): "
                f"{self.detail}")   # names may come from an unvalidated file


def review_mapping(mapping: Mapping) -> list[Review]:
    out: list[Review] = []
    for inst in mapping.instances.values():
        if inst.type != "TARGET":
            continue
        feeds = {c.to_field: c for c in mapping.connectors_into(inst.name)}
        for col in inst.fields:                     # target column order
            c = feeds.get(col.name)
            if c is None:
                continue
            port = mapping.instances[c.from_instance].field(c.from_field)
            if port is None:                        # graph.validate reports these
                continue

            def add(rule: str, detail: str) -> None:
                out.append(Review(rule, mapping.name, inst.name, col.name, type_label(col),
                                  c.from_instance, c.from_field, type_label(port), detail))

            if port.name != col.name:
                detail = "the value goes into a column with a different name"
                twin = feeds.get(port.name)
                if twin is not None:
                    detail += (f"; this target also has a column {port.name}, fed by port "
                               f"{twin.from_instance}.{twin.from_field} (possible swap)")
                add("cross-wiring", detail)

            pk, ck = kind(port.datatype), kind(col.datatype)
            if "unknown" not in (pk, ck) and pk != ck:
                add("type-kind", f"a {pk} value goes into a {ck} column")
                continue                            # size rules only compare like with like
            if pk == ck == "number" and col.precision and col.scale < port.scale:
                add("scale-loss", f"the column keeps {col.scale} decimal place(s), the value has {port.scale}")
            if pk == ck == "text" and col.precision and port.precision > col.precision:
                add("text-length", f"text up to {port.precision} characters goes into a column of {col.precision}")
    return out


def review(repo: Repository) -> list[Review]:
    return [r for m in repo.mappings for r in review_mapping(m)]
