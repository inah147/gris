"""Ofícios: /administracao/oficios (lista com filtro por situação e busca).

O formulário de cada ofício fica em /administracao/oficios/<oficio> (regra em
hooks.website_route_rules), e o novo em /administracao/oficios/novo.
"""

import frappe
from frappe.utils import cstr

from gris.api.oficios import ciclo, permissoes
from gris.api.portal_access import enrich_context

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ciclo.ROTA}"
		raise frappe.Redirect

	# Papel Ofícios, quem edita o calendário ou coordena alguma atividade (sem papel).
	permissoes.exigir_oficios()

	context.active_link = ciclo.ROTA
	enrich_context(context, ciclo.ROTA)
	context.access_denied = False
	dados = ciclo.listar(
		cstr(frappe.form_dict.get("atividade")).strip() or None,
		cstr(frappe.form_dict.get("situacao")).strip() or None,
	)
	context.dados = dados
	context.situacoes = ciclo.SITUACOES
	context.title = "Ofícios"
	context.pode_configurar = permissoes.eh_dos_oficios() and frappe.session.data.user_type == "System User"
	return context
