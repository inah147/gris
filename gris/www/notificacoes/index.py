# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""``/notificacoes``: tudo o que o Gris mandou para a pessoa (spec RF-04).

A primeira página vai pronta no contexto (sem esqueleto na abertura); o resto — abas, filtro de
assunto, "Carregar mais" e "Ver mensagem do WhatsApp" — vem de gris.api.notificacoes.central.
"""

import frappe

from gris.api.notificacoes.central import listar
from gris.api.portal_access import enrich_context
from gris.utils import notificacoes as central

no_cache = 1
sitemap = 0

ROTA = "/notificacoes"
POR_PAGINA = 20


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect(302)
	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.title = "Notificações"

	ativa = central.central_habilitada()
	context.notificacoes_pagina = {
		"ativa": ativa,
		"por_pagina": POR_PAGINA,
		"destaque": (frappe.form_dict.get("n") or "").strip()[:140],
		"inicial": listar(limite=POR_PAGINA) if ativa else None,
	}
	return context
