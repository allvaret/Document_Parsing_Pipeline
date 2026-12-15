from resumo.extractor.section.table_grid import build_grid


def _linha(top, *words):
    """(texto, x0, x1) → palavras no formato do pdfplumber."""
    return [{"text": t, "x0": x0, "x1": x1, "top": top, "bottom": top + 8} for t, x0, x1 in words]


def test_coluna_vem_dos_numeros_e_unidade_solta_volta_ao_valor():
    """Cabeçalho com menos palavras que colunas e "%" separado colavam as células."""
    words = (
        _linha(10, ("US$", 10, 28), ("milhões", 30, 70), ("3T26", 200, 220), ("Δ", 262, 268), ("9M26", 300, 322))
        + _linha(30, ("Receita", 10, 50), ("10.599", 196, 222), ("2", 255, 260), ("%", 262, 268), ("30.355", 298, 324))
        + _linha(50, ("EBITDA", 10, 50), ("3.327", 200, 222), ("-24", 252, 266), ("%", 268, 274), ("10.833", 298, 324))
    )

    assert build_grid(words) == [
        ["US$ milhões", "3T26", "Δ", "9M26"],
        ["Receita", "10.599", "2%", "30.355"],
        ["EBITDA", "3.327", "-24%", "10.833"],
    ]


def test_sem_numeros_nao_vira_tabela():
    assert build_grid(_linha(10, ("Apenas", 10, 50), ("texto", 52, 80))) is None


def test_frases_com_numeros_continuam_como_texto():
    """Destaques em tópicos viravam "tabela", com as frases picadas entre células."""
    words = (
        _linha(10, ("As", 10, 20), ("6%", 100, 115), ("9%", 160, 175))
        + _linha(30, ("preço", 10, 40), ("das", 100, 115), ("vendas", 160, 178))
        + _linha(50, ("3%", 10, 20), ("caiu", 100, 115), ("muito", 160, 178))
    )

    assert build_grid(words) is None


def test_sinal_solto_volta_ao_numero_e_nao_cria_coluna():
    """"- 1 p.p." tinha o sinal como coluna e deslocava o cabeçalho das variações."""
    words = (
        _linha(10, ("R$", 10, 20), ("3T26", 150, 170), ("∆", 250, 258), ("3T25", 255, 275))
        + _linha(30, ("Margem", 10, 50), ("33%", 150, 170), ("-", 252, 256), ("5", 258, 263), ("p.p.", 265, 280))
        + _linha(50, ("Receita", 10, 50), ("5.566", 150, 175), ("8", 262, 267), ("%", 268, 274))
        + _linha(70, ("Lucro", 10, 50), ("393", 150, 170), ("-18", 255, 270), ("%", 271, 277))
    )
    grid = build_grid(words)
    assert grid[1] == ["Margem", "33%", "-5 p.p."]
    assert all(len(row) == 3 for row in grid)
