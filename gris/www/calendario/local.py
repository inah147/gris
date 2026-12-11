"""Detalhe do local de atividade: /calendario/locais/<nome> (regra em hooks.website_route_rules)."""

import frappe
from frappe import _
from frappe.utils import cstr

from gris.api.atividades import permissoes
from gris.api.atividades.locais import DOCTYPE, ROTA, contexto_do_local
from gris.api.portal_access import enrich_context

no_cache = 1

ABAS = (("dados", "Dados"), ("visita", "Visita técnica"), ("fotos", "Fotos"), ("atividades", "Atividades"))


def get_context(context):
	nome = cstr(frappe.form_dict.get("nome")).strip()
	if frappe.session.user == "Guest":
		destino = f"{ROTA}/{nome}" if nome else ROTA
		frappe.local.flags.redirect_location = f"/login?redirect-to={destino}"
		raise frappe.Redirect
	if not nome or not frappe.db.exists(DOCTYPE, nome):
		raise frappe.PageDoesNotExistError
	if not permissoes.pode_ver_locais():
		frappe.throw(_("Você não tem acesso aos locais de atividade."), frappe.PermissionError)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False

	dados = contexto_do_local(nome)
	aba = cstr(frappe.form_dict.get("aba")).strip()
	dados["aba"] = aba if aba in dict(ABAS) else "dados"
	dados["abas"] = [{"chave": c, "rotulo": r} for c, r in ABAS]
	dados["concluidas"] = sum(1 for v in dados["visitas"] if v["status"] == "Concluída")
	context.dados = dados
	context.local = dados["local"]
	context.title = dados["local"]["nome"]
	context.portal_breadcrumbs = [
		{"label": "Locais", "url": ROTA},
		{"label": dados["local"]["nome"], "url": None},
	]
	return context
