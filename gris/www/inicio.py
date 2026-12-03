import frappe

from gris.api.inicio_painel import montar_painel
from gris.api.portal_access import PORTAL_MODULE_ICON_MAP, enrich_context

no_cache = 1


def get_context(context):
	# Bloqueio para usuários não autenticados
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/inicio"
		raise frappe.Redirect
	context.active_link = "/inicio"
	context.module_icons = PORTAL_MODULE_ICON_MAP
	enrich_context(context, "/inicio")
	context.painel = montar_painel()
	return context
