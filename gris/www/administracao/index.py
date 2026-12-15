import frappe

from gris.api.assembleias.permissoes import pode_gerenciar_assembleias
from gris.api.oficios.permissoes import pode_usar_oficios
from gris.api.portal_access import enrich_context, user_has_access
from gris.api.portal_cache_utils import get_uel_cached

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/administracao"
		raise frappe.Redirect

	enrich_context(context, "/administracao")
	if context.access_denied:
		frappe.local.flags.redirect_location = "/403"
		raise frappe.Redirect

	uel_data = get_uel_cached()
	context.portal_logo = uel_data.get("logo") if uel_data else None
	context.active_link = "/administracao"
	# O índice é aberto a todos; o card da transparência só aparece para quem abre a página.
	context.pode_transparencia = user_has_access("/administracao/transparencia")
	context.pode_assembleias = pode_gerenciar_assembleias()
	# Ofícios: quem edita o calendário ou coordena alguma atividade.
	context.pode_oficios = pode_usar_oficios()
	return context
