"""Lista de locais de atividade: /calendario/locais."""

import frappe
from frappe import _

from gris.api.atividades import permissoes
from gris.api.atividades.locais import ROTA, listar_locais
from gris.api.portal_access import enrich_context
from gris.utils import google_maps

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	# Papéis do calendário, ou quem coordena atividade por vir (sem papel).
	if not permissoes.pode_ver_locais():
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False
	dados = listar_locais()
	dados["busca_de_endereco"] = google_maps.disponivel() if dados["pode_editar"] else False
	context.dados = dados
	context.title = "Locais de atividade"
	return context
