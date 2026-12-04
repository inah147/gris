import frappe
from frappe import _

from gris.api.gestao_de_projetos.rotas import url_projeto
from gris.api.portal_access import enrich_context
from gris.api.portal_cache_utils import get_uel_cached

no_cache = 1


ALLOWED_ROLES = {"Editor de projetos", "System Manager"}


def _ensure_editor_access() -> None:
	roles = set(frappe.get_roles(frappe.session.user))
	if not (roles & ALLOWED_ROLES):
		frappe.throw(_("Você não tem permissão para cadastrar ou editar projetos."), frappe.PermissionError)


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/projetos/cadastrar_novo_projeto"
		raise frappe.Redirect

	_ensure_editor_access()

	uel_data = get_uel_cached()
	if uel_data:
		context.portal_logo = uel_data.get("logo")
		if uel_data.get("nome_da_uel"):
			context.sidebar_title = f"{uel_data.get('tipo_uel')} {uel_data.get('nome_da_uel')}"
		else:
			context.sidebar_title = "Portal"
	else:
		context.sidebar_title = "Portal"

	projeto_name = (frappe.form_dict.get("projeto") or "").strip()
	context.active_link = "/projetos/cadastrar_novo_projeto"
	context.projeto_name = projeto_name
	context.titulo_pagina = _("Novo projeto")
	enrich_context(context, "/projetos/cadastrar_novo_projeto")

	if projeto_name:
		projeto = frappe.db.get_value(
			"Projeto", projeto_name, ["name", "status", "nome_do_projeto"], as_dict=True
		)
		if not projeto:
			frappe.local.flags.redirect_location = "/projetos/visao_geral"
			raise frappe.Redirect
		# O termo só muda em rascunho: fora disso, a casa do projeto mostra o que fazer.
		if projeto.status not in (None, "", "Rascunho"):
			frappe.local.flags.redirect_location = url_projeto(projeto_name)
			raise frappe.Redirect
		titulo = projeto.nome_do_projeto or projeto_name
		context.titulo_pagina = _("Editar termo de abertura")
		context.portal_breadcrumbs = [
			{"label": "Projetos", "url": "/projetos/visao_geral"},
			{"label": titulo, "url": url_projeto(projeto_name)},
			{"label": _("Editar termo de abertura")},
		]
	return context
