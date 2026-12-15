import pytest

from resumo.extractor.section.table_unit import detect_unit


@pytest.mark.parametrize("header, caption, page, esperado", [
    ("US$ milhões", "(R$ mil)", "", "US$ milhões"),
    ("", "Em R$ bilhões. Abaixo, em R$ milhões", "", "R$ milhões"),
    ("", "", "(em milhares de reais, exceto quando indicado)", "R$ mil"),
    ("", "", "Dívida em US$ milhões. Receita em R$ milhões.", None),
])
def test_unidade_pela_referencia_mais_proxima(header, caption, page, esperado):
    assert detect_unit(header, caption, page) == esperado
