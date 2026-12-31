"""
Exceções tipadas dos provedores de LLM.

Ficam fora de qualquer provedor para que o pipeline e o batch tratem falha
sem saber se quem falhou foi o Ollama, o Gemini ou um fake de teste.
Regra: provedor nunca devolve texto de erro como resposta; lança uma destas.
"""


class LLMError(Exception):
    """Base para qualquer falha na geração via LLM."""


class LLMUnavailableError(LLMError):
    """Servidor do LLM fora do ar, inacessível ou sem credencial."""


class LLMTimeoutError(LLMError):
    """O modelo não respondeu dentro do tempo limite."""


class LLMResponseError(LLMError):
    """Resposta recebida, mas inválida: HTTP de erro, vazia, truncada ou bloqueada."""


class LLMRateLimitError(LLMResponseError):
    """Cota do provedor esgotada (HTTP 429) mesmo depois das novas tentativas."""


class SummaryRejectedError(LLMError):
    """O texto foi gerado, mas reprovou na verificação (`resumo.LLM.verifier`)."""

    def __init__(self, problems: list[str], text: str):
        super().__init__("resumo reprovado: " + "; ".join(problems))
        self.problems = problems
        self.text = text
        # Preenchidos por `process_document`: o que já estava pronto antes da reprovação.
        self.result = None
        self.payload = None
