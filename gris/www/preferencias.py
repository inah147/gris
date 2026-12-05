import frappe

from gris.api.portal_access import enrich_context
from gris.api.preferencias import DESTINOS, atalhos_escolhidos, modulos_acessiveis

no_cache = 1

ROTA = "/preferencias"


def get_context(context):
	user = frappe.session.user
	if user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect
	context.active_link = ROTA
	enrich_context(context, ROTA)

	modulos = modulos_acessiveis(user, context.sidebar_items)
	context.prefs = {
		"modulos": modulos,
		"destinos": {
			destino: {
				"escolhidos": atalhos_escolhidos(destino, user, modulos),
				"max": config.maximo,
			}
			for destino, config in DESTINOS.items()
		},
	}
	return context
