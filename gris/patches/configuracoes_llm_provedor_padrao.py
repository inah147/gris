"""Grava os valores padrão da Configuracoes LLM que uma Single não aplica sozinha.

O default do JSON só vale depois que alguém salva a tela, e Check/Int ausentes são
lidos como 0. Sem isto, "parar de responder sem orçamento" nasceria desligado.
"""

import frappe

from gris.api.llm.config import SUBTITULO_CHAT_PADRAO, SUGESTOES_CHAT_PADRAO, TIMEOUT_TAREFAS_PADRAO

DOCTYPE = "Configuracoes LLM"

PADROES = {
	"provedor": "OpenRouter",
	"openrouter_modelo_fallback": "openai/gpt-4o-mini",
	"axon_timeout": 60,
	"axon_timeout_tarefas": TIMEOUT_TAREFAS_PADRAO,
	"axon_papel_usuarios": "Usuário Assistente IA",
	"axon_grupo": "gris",
	"axon_modo_limite": "Limite total",
	"axon_bloquear_sem_orcamento": 1,
	"axon_alerta_percentual": 80,
	"axon_mensagem_sem_orcamento": "O orçamento de IA deste mês acabou. O assistente volta no próximo mês.",
	"axon_chat_subtitulo": SUBTITULO_CHAT_PADRAO,
	"axon_chat_sugestoes": SUGESTOES_CHAT_PADRAO,
}


def execute():
	frappe.reload_doc("gris", "doctype", "configuracoes_llm")
	gravados = frappe.db.get_singles_dict(DOCTYPE)
	for campo, valor in PADROES.items():
		if gravados.get(campo) in (None, ""):
			# set_single_value e não save: o papel pode ainda não ter sido importado pela fixture.
			frappe.db.set_single_value(DOCTYPE, campo, valor)
