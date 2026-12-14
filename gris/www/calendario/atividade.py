"""Página da atividade: /calendario/atividades/<id> (regra em hooks.website_route_rules)."""

import frappe
from frappe import _
from frappe.utils import cstr

from gris.api.atividades import permissoes
from gris.api.atividades.pagina import adultos_para_coordenar, contexto_da_atividade
from gris.api.calendario.atividades import NIVEIS
from gris.api.portal_access import enrich_context

no_cache = 1

LISTA = "/calendario/atividades"
FINANCEIRO = "/financeiro/atividades"


def get_context(context):
	nome = cstr(frappe.form_dict.get("id")).strip()
	if frappe.session.user == "Guest":
		destino = f"{LISTA}/{nome}" if nome else LISTA
		frappe.local.flags.redirect_location = f"/login?redirect-to={destino}"
		raise frappe.Redirect

	if not nome or not frappe.db.exists("Calendario", nome):
		raise frappe.PageDoesNotExistError
	# Quem vê: papéis do calendário, coordenador da atividade e o financeiro (com cobrança).
	if not permissoes.pode_ver_atividade(nome):
		frappe.throw(_("Você não tem acesso a esta atividade."), frappe.PermissionError)

	dados = contexto_da_atividade(nome, cstr(frappe.form_dict.get("aba")))
	# Vindo da lista do financeiro (?de=financeiro), o menu e a trilha voltam para ela.
	do_financeiro = cstr(frappe.form_dict.get("de")) == "financeiro" and dados["eh_financeiro"]
	origem = FINANCEIRO if do_financeiro else LISTA
	context.active_link = origem
	enrich_context(context, origem)
	context.access_denied = False

	atividade = dados["atividade"]
	context.dados = dados
	context.atividade = atividade
	context.title = atividade["titulo"]
	# Só um nível acima: com três a barra do topo encolhe todos por igual e nenhum fica
	# legível ("C… / At… / Acampam…").
	context.portal_breadcrumbs = [
		{"label": "Pagamentos de atividades", "url": FINANCEIRO}
		if do_financeiro
		else {"label": "Atividades", "url": LISTA},
		{"label": atividade["titulo"], "url": None},
	]
	context.aba_indice = next(
		(i for i, aba in enumerate(dados["abas"], start=1) if aba["chave"] == dados["aba"]), 1
	)
	if dados["pode_gerir"]:
		itens = adultos_para_coordenar()
		# Quem já coordena continua na lista mesmo que tenha ficado inativo (o servidor mantém).
		ja_listados = {i["value"] for i in itens}
		itens += [
			{"value": c["associado"], "label": c["nome"], "secao": ""}
			for c in atividade["coordenadores"]
			if c["associado"] not in ja_listados
		]
		context.coordenador_items = itens
		context.nivel_items = [{"value": "", "label": "Sem nível"}] + [
			{"value": n, "label": n} for n in NIVEIS
		]
	return context
