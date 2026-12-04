"""Rota antiga: o projeto agora mora em um endereço só, /projetos/projeto.

Continua existindo porque links já enviados pelo WhatsApp apontam para cá.
"""

from urllib.parse import urlencode

import frappe

no_cache = 1


def get_context(context):
	parametros = {k: v for k, v in frappe.form_dict.items() if k in ("projeto", "aba") and v}
	destino = "/projetos/projeto"
	frappe.local.flags.redirect_location = (
		f"{destino}?{urlencode(parametros)}" if parametros else "/projetos/visao_geral"
	)
	raise frappe.Redirect
