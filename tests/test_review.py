"""REVIEW warnings on a hand-written mapping with made-up names."""
from pathlib import Path

import pytest

from converter.parser import parse
from converter.review import review

FIXTURE = Path(__file__).parent / "fixtures" / "review_mapping.xml"


@pytest.fixture(scope="module")
def warnings():
    return review(parse(FIXTURE))


def by_column(warnings, column):
    return {w.rule for w in warnings if w.column == column}


def test_swap_is_cross_wiring_and_names_the_twin(warnings):
    lb = [w for w in warnings if w.column == "WEIGHT_LB"]
    assert [w.rule for w in lb] == ["cross-wiring"]
    assert lb[0].port == "WEIGHT_KG"
    assert "column WEIGHT_KG, fed by port EXP_CALC.WEIGHT_LB (possible swap)" in lb[0].detail
    assert by_column(warnings, "WEIGHT_KG") == {"cross-wiring"}


def test_plain_rename_is_cross_wiring_without_swap_note(warnings):
    ratio = [w for w in warnings if w.column == "RATIO" and w.rule == "cross-wiring"]
    assert len(ratio) == 1 and "possible swap" not in ratio[0].detail


def test_scale_loss(warnings):
    assert by_column(warnings, "RATIO") == {"cross-wiring", "scale-loss"}


def test_text_length(warnings):
    assert by_column(warnings, "LABEL") == {"text-length"}


def test_type_kind(warnings):
    w = [w for w in warnings if w.column == "MADE_ON"]
    assert [x.rule for x in w] == ["type-kind"]
    assert "a date-time value goes into a number column" in w[0].detail


@pytest.mark.parametrize("column", ["WID", "BIG_DOUBLE", "SMALL_INT", "SAME"])
def test_no_warning(warnings, column):
    """Same name/type; double precision into a narrower integer column;
    integer into a narrower integer column: all must stay silent."""
    assert by_column(warnings, column) == set()


def test_format_names_port_column_and_both_types(warnings):
    w = next(w for w in warnings if w.rule == "scale-loss")
    assert str(w) == ("REVIEW [scale-loss] m_WIDGETS: column TGT_WIDGETS.RATIO (number(10,0)) "
                      "<- port EXP_CALC.RATIO_X (decimal(10,4)): "
                      "the column keeps 0 decimal place(s), the value has 4")
