from resumo.summarizer.periods import Period
from resumo.summarizer.table_view import build_view, cell_kind, clean_label

Q3, Q2, Q3_25 = Period(2026, 3, 3), Period(2026, 2, 3), Period(2025, 3, 3)


def _kinds(markdown):
    return [(c.kind, c.period, c.numerator, c.base) for c in build_view(markdown).columns]


def test_variacao_generica_varia_a_coluna_a_esquerda():
    view = build_view("| R$ milhões | 3T26 | 3T25 | Δ a/a | 2T26 | Δ t/t |\n"
                      "| --- | --- | --- | --- | --- | --- |\n| EBITDA | 1 | 2 | 3% | 4 | 5% |")
    by_index = {c.index: c for c in view.columns}
    assert by_index[3].numerator == Q3 and by_index[3].yoy
    assert by_index[5].numerator == Q3 and by_index[5].qoq      # a cabeça continua 3T26


def test_variacao_explicita_com_dois_periodos():
    view = build_view("| | 3T26 | 2T26 | 3T26 X 2T26 | Variação (%) 3T26 X 3T25 | 9M26X 9M25 |\n"
                      "| --- | --- | --- | --- | --- | --- |\n| a | 1 | 2 | 3 | 4 | 5 |")
    explicit = [(c.numerator, c.base) for c in view.columns if c.kind == "variation"]
    assert explicit == [(Q3, Q2), (Q3, Q3_25), (Period(2026, 3, 9), Period(2025, 3, 9))]


def test_cabecalho_vazio_nao_e_confundido_com_separador():
    view = build_view("|  |  |  |\n| --- | --- | --- |\n| EBITDA Ajustado | 1.856 | 1.962 |")
    assert view.rows == [["EBITDA Ajustado", "1.856", "1.962"]] and not view.has_periods


def test_datas_de_balanco_viram_trimestre():
    assert _kinds("| | Set/25 | Jun/26 | Set/26 | s/Set/25 |\n| - | - | - | - | - |\n| a | 1 | 2 | 3 | 4 |")[2][1] == Q3


def test_tipo_da_celula():
    assert [cell_kind(c) for c in ["1.234,5", "(3.616)", "-8,5%", "2,4 p.p.", "-5,0 pp", "1,2x", "−", "", "texto"]] == [
        "number", "number", "percent", "points", "points", "multiple", None, None, None]


def test_rotulo_sem_rodape():
    assert clean_label("Lucro Líquido1") == "Lucro Líquido"
    assert clean_label("ROE sobre PL médio (%)1,2") == "ROE sobre PL médio"
    assert clean_label("EBITDA (1)") == "EBITDA"
