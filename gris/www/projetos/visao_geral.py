"""Entrada do módulo: "Projetos".

Junta o que antes eram "Todos os projetos" (quadro) e "Meus projetos" (grade):
o que espera por você no topo, Meus/Todos, quadro ou lista. Filtro e busca rodam
no navegador sobre a lista já montada; os dados vêm de `pagina.listar_projetos`.
"""

import frappe
from frappe import _

from gris.api.gestao_de_projetos.pagina import colunas_do_quadro, listar_projetos
from gris.api.portal_access import enrich_context, user_has_access

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/projetos/visao_geral"
		raise frappe.Redirect

	context.active_link = "/projetos/visao_geral"
	enrich_context(context, "/projetos/visao_geral")
	if not user_has_access("/projetos/visao_geral"):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	dados = listar_projetos(frappe.session.user)
	projetos = dados["projetos"]
	meus = [p for p in projetos if p["meu"]]

	escopo = (frappe.form_dict.get("escopo") or "").strip()
	if escopo not in ("meus", "todos"):
		escopo = "meus" if meus else "todos"
	vista = (frappe.form_dict.get("vista") or "").strip()
	if vista not in ("quadro", "lista"):
		vista = "quadro"

	context.title = _("Projetos")
	context.portal_breadcrumbs = [{"label": _("Projetos")}]
	context.projetos = projetos
	context.pendencias = dados["pendencias"]
	context.colunas = colunas_do_quadro()
	context.escopo = escopo
	context.vista = vista
	context.total_meus = sum(1 for p in meus if p["status"] != "Cancelado")
	context.total_todos = sum(1 for p in projetos if p["status"] != "Cancelado")
	context.pode_criar = user_has_access("/projetos/cadastrar_novo_projeto")
	return context
