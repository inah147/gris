"""Ofícios das atividades: /administracao/oficios (modelos e ofícios gerados).

O formulário de cada ofício fica em /administracao/oficios/<oficio> (regra em
hooks.website_route_rules), e o novo em /administracao/oficios/novo.
"""

import frappe
from frappe.utils import cstr

from gris.api.atividades.oficios import ROTA, exigir_oficios, listar
from gris.api.portal_access import enrich_context

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	# Quem edita o calendário ou coordena alguma atividade (sem papel).
	exigir_oficios()

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False
	dados = listar(cstr(frappe.form_dict.get("atividade")).strip() or None)
	context.dados = dados
	context.title = "Ofícios"
	return context
