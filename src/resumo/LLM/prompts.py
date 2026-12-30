from resumo.LLM.verifier import KEYPOINTS_MARKER, SECTIONS


def build_summary_prompt(document: str, indicators: str, period: str | None = None) -> str:
    """Prompt do resumo narrativo. `indicators` são os keypoints já extraídos pela heurística."""
    headings = "\n".join(f"## {name}" for name in SECTIONS)
    return f"""Você é um analista financeiro especializado em empresas brasileiras listadas na B3.

Escreva um resumo executivo em português do relatório abaixo{f", referente a {period}" if period else ""}.

Regras para números:
- Os {KEYPOINTS_MARKER} já foram conferidos. Para essas métricas, use somente esses valores.
- Copie todo número exatamente como está escrito. Não arredonde, não converta unidade,
  não calcule variações, somas nem percentuais.
- Se não tiver certeza de um número, descreva sem citá-lo.
- Nunca misture períodos na mesma afirmação.

Use exatamente estes quatro títulos, nesta ordem:
{headings}

Em "Pontos de atenção" trate de riscos e pioras; em "Contexto de mercado", do cenário que o
documento descreve. Sem informação suficiente, escreva "Não mencionado".
Responda só com o resumo.

{KEYPOINTS_MARKER}:
{indicators or "(nenhum)"}

Documento:
{document}
"""
