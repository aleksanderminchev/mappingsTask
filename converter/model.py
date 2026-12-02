"""Typed in-memory model of a PowerCenter XML export.

Only what the converter needs is kept. Names are copied as-is from the XML;
nothing here knows about any particular project (genericity, R3).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Field:
    """A column of a source/target, or a port of a transformation."""
    name: str
    datatype: str
    precision: int = 0
    scale: int = 0
    porttype: str = ""          # INPUT, OUTPUT, INPUT/OUTPUT, LOCAL VARIABLE, …/MASTER; "" for tables
    expression: str = ""
    expression_type: str = ""   # GENERAL or GROUPBY (Aggregator)
    group: str = ""             # Router / Union group the port belongs to
    ref_field: str = ""         # Router output port → the input port it copies
    default: str = ""
    keytype: str = ""           # PRIMARY KEY / FOREIGN KEY / NOT A KEY (sources, targets)
    nullable: str = ""          # NULL / NOTNULL (sources, targets)
    description: str = ""

    @property
    def is_input(self) -> bool:
        return "INPUT" in self.porttype

    @property
    def is_output(self) -> bool:
        return "OUTPUT" in self.porttype

    @property
    def is_variable(self) -> bool:
        return "VARIABLE" in self.porttype

    @property
    def is_master(self) -> bool:
        return self.porttype.endswith("/MASTER")


@dataclass
class Table:
    """A SOURCE or TARGET definition at folder level."""
    name: str
    kind: str                   # "source" or "target"
    fields: list[Field]
    db_name: str = ""           # DBDNAME for sources
    owner: str = ""

    def field(self, name: str) -> Field | None:
        return next((f for f in self.fields if f.name == name), None)


@dataclass
class Group:
    name: str
    type: str                   # INPUT, OUTPUT, OUTPUT/DEFAULT
    order: int
    expression: str = ""


@dataclass
class Transformation:
    name: str
    type: str                   # "Expression", "Joiner", "Custom Transformation", …
    fields: list[Field]
    attributes: dict[str, str] = field(default_factory=dict)
    groups: list[Group] = field(default_factory=list)
    template: str = ""          # TEMPLATENAME, e.g. "Union Transformation"

    @property
    def kind(self) -> str:
        """Type with Custom transformations resolved via their template."""
        if self.type == "Custom Transformation" and self.template:
            return self.template.replace(" Transformation", "")
        return self.type

    def field(self, name: str) -> Field | None:
        return next((f for f in self.fields if f.name == name), None)


@dataclass
class Instance:
    """An INSTANCE inside a mapping: a use of a source, target or transformation."""
    name: str
    transformation_name: str
    transformation_type: str    # "Source Definition", "Target Definition", "Expression", …
    type: str                   # SOURCE, TARGET, TRANSFORMATION
    db_name: str = ""
    associated_sources: list[str] = field(default_factory=list)
    attributes: dict[str, str] = field(default_factory=dict)   # instance-level TABLEATTRIBUTEs (e.g. target Pre SQL)
    definition: Table | Transformation | None = None   # resolved by the parser

    @property
    def fields(self) -> list[Field]:
        return self.definition.fields if self.definition else []

    def field(self, name: str) -> Field | None:
        return self.definition.field(name) if self.definition else None

    @property
    def kind(self) -> str:
        if isinstance(self.definition, Transformation):
            return self.definition.kind
        return self.transformation_type


@dataclass(frozen=True)
class Connector:
    from_instance: str
    from_field: str
    to_instance: str
    to_field: str


@dataclass
class Mapping:
    name: str
    instances: dict[str, Instance]
    connectors: list[Connector]
    parameters: dict[str, Field] = field(default_factory=dict)   # $$NAME → datatype + default;
    # porttype is "PARAMETER" (ISPARAM=YES, fixed per run) or "VARIABLE" (persistent state)
    session_overrides: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    # instance name → [(attribute, value)] set on a SESSION for this mapping

    def instances_of(self, kind: str) -> list[Instance]:
        return [i for i in self.instances.values() if i.kind == kind]

    def connectors_into(self, instance: str) -> list[Connector]:
        return [c for c in self.connectors if c.to_instance == instance]


@dataclass
class Repository:
    sources: dict[tuple[str, str], Table]     # (db_name, name) → Table
    targets: dict[str, Table]
    mappings: list[Mapping]
    name: str = ""                            # FOLDER name

    def mapping(self, name: str) -> Mapping:
        return next(m for m in self.mappings if m.name == name)
