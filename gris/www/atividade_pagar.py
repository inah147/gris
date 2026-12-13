"""Página pública /atividade/pagar/<código>: o link que o WhatsApp leva.

Sem login e sem sidebar. O código é um por família (o responsável, ou o adulto que paga
por si) e abre só as atividades com cobrança das pessoas dela. Código inexistente mostra
uma página amigável com o contato do administrativo, sem revelar se o código existiu.
Rate limit por IP aqui e nos endpoints; os cabeçalhos `no-referrer`/`noindex` saem do
after_request (`pagamento_publico.proteger_resposta`).
"""

import frappe

from gris.api.atividades import pagamento_publico
from gris.api.portal_cache_utils import get_uel_cached

no_cache = 1


def get_context(context):
	pagamento_publico.limitar_pagina()

	context.title = "Pagamento de atividades"
	context.show_sidebar = False
	context.no_header = True
	context.no_footer = True
	context.head_html = (
		'<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer">'
	)

	token = (frappe.form_dict.get("token") or "").strip()
	pagina = pagamento_publico.contexto_do_token(token)
	uel_data = get_uel_cached() or {}
	context.portal_logo = uel_data.get("logo")

	if not pagina:
		context.invalido = True
		context.contato = pagamento_publico.contato_do_administrativo()
		return context

	context.invalido = False
	context.token = token
	context.primeiro_nome = pagina["primeiro_nome"]
	context.cartoes = pagina["cartoes"]
	context.voltar = f"{pagamento_publico.ROTA_PUBLICA}/{token}"
	context.confirmado = pagamento_publico.confirmado_entre(
		context.cartoes, frappe.form_dict.get("confirmado")
	)
	return context
