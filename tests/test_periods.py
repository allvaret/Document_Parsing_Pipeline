import pytest

from resumo.summarizer.periods import Period, find_periods, parse_period


@pytest.mark.parametrize("text,expected", [
    ("3T26", Period(2026, 3, 3)),
    ("3Q26", Period(2026, 3, 3)),
    ("3T2026", Period(2026, 3, 3)),
    ("3T257", Period(2025, 3, 3)),            # nota de rodapé colada
    ("9M26", Period(2026, 3, 9)),
    ("1S26", Period(2026, 2, 6)),
    ("Set/26", Period(2026, 3, 3)),
    ("30/09/2026", Period(2026, 3, 3)),
    ("31.12.25", Period(2025, 4, 3)),
])
def test_formatos(text, expected):
    assert parse_period(text) == expected


def test_ignora_o_que_nao_e_periodo():
    assert find_periods("R$ milhões 2026 Var. % 5T26 15/05/2026 abr/26") == []


def test_acumulado_fecha_no_trimestre():
    p = parse_period("9M26")
    assert p.cumulative and p.quarterly == Period(2026, 3, 3) and p.label() == "9M26"
    assert Period(2026, 3, 3).minus_year().label() == "3T25"
    assert Period(2026, 1, 3).previous_quarter().label() == "4T25"


def test_ordem_do_texto():
    assert [p.label() for p in find_periods("3T26 X 2T26 e 9M25")] == ["3T26", "2T26", "9M25"]
