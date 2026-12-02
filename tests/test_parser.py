"""Parser and graph tests.

The sample XML assertions check the counts and properties from
docs/01_xml_inventory.md. They live in tests only: the converter itself
knows no Jaffle Shop names.
"""
from collections import Counter
from pathlib import Path

import pytest

from converter import graph
from converter.model import Connector
from converter.parser import parse

SAMPLE = Path(__file__).parents[1] / "FLOWLINE_DEMO_JAFFLESHOP.xml"
FIXTURE = Path(__file__).parent / "fixtures" / "review_mapping.xml"


@pytest.fixture(scope="module")
def repo():
    return parse(SAMPLE)


def test_counts_match_inventory(repo):
    assert sorted(m.name for m in repo.mappings) == [
        "m_FL_JS_MARTS_CORE", "m_FL_JS_MARTS_ENRICHED", "m_FL_JS_STAGING_FULL"]
    kinds = Counter(i.kind for m in repo.mappings for i in m.instances.values() if i.type == "TRANSFORMATION")
    assert kinds == {"Source Qualifier": 28, "Expression": 25, "Joiner": 16, "Sorter": 15,
                     "Aggregator": 9, "Router": 2, "Filter": 1, "Union": 2}
    assert sum(kinds.values()) == 98
    assert len(repo.targets) == 16
    assert len([s for s in repo.sources.values() if s.name.startswith("RAW_")]) == 6


def test_join_types(repo):
    types = Counter(i.definition.attributes["Join Type"]
                    for m in repo.mappings for i in m.instances_of("Joiner"))
    assert types == {"Master Outer Join": 10, "Normal Join": 6}


@pytest.mark.parametrize("mapping,joiner,master_port,detail_port", [
    ("m_FL_JS_MARTS_CORE", "JNR_CUSTOMERS_ORDERS", "CUSTOMER_ID", "CUSTOMER_ID1"),
    ("m_FL_JS_MARTS_CORE", "JNR_ORDERS_ITEMS_AGG", "ORDER_ID1", "ORDER_ID"),
    ("m_FL_JS_STAGING_FULL", "JNR_SUPPLIES_PRODUCTS", "SKU1", "SKU"),
])
def test_master_detail_sides(repo, mapping, joiner, master_port, detail_port):
    j = repo.mapping(mapping).instances[joiner]
    assert j.field(master_port).is_master
    assert not j.field(detail_port).is_master


def test_aggregator_group_by(repo):
    groupby = {(m.name, i.name): [f.name for f in i.fields if f.expression_type == "GROUPBY"]
               for m in repo.mappings for i in m.instances_of("Aggregator")}
    assert len(groupby) == 9 and all(groupby.values())      # every Aggregator has group-by ports
    assert sum(len(v) for v in groupby.values()) == 13


def test_router_groups(repo):
    rtr = repo.mapping("m_FL_JS_STAGING_FULL").instances["RTR_REGION"].definition
    outputs = [(g.name, g.type) for g in rtr.groups if g.type.startswith("OUTPUT")]
    assert ("DEFAULT1", "OUTPUT/DEFAULT") in outputs
    assert next(g for g in rtr.groups if g.name == "G_APAC").expression == "REGION = 'APAC'"
    out_port = next(f for f in rtr.fields if f.name == "LOCATION_ID1")
    assert (out_port.group, out_port.ref_field) == ("G_APAC", "LOCATION_ID")


def test_connector_swap_is_kept_as_written(repo):
    m = repo.mapping("m_FL_JS_STAGING_FULL")
    assert Connector("SRT_ORDERS", "SUBTOTAL", "STG_ORDERS", "SUBTOTAL_CENTS") in m.connectors
    assert Connector("SRT_ORDERS", "SUBTOTAL_CENTS", "STG_ORDERS", "SUBTOTAL") in m.connectors


def test_expressions_available(repo):
    exp = repo.mapping("m_FL_JS_STAGING_FULL").instances["EXP_ORDERS"]
    assert exp.field("SUBTOTAL").expression == "SUBTOTAL_IN/100"


def test_topological_order_every_connector_goes_forward(repo):
    for m in repo.mappings:
        order = {name: i for i, name in enumerate(graph.topological_order(m))}
        assert len(order) == len(m.instances)
        assert all(order[c.from_instance] < order[c.to_instance] for c in m.connectors)


def test_mapping_dependencies(repo):
    assert graph.mapping_dependencies(repo) == {
        "m_FL_JS_STAGING_FULL": set(),
        "m_FL_JS_MARTS_CORE": {"m_FL_JS_STAGING_FULL"},
        "m_FL_JS_MARTS_ENRICHED": {"m_FL_JS_STAGING_FULL"},
    }


def test_upstream(repo):
    m = repo.mapping("m_FL_JS_STAGING_FULL")
    assert {"SQ_RAW_CUSTOMERS", "RAW_CUSTOMERS"} <= graph.upstream(m, "STG_CUSTOMERS")
    assert "SQ_RAW_ORDERS" not in graph.upstream(m, "STG_CUSTOMERS")


def test_dangling_connector_fails_loudly():
    m = parse(FIXTURE).mappings[0]
    m.connectors.append(Connector("EXP_CALC", "NO_SUCH_PORT", "TGT_WIDGETS", "WID"))
    with pytest.raises(graph.GraphError, match="unknown port EXP_CALC.NO_SUCH_PORT"):
        graph.topological_order(m)


def test_cycle_fails_loudly():
    m = parse(FIXTURE).mappings[0]
    m.connectors.append(Connector("EXP_CALC", "WID", "SQ_WIDGETS", "WID"))
    with pytest.raises(graph.GraphError, match="cycle"):
        graph.topological_order(m)
