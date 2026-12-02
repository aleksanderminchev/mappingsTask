"""Instance DAG per mapping, and dependencies between mappings.

Edges come only from CONNECTORs (instance → instance). Source Definition →
Source Qualifier links are connectors too, so they need no special case.
"""
from __future__ import annotations

from .model import Mapping, Repository


class GraphError(ValueError):
    pass


def validate(mapping: Mapping) -> None:
    """Fail loudly on connectors that point at unknown instances or ports."""
    for c in mapping.connectors:
        for inst_name, field_name, side in ((c.from_instance, c.from_field, "from"),
                                            (c.to_instance, c.to_field, "to")):
            inst = mapping.instances.get(inst_name)
            if inst is None:
                raise GraphError(f"{mapping.name}: dangling connector ({side}) to unknown instance {inst_name}")
            if inst.field(field_name) is None:
                raise GraphError(f"{mapping.name}: dangling connector ({side}) to unknown port "
                                 f"{inst_name}.{field_name}")


def edges(mapping: Mapping) -> dict[str, set[str]]:
    """upstream instance → set of downstream instances."""
    out: dict[str, set[str]] = {name: set() for name in mapping.instances}
    for c in mapping.connectors:
        out[c.from_instance].add(c.to_instance)
    return out


def topological_order(mapping: Mapping) -> list[str]:
    """Kahn's algorithm; ties broken by XML order so the output is stable."""
    validate(mapping)
    down = edges(mapping)
    indegree = {name: 0 for name in mapping.instances}
    for targets in down.values():
        for t in targets:
            indegree[t] += 1
    order_index = {name: i for i, name in enumerate(mapping.instances)}
    ready = sorted((n for n, d in indegree.items() if d == 0), key=order_index.get)
    result: list[str] = []
    while ready:
        node = ready.pop(0)
        result.append(node)
        for nxt in sorted(down[node], key=order_index.get):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=order_index.get)
    if len(result) != len(mapping.instances):
        stuck = sorted(set(mapping.instances) - set(result))
        raise GraphError(f"{mapping.name}: cycle between instances {stuck}")
    return result


def upstream(mapping: Mapping, instance: str) -> set[str]:
    """Every instance that feeds ``instance``, directly or indirectly (excluding itself)."""
    up: dict[str, set[str]] = {}
    for c in mapping.connectors:
        up.setdefault(c.to_instance, set()).add(c.from_instance)
    seen: set[str] = set()
    stack = [instance]
    while stack:
        for parent in up.get(stack.pop(), ()):
            if parent not in seen:
                seen.add(parent)
                stack.append(parent)
    return seen


def mapping_dependencies(repo: Repository) -> dict[str, set[str]]:
    """mapping → mappings whose targets it reads as sources (by table name)."""
    writers = {inst.transformation_name: m.name
               for m in repo.mappings for inst in m.instances.values() if inst.type == "TARGET"}
    deps: dict[str, set[str]] = {}
    for m in repo.mappings:
        deps[m.name] = {writers[i.transformation_name] for i in m.instances.values()
                        if i.type == "SOURCE" and i.transformation_name in writers
                        and writers[i.transformation_name] != m.name}
    return deps


def _feeds(mapping: Mapping, inst_name: str, in_port: str) -> set[str]:
    """Output ports of ``inst_name`` whose value depends on input port ``in_port``."""
    from .expressions import Unsupported, parse_expression, references   # local: avoid a cycle
    inst = mapping.instances[inst_name]
    fields = inst.fields
    if inst.type == "TARGET":
        return {in_port}
    kind = inst.kind
    all_outputs = {f.name for f in fields if f.is_output}

    def mentions(text: str) -> bool:
        try:
            return in_port.upper() in references(parse_expression(text))
        except Unsupported:
            return True                       # cannot tell: assume it does (conservative)

    # A port used to decide WHICH rows pass (filter/router/join condition,
    # group-by key) affects every output of the instance.
    a = inst.definition.attributes if hasattr(inst.definition, "attributes") else {}
    conditions = [a.get("Filter Condition", ""), a.get("Join Condition", "")]
    conditions += [g.expression for g in getattr(inst.definition, "groups", [])]
    if any(c and mentions(c) for c in conditions):
        return all_outputs
    port_field = inst.field(in_port)
    if kind == "Aggregator" and port_field is not None and port_field.expression_type == "GROUPBY":
        return all_outputs
    if kind == "Router":
        return {f.name for f in fields if f.ref_field.upper() == in_port.upper()}
    if kind == "Union":
        port = inst.field(in_port)
        outputs = [f for f in fields if f.group == "OUTPUT"]
        group = [f for f in fields if f.group == port.group]
        return {outputs[group.index(port)].name} if port in group and group.index(port) < len(outputs) else set()
    out = set()
    if (f := inst.field(in_port)) is not None and f.is_input and f.is_output:
        out.add(f.name)
    if kind in ("Expression", "Aggregator"):
        exprs = {f.name.upper(): f.expression for f in fields
                 if f.expression and (f.is_variable or (f.is_output and not f.is_input))}

        memo: dict[str, frozenset[str]] = {}

        def deps(name: str, seen: frozenset[str] = frozenset()) -> frozenset[str]:
            """Input ports an expression port depends on (memoised: chains can be long)."""
            if name in memo:
                return memo[name]
            if name in seen or name not in exprs:
                return frozenset({name})
            try:
                refs = references(parse_expression(exprs[name]))
            except Unsupported:
                result = frozenset(f.name.upper() for f in fields)   # cannot tell: depends on everything
            else:
                result = frozenset().union(*(deps(r, seen | {name}) for r in refs)) if refs else frozenset()
            memo[name] = result
            return result

        for f in fields:
            if f.is_output and not f.is_input and f.expression and in_port.upper() in deps(f.name.upper()):
                out.add(f.name)
    return out


def port_reaches(mapping: Mapping, instance: str, port: str, target: str) -> bool:
    """True when the value of instance.port flows (by connectors and expressions) into target."""
    seen, stack = set(), [(instance, port)]
    while stack:
        inst, p = stack.pop()
        for c in mapping.connectors:
            if c.from_instance == inst and c.from_field == p:
                if c.to_instance == target:
                    return True
                for nxt in _feeds(mapping, c.to_instance, c.to_field):
                    if (c.to_instance, nxt) not in seen:
                        seen.add((c.to_instance, nxt))
                        stack.append((c.to_instance, nxt))
    return False
