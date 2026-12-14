"""Formulário do ofício: /administracao/oficios/<oficio> e /administracao/oficios/novo.

Regra em hooks.website_route_rules. O novo aceita ``modelo``, ``atividade`` (a página da
atividade entra com ela escolhida) e ``de`` (duplicar um ofício).
"""

from urllib.parse import quote

import frappe
from frappe.utils import cstr

from gris.api.atividades.oficios import ROTA, contexto_do_formulario
from gris.api.portal_access import enrich_context

no_cache = 1


def get_context(context):
	nome = cstr(frappe.form_dict.get("oficio")).strip() or "novo"
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}/{nome}"
		raise frappe.Redirect

	params = {k: cstr(frappe.form_dict.get(k)).strip() for k in ("modelo", "atividade", "de")}
	# Permissão conferida dentro: quem edita o calendário ou coordena a atividade do ofício.
	dados = contexto_do_formulario(nome, params)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False
	estado = dados["estado"]
	titulo = f"Ofício nº {estado['numero']}" if estado and not estado["numero_provisorio"] else "Novo ofício"
	context.dados = dados
	context.estado = estado
	context.title = titulo
	context.titulo = titulo
	# Vindo da aba Ofícios da atividade (``?atividade=``), a trilha volta para ela.
	da_atividade = estado and params["atividade"] and estado["atividade"] == params["atividade"]
	context.portal_breadcrumbs = [
		{
			"label": estado["titulo_atividade"],
			"url": f"/calendario/atividades/{quote(estado['atividade'])}?aba=oficios",
		}
		if da_atividade
		else {"label": "Ofícios", "url": ROTA},
		{"label": titulo, "url": None},
	]
	context.modelo_items = [{"value": m.name, "label": m.titulo} for m in dados["modelos"]]
	context.atividade_items = [{"value": "", "label": "Escolha a atividade"}, *dados["atividades"]]
	context.modelo_escolhido = estado["modelo"]["name"] if estado else dados.get("modelo", "")
	context.atividade_escolhida = estado["atividade"] if estado else dados.get("atividade", "")
	# Com número, modelo e atividade ficam fixos (para outro, duplica-se o ofício).
	travado = {"disabled": "disabled"} if estado and estado["oficio"] else {}
	context.trigger_modelo = {"aria-labelledby": "ofc-modelo-rotulo", **travado}
	context.trigger_atividade = {"aria-labelledby": "ofc-atividade-rotulo", **travado}
	context.pode_editar_modelo = bool({"Gestor Calendario", "System Manager"} & set(frappe.get_roles()))
	return context
