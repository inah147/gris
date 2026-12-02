"""Ponto único de inferência do Gris.

``gerar_resposta_modelo`` mantém a assinatura antiga e despacha para o provedor
escolhido em Configuracoes LLM. ``funcionalidade`` escolhe o assistant do Axon e
identifica a chamada no log; ``usuario`` (padrão: o usuário da sessão, que o
``frappe.enqueue`` preserva nos jobs) é a quem o custo é atribuído.
"""

from __future__ import annotations

import frappe

from .config import obter_config
from .errors import LLMBudgetError, LLMConfigurationError, LLMRequestError
from .providers import axon, openrouter

# Compatibilidade com quem importava daqui.
OPENROUTER_ENDPOINT = openrouter.OPENROUTER_ENDPOINT
DEFAULT_MODEL = "openai/gpt-4o-mini"

__all__ = [
	"LLMBudgetError",
	"LLMConfigurationError",
	"LLMRequestError",
	"gerar_resposta_modelo",
]


def gerar_resposta_modelo(
	*,
	system_prompt: str,
	user_prompt: str,
	model: str | None = None,
	temperature: float = 0.2,
	funcionalidade: str | None = None,
	usuario: str | None = None,
) -> str:
	if not system_prompt:
		raise LLMRequestError("Prompt de sistema vazio para chamada ao modelo.")

	if not user_prompt:
		raise LLMRequestError("Prompt de usuário vazio para chamada ao modelo.")

	usuario = usuario or getattr(frappe.session, "user", None)
	cfg = obter_config()

	if not cfg.usa_axon:
		return openrouter.gerar(
			cfg,
			system_prompt=system_prompt,
			user_prompt=user_prompt,
			model=model,
			temperature=temperature,
			funcionalidade=funcionalidade,
			usuario=usuario,
		)

	try:
		return axon.gerar(
			cfg,
			system_prompt=system_prompt,
			user_prompt=user_prompt,
			funcionalidade=funcionalidade,
			usuario=usuario,
		)
	except LLMBudgetError:
		raise
	except LLMRequestError as exc:
		if not (cfg.axon_fallback_openrouter and axon.falha_de_disponibilidade(exc)):
			raise
		frappe.log_error(title="Axon indisponível: usando OpenRouter", message=str(exc))
		return openrouter.gerar(
			cfg,
			system_prompt=system_prompt,
			user_prompt=user_prompt,
			model=model,
			temperature=temperature,
			funcionalidade=funcionalidade,
			usuario=usuario,
		)
