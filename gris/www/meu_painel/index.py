"""Índice do Meu Painel: a área do próprio associado no portal."""

import frappe
from frappe import _

from gris.api.portal_access import enrich_context, user_has_access

no_cache = 1

ROTA = "/meu_painel"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	if not user_has_access(ROTA):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	context.active_link = ROTA
	context.pode_ver_contribuicao = user_has_access("/meu_painel/contribuicao")
	enrich_context(context, ROTA)
	return context
