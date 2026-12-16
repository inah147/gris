"""Leitura centralizada da Single "Configuracoes LLM", com os defaults aplicados.

Numa Single, o default do JSON só vale depois que alguém salva a tela, e um Check
ausente é lido como 0. Por isso os valores padrão também vivem aqui.
"""

from __future__ import annotations

from dataclasses import dataclass

import frappe
from frappe.utils import cint, flt

from .errors import LLMConfigurationError

DOCTYPE = "Configuracoes LLM"
PROVEDOR_OPENROUTER = "OpenRouter"
PROVEDOR_AXON = "Axon"
PAPEL_PADRAO = "Usuário Assistente IA"
# Tarefas em segundo plano (ata, resumos): a geração de uma ata passa de 90 s num assistant
# que raciocina, e o Axon não manda nada até terminar. Cabe folgado nos 600 s dos jobs.
TIMEOUT_TAREFAS_PADRAO = 240
MODO_LIMITE_TOTAL = "Limite total"
MODO_LIMITE_POR_USUARIO = "Limite por usuário"
SUBTITULO_CHAT_PADRAO = "Escotismo, associados, o que precisar saber, é só perguntar!"
SUGESTOES_CHAT_PADRAO = "\n".join(
	[
		"Qual o marco simbólico do Ramo Lobinho?",
		"Quantos jovens ativos o grupo tem?",
		"Qual o valor da contribuição mensal?",
		"Quando meu registro vai vencer?",
	]
)
MENSAGEM_SEM_ORCAMENTO_PADRAO = "O orçamento de IA deste mês acabou. O assistente volta no próximo mês."

# chave interna -> (rótulo gravado no Uso de LLM, campo do assistant em Configuracoes LLM)
FUNCIONALIDADES: dict[str, tuple[str, str]] = {
	"resumo_festa": ("Resumo de festa", "axon_assistant_resumo_festa"),
	"revisao_tap": ("Revisão do TAP", "axon_assistant_revisao_tap"),
	"avaliacao_projeto": ("Avaliação de projeto", "axon_assistant_avaliacao_projeto"),
	"entrevista": ("Entrevista por competências", "axon_assistant_entrevista"),
	"ata": ("Ata de assembleia", "axon_assistant_ata"),
	"oficio": ("Ofício", "axon_assistant_oficio"),
}

# O chat não tem um assistant só: a pessoa escolhe a opção na tela, e cada opção aponta para
# um assistant. A ordem é a do seletor; a primeira configurada é a padrão.
# chave da opção -> (rótulo no seletor, campo do assistant em Configuracoes LLM)
OPCOES_CHAT: dict[str, tuple[str, str]] = {
	"interno": ("Dados internos", "axon_assistant_chat_interno"),
	"escotismo": ("Escotismo", "axon_assistant_chat_escotismo"),
}
ROTULO_CHAT = "Chat"


@dataclass
class ConfigLLM:
	provedor: str
	openrouter_api_key: str | None
	openrouter_modelo: str
	openrouter_modelo_fallback: str
	axon_base_url: str
	axon_api_key: str | None
	axon_timeout: int
	axon_timeout_tarefas: int
	axon_papel_usuarios: str
	axon_grupo: str
	axon_modo_limite: str
	axon_orcamento_mensal: float
	axon_ratear_orcamento: bool
	axon_limite_por_usuario: float
	axon_bloquear_sem_orcamento: bool
	axon_alerta_percentual: int
	axon_mensagem_sem_orcamento: str
	axon_fallback_openrouter: bool
	axon_chat_subtitulo: str
	axon_chat_sugestoes: list[str]
	assistants: dict[str, str]
	# opção do chat -> assistant; só as opções configuradas, na ordem de OPCOES_CHAT
	assistants_chat: dict[str, str]

	@property
	def usa_axon(self) -> bool:
		return self.provedor == PROVEDOR_AXON

	def assistant_de(self, funcionalidade: str | None) -> str:
		assistant = self.assistants.get(funcionalidade or "")
		if not assistant:
			rotulo = FUNCIONALIDADES.get(funcionalidade or "", (funcionalidade or "?",))[0]
			raise LLMConfigurationError(
				f"Nenhum assistant do Axon configurado para '{rotulo}' em Configuracoes LLM."
			)
		return assistant

	@property
	def opcoes_chat(self) -> list[dict]:
		return [{"chave": chave, "rotulo": OPCOES_CHAT[chave][0]} for chave in self.assistants_chat]

	def opcao_do_chat(self, opcao: str | None) -> str:
		"""A opção pedida, se configurada; senão a padrão (a primeira configurada)."""
		if opcao in self.assistants_chat:
			return opcao
		if not self.assistants_chat:
			raise LLMConfigurationError(
				"Nenhum assistant do Axon configurado para o chat em Configuracoes LLM."
			)
		return next(iter(self.assistants_chat))

	def opcao_do_assistant(self, assistant: str | None) -> str | None:
		"""Opção que hoje aponta para o assistant (conversas antigas não guardam a opção)."""
		return next((chave for chave, nome in self.assistants_chat.items() if nome == assistant), None)

	def exigir_axon(self) -> None:
		if not self.axon_base_url:
			raise LLMConfigurationError("URL base do Axon não configurada em Configuracoes LLM.")
		if not self.axon_api_key:
			raise LLMConfigurationError("API key do Axon não configurada em Configuracoes LLM.")


def _texto(valor) -> str:
	return (valor or "").strip() if isinstance(valor, str) else ""


def obter_config() -> ConfigLLM:
	settings = frappe.get_single(DOCTYPE)
	alerta = settings.get("axon_alerta_percentual")
	bloquear = settings.get("axon_bloquear_sem_orcamento")
	return ConfigLLM(
		provedor=_texto(settings.get("provedor")) or PROVEDOR_OPENROUTER,
		openrouter_api_key=settings.get_password("api_key", raise_exception=False),
		openrouter_modelo=_texto(settings.get("modelo")) or "openai/gpt-4o-mini",
		openrouter_modelo_fallback=_texto(settings.get("openrouter_modelo_fallback")) or "openai/gpt-4o-mini",
		axon_base_url=_texto(settings.get("axon_base_url")).rstrip("/"),
		axon_api_key=settings.get_password("axon_api_key", raise_exception=False),
		axon_timeout=cint(settings.get("axon_timeout")) or 60,
		axon_timeout_tarefas=cint(settings.get("axon_timeout_tarefas")) or TIMEOUT_TAREFAS_PADRAO,
		axon_papel_usuarios=_texto(settings.get("axon_papel_usuarios")) or PAPEL_PADRAO,
		axon_grupo=_texto(settings.get("axon_grupo")) or "gris",
		axon_modo_limite=_texto(settings.get("axon_modo_limite")) or MODO_LIMITE_TOTAL,
		axon_orcamento_mensal=flt(settings.get("axon_orcamento_mensal")),
		axon_ratear_orcamento=bool(cint(settings.get("axon_ratear_orcamento"))),
		axon_limite_por_usuario=flt(settings.get("axon_limite_por_usuario")),
		axon_bloquear_sem_orcamento=True if bloquear is None else bool(cint(bloquear)),
		axon_alerta_percentual=80 if alerta is None else cint(alerta),
		axon_mensagem_sem_orcamento=_texto(settings.get("axon_mensagem_sem_orcamento"))
		or MENSAGEM_SEM_ORCAMENTO_PADRAO,
		axon_fallback_openrouter=bool(cint(settings.get("axon_fallback_openrouter"))),
		axon_chat_subtitulo=_texto(settings.get("axon_chat_subtitulo")) or SUBTITULO_CHAT_PADRAO,
		axon_chat_sugestoes=[
			linha.strip()
			for linha in (settings.get("axon_chat_sugestoes") or "").splitlines()
			if linha.strip()
		][:6],
		assistants={
			chave: _texto(settings.get(campo)) for chave, (_rotulo, campo) in FUNCIONALIDADES.items()
		},
		assistants_chat={
			chave: _texto(settings.get(campo))
			for chave, (_rotulo, campo) in OPCOES_CHAT.items()
			if _texto(settings.get(campo))
		},
	)


def rotulo_funcionalidade(funcionalidade: str | None) -> str | None:
	if not funcionalidade:
		return None
	if funcionalidade == "chat":
		return ROTULO_CHAT
	return FUNCIONALIDADES.get(funcionalidade, (None,))[0]
