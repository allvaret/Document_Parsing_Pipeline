"""Nenhuma linha se perde entre as regiões e a extração de tabelas."""

import pymupdf

from resumo.extractor.group_text_line import group_atoms_into_lines
from resumo.extractor.parsers import decomp_pdf
from resumo.extractor.section.build_section import DocumentSection, qualify_blocks
from resumo.extractor.section.detect_region_text import TableRegion, detect_regions
from resumo.extractor.section.optimized_table import enrich_line_regions

ROWS = [("R$ milhoes", "3T26", "3T25"), ("Receita", "1.111", "2.222"), ("EBITDA", "3.333", "4.444")]


def _pdf(path, tables: int) -> str:
    """Parágrafo, `tables` tabelas com bordas coladas umas nas outras e um fecho."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Texto antes das tabelas do relatorio")
    y = 80
    for t in range(tables):
        for r, row in enumerate(ROWS):
            for c, cell in enumerate(row):
                x = 50 + 150 * c
                page.draw_rect(pymupdf.Rect(x, y, x + 150, y + 16))
                page.insert_text((x + 4, y + 12), f"{cell}{t}" if r else cell, fontsize=9)
            y += 16
        y += 14
    page.insert_text((50, y + 10), "Texto depois das tabelas do relatorio")
    doc.save(path)
    return str(path)


def _content(path: str) -> str:
    lines = group_atoms_into_lines(decomp_pdf.extract_text_atoms(path))
    regions = enrich_line_regions(detect_regions(lines, []), path)
    return "\n".join(
        r.markdown if r.region_type == "table" else " ".join(ln.text for ln in r.lines)
        for r in regions
    )


def test_todas_as_tabelas_da_pagina_sao_extraidas_e_o_texto_fica(tmp_path):
    content = _content(_pdf(tmp_path / "a.pdf", tables=2))
    for expected in ("Texto antes", "1.1110", "1.1111", "4.4441", "Texto depois"):
        assert expected in content


def test_regiao_sem_tabela_detectada_vira_texto(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for i in range(6):   # colunas alinhadas sem borda: região "uncertain", sem bbox
        for x, cell in ((50, "Linha"), (250, f"{i}.234"), (350, f"{i}.345"), (450, f"{i}.456")):
            page.insert_text((x, 100 + 14 * i), cell, fontsize=9)
    path = str(tmp_path / "b.pdf")
    doc.save(path)
    content = _content(path)
    assert all(f"{i}.456" in content for i in range(6))


def test_tabela_leva_unidade_e_pagina_ao_payload():
    table = TableRegion("table", 3, 0, 1, "| Receita | 10.599 |", "high", [], unit="R$ milhões")
    block = qualify_blocks(DocumentSection(title="Destaques", page=2, blocks=[table]))[0]
    assert (block["unit"], block["page"]) == ("R$ milhões", 3)


def test_tabela_com_numeros_em_formato_br_nao_e_descartada():
    """'10.599' não casava como valor financeiro: a tabela 'low' sumia do payload."""
    table = TableRegion("table", 0, 0, 1, "| Receita | 10.599 | 10.420 |", "low", [])
    assert qualify_blocks(DocumentSection("Destaques", 0, [table]))[0]["confidence"] == "high"


def _tables(path: str) -> list[str]:
    lines = group_atoms_into_lines(decomp_pdf.extract_text_atoms(path))
    regions = enrich_line_regions(detect_regions(lines, []), path)
    return [r.markdown for r in regions if r.region_type == "table"]


def test_tabela_sem_bordas_vira_tabela_com_o_cabecalho(tmp_path):
    """Tabela-resumo só alinhada (sem grade desenhada), como a da Klabin: o pdfplumber não a vê."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Destaques financeiros do trimestre", fontsize=11)
    rows = [("R$ milhoes", "3T26", "3T25", "Var."), ("Receita liquida", "5.566", "5.151", "8%"),
            ("EBITDA Ajustado", "1.856", "1.962", "-5%"), ("Lucro Liquido", "393", "387", "2%"),
            ("Endividamento", "23.977", "24.032", "0%")]
    for i, row in enumerate(rows):
        for x, cell in zip((50, 250, 330, 410), row):
            page.insert_text((x, 100 + 16 * i), cell, fontsize=9)
    path = str(tmp_path / "c.pdf")
    doc.save(path)

    [table] = _tables(path)
    lines = table.splitlines()
    assert "3T26" in lines[0] and "3T25" in lines[0]
    assert any(l.startswith("| EBITDA Ajustado | 1.856 | 1.962 | -5% |") for l in lines)


def test_cabecalho_fora_da_grade_desenhada_entra_na_tabela(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for x, cell in zip((50, 250, 330), ("Destaques (R$ milhoes)", "3T26", "3T25")):
        page.insert_text((x, 90), cell, fontsize=9)                  # cabeçalho solto, sem retângulo
    for r, row in enumerate([("Receita", "1.111", "2.222"), ("EBITDA", "3.333", "4.444"),
                             ("Lucro", "5.555", "6.666")]):
        for c, cell in enumerate(row):
            x = 50 + 100 * c
            page.draw_rect(pymupdf.Rect(x, 100 + 16 * r, x + 100, 116 + 16 * r))
            page.insert_text((x + 4, 112 + 16 * r), cell, fontsize=9)
    path = str(tmp_path / "d.pdf")
    doc.save(path)

    [table] = _tables(path)
    assert "3T26" in table.splitlines()[0]


def test_prosa_com_numeros_nao_vira_tabela(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for i, text in enumerate(["A receita foi de 5.566 contra 5.151 no periodo anterior e",
                              "o EBITDA somou 1.856 frente a 1.962, enquanto o lucro de",
                              "393 ficou acima dos 387 do trimestre, com divida de 23.977."]):
        page.insert_text((50, 100 + 14 * i), text, fontsize=9)
    path = str(tmp_path / "e.pdf")
    doc.save(path)
    assert _tables(path) == []


def test_tabela_sem_bordas_que_perde_numeros_e_recusada():
    """PDF de letras espaçadas: o pdfplumber picota '1.998' em '1 | .9 9 8' e a grade perderia o número."""
    from types import SimpleNamespace

    from resumo.extractor.section.optimized_table import _keeps_numbers
    run = [SimpleNamespace(text="Resultado 1.998.877 2.253.652")]
    assert _keeps_numbers(run, "| Resultado | 1.998.877 | 2.253.652 |")
    assert not _keeps_numbers(run, "| R e s u lta d o | 1 | .9 9 8 | .8 7 7 |")
