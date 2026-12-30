"""Tabelas sem bordas em PDFs reais (parser, antes do extrator de keypoints).

A BB Seguridade entrega a demonstração do resultado (Tabela 1, p.4) sem linhas de grade, e o
pdfplumber quebra as palavras desse PDF em letras soltas ("R e s u lta d o"). O parser achava
o trecho, mas devolvia texto corrido. Aqui o que vale é o PDF: cada valor esperado foi lido
da página (fitz, linha da tabela), não da saída do parser.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

pytestmark = pytest.mark.integration


def _spacy_model_ok() -> bool:
    try:
        import spacy
        spacy.load("pt_core_news_md")
        return True
    except (ImportError, OSError):
        return False


def _payload(name: str) -> dict:
    pdf = ASSETS / name
    if not pdf.is_file():
        pytest.skip(f"{name} ausente em assets/")
    if not _spacy_model_ok():
        pytest.skip("modelo pt_core_news_md ausente")
    from resumo.extractor.parser_pipeline import parse_document
    from resumo.extractor.section.json_pipeline import serialize
    return serialize(parse_document(str(pdf)), pdf)


@pytest.fixture(scope="module")
def bb_3t26() -> dict:
    return _payload("bb-seguridade-2026-09-30-mGHjhQkr.pdf")


@pytest.fixture(scope="module")
def bb_1t26() -> dict:
    return _payload("bb-seguridade-2026-03-31-CrHpbBDJ.pdf")


def _tables(payload: dict, page_index: int) -> list[str]:
    return [item["markdown"] for section in payload["sections"] for item in section["content"]
            if item["type"] == "table" and item.get("page") == page_index]


def _texts(payload: dict) -> list[tuple[int | None, str]]:
    return [(item.get("page"), item["text"]) for section in payload["sections"]
            for item in section["content"] if item["type"] == "text"]


def _row(markdown: str, label: str) -> list[str]:
    for line in markdown.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0].startswith(label):
            return cells
    return []


def test_bb_3t26_demonstracao_do_resultado_vira_tabela(bb_3t26):
    markdown = "\n".join(_tables(bb_3t26, 3))  # p.4, índice 0-based
    row = _row(markdown, "Lucro líquido gerencial recorrente")
    # 3T25, 2T26, 3T26, s/3T25, s/2T26, 9M25, 9M26, s/9M25 (Tabela 1, p.4)
    assert row[1:4] == ["2.561.929", "2.151.702", "2.432.098"], row


def test_bb_3t26_cabecalho_de_periodos_acompanha_a_tabela(bb_3t26):
    markdown = next(m for m in _tables(bb_3t26, 3) if "Lucro líquido gerencial" in m)
    header = markdown.splitlines()[0]
    assert all(token in header for token in ("3T25", "2T26", "3T26", "9M25", "9M26")), header


def test_bb_3t26_rotulo_quebrado_em_duas_linhas_fica_numa_linha_so(bb_3t26):
    """No PDF o rótulo ocupa duas linhas físicas ("...dos impostos e" / "participações")
    e os números ficam entre elas; a tabela não pode parar ali e perder o Lucro."""
    markdown = "\n".join(_tables(bb_3t26, 3))
    row = _row(markdown, "Resultado antes dos impostos e participações")
    assert row[1:4] == ["2.574.789", "2.169.238", "2.465.951"], row
    assert _row(markdown, "Impostos")[3] == "(33.853)"


def test_bb_3t26_paragrafo_depois_da_tabela_continua_texto(bb_3t26):
    markdown = "\n".join(_tables(bb_3t26, 3))
    assert "alcançou" not in markdown and "levaram" not in markdown
    paragraph = [(page, " ".join(text.split())) for page, text in _texts(bb_3t26)
                 if "alcançou R$2,4 bilhões" in " ".join(text.split())]
    assert paragraph, "o parágrafo sumiu do texto"
    assert paragraph[0][0] == 3  # p.4 (0-based): o item de texto guarda a página


def test_bb_1t26_lucro_gerencial_na_tabela(bb_1t26):
    markdown = "\n".join(_tables(bb_1t26, 3))
    row = _row(markdown, "Lucro líquido gerencial")
    # 1T25, 4T25, 1T26 (p.4 do PDF)
    assert row[1:4] == ["1.995.987", "2.285.803", "2.219.913"], row


def test_klabin_tabela_de_volume_nao_se_parte_em_fragmentos():
    """Sem o ajuste, 'Madeira' ficava fora da tabela de Volume e as de preço/receita
    chegavam sem cabeçalho (rótulos embaralhados no PDF da Klabin 2T26)."""
    payload = _payload("Release de Resultados 2T26 klabin.pdf")
    markdown = next(m for m in _tables(payload, 9)  # p.10
                    if m.splitlines()[0].startswith("| Volume (mil ton)") and "Madeira" in m)
    row = [c for c in _row(markdown, "Madeira")[1:] if c]  # 2T26, 1T26, 2T25 (linha do PDF)
    assert row[:3] == ["987", "889", "542"], row
