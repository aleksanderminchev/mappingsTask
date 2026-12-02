"""Parse a PowerCenter XML export into the model in ``model.py``.

The export declares ``<!DOCTYPE POWERMART SYSTEM "powrmart.dtd">``. ElementTree
never fetches external DTDs, so the file parses offline. The encoding comes
from the XML declaration (Windows-1252 in the sample).
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from .model import (Connector, Field, Group, Instance, Mapping, Repository,
                    Table, Transformation)


class ParseError(ValueError):
    pass


def _int(value: str | None) -> int:
    try:
        return int(value or 0)
    except ValueError:
        return 0


def _field(el: ET.Element) -> Field:
    a = el.attrib
    return Field(
        name=a["NAME"],
        datatype=a.get("DATATYPE", ""),
        precision=_int(a.get("PRECISION")),
        scale=_int(a.get("SCALE")),
        porttype=a.get("PORTTYPE", ""),
        expression=a.get("EXPRESSION", "").strip(),
        expression_type=a.get("EXPRESSIONTYPE", ""),
        group=a.get("GROUP", ""),
        ref_field=a.get("REF_FIELD", ""),
        default=a.get("DEFAULTVALUE", ""),
        keytype=a.get("KEYTYPE", ""),
        nullable=a.get("NULLABLE", ""),
        description=a.get("DESCRIPTION", ""),
    )


def _transformation(el: ET.Element) -> Transformation:
    return Transformation(
        name=el.attrib["NAME"],
        type=el.attrib["TYPE"],
        template=el.attrib.get("TEMPLATENAME", ""),
        fields=[_field(f) for f in el.findall("TRANSFORMFIELD")],
        attributes={t.attrib["NAME"]: t.attrib.get("VALUE", "")
                    for t in el.findall("TABLEATTRIBUTE")},
        groups=[Group(g.attrib["NAME"], g.attrib.get("TYPE", ""), _int(g.attrib.get("ORDER")),
                      g.attrib.get("EXPRESSION", "").strip())
                for g in el.findall("GROUP")],
    )


def parse(path: str | Path) -> Repository:
    root = ET.parse(path).getroot()
    folders = root.findall("./REPOSITORY/FOLDER")
    if not folders:
        raise ParseError("no REPOSITORY/FOLDER element: not a PowerCenter export")

    sources: dict[tuple[str, str], Table] = {}
    targets: dict[str, Table] = {}
    reusable: dict[str, Transformation] = {}
    mappings: list[Mapping] = []

    for folder in folders:
        for s in folder.findall("SOURCE"):
            sources[(s.attrib.get("DBDNAME", ""), s.attrib["NAME"])] = Table(
                s.attrib["NAME"], "source", [_field(f) for f in s.findall("SOURCEFIELD")],
                db_name=s.attrib.get("DBDNAME", ""), owner=s.attrib.get("OWNERNAME", ""))
        for t in folder.findall("TARGET"):
            targets[t.attrib["NAME"]] = Table(
                t.attrib["NAME"], "target", [_field(f) for f in t.findall("TARGETFIELD")])
        for t in folder.findall("TRANSFORMATION"):          # reusable, folder level
            reusable[t.attrib["NAME"]] = _transformation(t)

    for folder in folders:
        for m in folder.findall("MAPPING"):
            mappings.append(_mapping(m, sources, targets, reusable))
        _session_overrides(folder, mappings)
    return Repository(sources, targets, mappings, folders[0].attrib.get("NAME", ""))


def _mapping(m: ET.Element, sources, targets, reusable) -> Mapping:
    local = {t.attrib["NAME"]: _transformation(t) for t in m.findall("TRANSFORMATION")}
    instances: dict[str, Instance] = {}
    for el in m.findall("INSTANCE"):
        a = el.attrib
        inst = Instance(
            name=a["NAME"],
            transformation_name=a.get("TRANSFORMATION_NAME", a["NAME"]),
            transformation_type=a.get("TRANSFORMATION_TYPE", ""),
            type=a.get("TYPE", ""),
            db_name=a.get("DBDNAME", ""),
            associated_sources=[s.attrib["NAME"] for s in el.findall("ASSOCIATED_SOURCE_INSTANCE")],
            attributes={t.attrib["NAME"]: t.attrib.get("VALUE", "") for t in el.findall("TABLEATTRIBUTE")},
        )
        if inst.type == "SOURCE":
            inst.definition = sources.get((inst.db_name, inst.transformation_name)) or next(
                (t for (_, n), t in sources.items() if n == inst.transformation_name), None)
        elif inst.type == "TARGET":
            inst.definition = targets.get(inst.transformation_name)
        else:
            inst.definition = local.get(inst.transformation_name) or reusable.get(inst.transformation_name)
        if inst.definition is None:
            raise ParseError(f"{m.attrib['NAME']}: instance {inst.name} refers to unknown "
                             f"{inst.transformation_type} {inst.transformation_name!r}")
        instances[inst.name] = inst

    connectors = [Connector(c.attrib["FROMINSTANCE"], c.attrib["FROMFIELD"],
                            c.attrib["TOINSTANCE"], c.attrib["TOFIELD"])
                  for c in m.findall("CONNECTOR")]
    parameters = {}
    for v in m.findall("MAPPINGVARIABLE"):
        a = v.attrib
        parameters[a["NAME"]] = Field(a["NAME"], a.get("DATATYPE", ""), _int(a.get("PRECISION")),
                                      _int(a.get("SCALE")), default=a.get("DEFAULTVALUE", ""),
                                      porttype="PARAMETER" if a.get("ISPARAM", "YES").upper() == "YES" else "VARIABLE")
    return Mapping(m.attrib["NAME"], instances, connectors, parameters)


# Session properties that change what a mapping reads or writes. The converter
# never applies them; any non-empty value is reported so it is not lost silently.
SESSION_OVERRIDES = ("Sql Query", "Source Filter", "User Defined Join", "Pre SQL", "Post SQL",
                     "Table Name Prefix", "Target Table Name", "Source Table Name", "Owner Name",
                     "Update Override", "Number Of Sorted Ports", "Select Distinct")


def _session_overrides(folder: ET.Element, mappings: list[Mapping]) -> None:
    by_name = {m.name: m for m in mappings}
    for session in folder.iter("SESSION"):               # reusable and workflow-embedded sessions
        mapping = by_name.get(session.attrib.get("MAPPINGNAME", ""))
        if mapping is None:
            continue
        for holder in list(session.iter("SESSTRANSFORMATIONINST")) + list(session.iter("SESSIONEXTENSION")):
            inst = holder.attrib.get("SINSTANCENAME", "")
            for attr in list(holder.findall("ATTRIBUTE")) + list(holder.findall("TABLEATTRIBUTE")):
                name, value = attr.attrib.get("NAME", ""), attr.attrib.get("VALUE", "").strip()
                if name not in SESSION_OVERRIDES or not value or (name == "Select Distinct" and value.upper() == "NO") \
                        or (name == "Number Of Sorted Ports" and value == "0"):
                    continue
                entry = (name, value)
                if entry not in mapping.session_overrides.setdefault(inst, []):
                    mapping.session_overrides[inst].append(entry)
