"""Visita técnica: /calendario/locais/<nome>/visita?v=<visita> (regra em hooks.website_route_rules).

Rascunho com quem pode editar: checklist em 5 passos, pensado para o celular, com gravação
automática. Concluída (ou para quem só vê): a visita inteira, só leitura.
"""

from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint, cstr

from gris.api.atividades import permissoes
from gris.api.atividades.locais import DOCTYPE, ROTA
from gris.api.atividades.visitas import contexto_da_visita
from gris.api.portal_access import enrich_context

no_cache = 1
PASSOS = 5


def get_context(context):
	nome = cstr(frappe.form_dict.get("nome")).strip()
	visita = cstr(frappe.form_dict.get("v")).strip()
	if frappe.session.user == "Guest":
		destino = f"{ROTA}/{nome}/visita?v={visita}" if nome else ROTA
		frappe.local.flags.redirect_location = f"/login?redirect-to={quote(destino, safe='/')}"
		raise frappe.Redirect
	if not nome or not visita or not frappe.db.exists(DOCTYPE, nome):
		raise frappe.PageDoesNotExistError
	if not frappe.db.exists("Visita Tecnica", {"name": visita, "local": nome}):
		raise frappe.PageDoesNotExistError
	if not permissoes.pode_ver_locais():
		frappe.throw(_("Você não tem acesso aos locais de atividade."), frappe.PermissionError)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False

	dados = contexto_da_visita(nome, visita)
	passo = cint(frappe.form_dict.get("passo")) or 1
	dados["passo"] = min(max(passo, 1), PASSOS)
	context.dados = dados
	context.visita = dados["visita"]
	context.local = dados["local"]
	context.title = f"Visita técnica · {dados['local']['nome']}"
	context.portal_breadcrumbs = [
		# Dois níveis só: com três, no celular a página atual vira uma letra ("… / V").
		{"label": dados["local"]["nome"], "url": dados["local"]["url"]},
		{"label": "Visita técnica", "url": None},
	]
	return context
