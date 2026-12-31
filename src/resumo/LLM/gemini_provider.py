"""
Provedor Gemini (API REST `generateContent`) atrás do contrato `LLMProvider`.

Por quê: a janela do Gemini é ordens de grandeza maior que os 12k do Ollama local,
então relatórios que estouram o contexto cabem numa chamada só.

Regras (iguais às do Ollama):
- Falha vira exceção tipada (`resumo.LLM.errors`), nunca texto de erro.
- Resposta truncada (MAX_TOKENS), bloqueada ou vazia é falha, não resumo.
- A chave nunca vai para URL, log, repr ou mensagem de erro (vai no header).
- Só roda no batch local; o site nunca chama LLM (decisão 1).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Optional

import requests

from resumo.LLM.errors import (
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailableError,
)

DEFAULT_MODEL = "gemini-3.8-flash"   # IDs mudam com frequência: confira no AI Studio
DEFAULT_URL = "https://generativelanguage.googleapis.com/v1beta"

# 429 = cota (espera o `retryDelay` que a API informa); 5xx = instabilidade do serviço.
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
DEFAULT_RETRIES = 2
DEFAULT_RETRY_WAIT = 10.0   # segundos, quando a API não diz quanto esperar
MAX_RETRY_WAIT = 120.0      # teto: não deixar um retryDelay absurdo travar o lote


def _retry_delay(response: requests.Response, padrao: float) -> float:
    """Lê o `retryDelay` (ex.: "37s") do corpo do 429; senão, o padrão."""
    try:
        for det in response.json().get("error", {}).get("details", []):
            m = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(det.get("retryDelay", "")))
            if m:
                return min(float(m.group(1)), MAX_RETRY_WAIT)
    except ValueError:
        pass
    return padrao


def _mensagem_erro(response: requests.Response) -> str:
    try:
        msg = response.json().get("error", {}).get("message", "")
    except ValueError:
        msg = response.text
    return f"Gemini retornou HTTP {response.status_code}: {msg[:200]}"


@dataclass(frozen=True)
class GeminiProvider:
    api_key: str = field(repr=False, compare=False)
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_URL
    timeout: float = 600
    retries: int = DEFAULT_RETRIES
    retry_wait: float = DEFAULT_RETRY_WAIT
    temperature: float = 0.2
    # Teto da saída, raciocínio incluído: com 8192 o "thinking" sozinho truncava o resumo.
    max_output_tokens: int = 32768
    last_stats: dict = field(default_factory=dict, compare=False, repr=False)
    # Limite de entrada do modelo, lido em `is_available` (para `ctx_usage`).
    _info: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def name(self) -> str:
        return f"gemini:{self.model}"

    @property
    def _headers(self) -> dict:
        return {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}

    def is_available(self) -> bool:
        """Confere chave e ID do modelo sem gerar texto (GET do modelo)."""
        if not self.api_key:
            return False
        try:
            r = requests.get(f"{self.base_url}/models/{self.model}",
                             headers=self._headers, timeout=10)
        except requests.exceptions.RequestException:
            return False
        if r.ok:
            self._info["input_token_limit"] = r.json().get("inputTokenLimit")
        return r.ok

    def generate(self, prompt: str) -> str:
        """Gera texto com o Gemini. Lança LLMError em qualquer falha."""
        stats = self.last_stats
        stats.clear()
        stats.update(prompt_chars=len(prompt), attempts=0)
        if not self.api_key:
            raise LLMUnavailableError("GEMINI_API_KEY não definida.")

        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": self.max_output_tokens,
            },
        }
        url = f"{self.base_url}/models/{self.model}:generateContent"
        t0 = time.perf_counter()

        for attempt in range(1, self.retries + 2):
            stats["attempts"] = attempt
            try:
                response = requests.post(url, json=payload, headers=self._headers,
                                         timeout=self.timeout)
            except requests.exceptions.ConnectionError as e:
                raise LLMUnavailableError("Gemini inacessível (rede).") from e
            except requests.exceptions.Timeout as e:
                raise LLMTimeoutError(f"Timeout de {self.timeout}s no Gemini.") from e

            if response.ok:
                break
            erro = _mensagem_erro(response)
            if response.status_code in RETRY_STATUS and attempt <= self.retries:
                stats.setdefault("retry_errors", []).append(erro)
                time.sleep(_retry_delay(response, self.retry_wait))
                continue
            if response.status_code == 429:
                raise LLMRateLimitError(erro)
            if response.status_code in (401, 403):
                raise LLMUnavailableError(erro)
            raise LLMResponseError(erro)

        stats["total_s"] = round(time.perf_counter() - t0, 2)
        data = response.json()

        uso = data.get("usageMetadata", {})
        if "promptTokenCount" in uso:
            stats["prompt_tokens"] = uso["promptTokenCount"]
            limite = self._info.get("input_token_limit")
            if limite:
                stats["ctx_usage"] = round(uso["promptTokenCount"] / limite, 3)
        if "candidatesTokenCount" in uso:
            stats["output_tokens"] = uso["candidatesTokenCount"]
        if "thoughtsTokenCount" in uso:       # modelos com "thinking" gastam saída aqui
            stats["thoughts_tokens"] = uso["thoughtsTokenCount"]

        bloqueio = data.get("promptFeedback", {}).get("blockReason")
        if bloqueio:
            raise LLMResponseError(f"Prompt bloqueado pelo Gemini: {bloqueio}.")

        candidatos = data.get("candidates") or []
        if not candidatos:
            raise LLMResponseError("Resposta sem candidatos do Gemini.")
        cand = candidatos[0]
        motivo: Optional[str] = cand.get("finishReason")
        if motivo == "MAX_TOKENS":
            raise LLMResponseError("Resposta truncada (maxOutputTokens atingido).")
        if motivo not in (None, "STOP"):
            raise LLMResponseError(f"Geração interrompida pelo Gemini: {motivo}.")

        partes = cand.get("content", {}).get("parts", [])
        # Partes com `thought: true` são raciocínio interno, não resposta.
        text = "".join(p.get("text", "") for p in partes if not p.get("thought")).strip()
        if not text:
            raise LLMResponseError("Resposta vazia do modelo.")
        return text
