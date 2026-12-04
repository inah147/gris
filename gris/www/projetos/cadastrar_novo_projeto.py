"""Termo de abertura em partes: "Novo projeto" e "Editar termo de abertura".

Uma parte por vez, salvando sozinho (`gris.api.gestao_de_projetos.termo`). O termo só
muda em rascunho; fora disso a casa do projeto mostra o que fazer.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, getdate

from gris.api.gestao_de_projetos.rotas import url_projeto
from gris.api.gestao_de_projetos.termo import PARTES, contexto_do_termo
from gris.api.portal_access import enrich_context

no_cache = 1

ALLOWED_ROLES = {"Editor de projetos", "System Manager"}


def _ensure_editor_access() -> None:
	roles = set(frappe.get_roles(frappe.session.user))
	if not (roles & ALLOWED_ROLES):
		frappe.throw(_("Você não tem permissão para cadastrar ou editar projetos."), frappe.PermissionError)


def _iniciais(nome: str) -> str:
	partes = [p for p in (nome or "").split() if len(p) > 2 or p[:1].isupper()]
	if not partes:
		return "?"
	return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


def _iso(valor) -> str:
	return getdate(valor).isoformat() if valor else ""


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/projetos/cadastrar_novo_projeto"
		raise frappe.Redirect

	_ensure_editor_access()

	projeto_name = (frappe.form_dict.get("projeto") or "").strip()
	context.active_link = "/projetos/cadastrar_novo_projeto"
	enrich_context(context, "/projetos/cadastrar_novo_projeto")

	if projeto_name:
		projeto = frappe.db.get_value(
			"Projeto", projeto_name, ["name", "status", "nome_do_projeto"], as_dict=True
		)
		if not projeto:
			frappe.local.flags.redirect_location = "/projetos/visao_geral"
			raise frappe.Redirect
		if projeto.status not in (None, "", "Rascunho"):
			frappe.local.flags.redirect_location = url_projeto(projeto_name)
			raise frappe.Redirect

	ctx = contexto_do_termo(projeto_name or None)
	pj = ctx["projeto"] or {}
	checklist = {item["secao"]: item for item in ctx["checklist"]}
	ajustes = ctx["ajustes"]
	abertos = [a for a in ajustes if not a["resolvido"]]

	partes = []
	if ajustes:
		partes.append({"chave": "ajustes", "rotulo": _("Ajustes pedidos"), "icone": "message-square-text"})
	for chave, rotulo, icone in PARTES:
		item = checklist.get(chave)
		partes.append(
			{
				"chave": chave,
				"rotulo": rotulo,
				"icone": icone,
				"ok": bool(item and item["ok"]),
				"faltando": (item or {}).get("faltando") or [],
			}
		)
	partes.append({"chave": "revisar", "rotulo": _("Revisar e enviar"), "icone": "send"})

	pedida = (frappe.form_dict.get("parte") or "").strip()
	chaves = [p["chave"] for p in partes]
	if not projeto_name:
		parte_atual = "dados_gerais"
	elif pedida in chaves:
		parte_atual = pedida
	else:
		parte_atual = "ajustes" if abertos else "dados_gerais"

	pessoas = ctx["pessoas"] or {}
	coordenacao = pessoas.get("coordenacao") or {}
	titulo = (pj.get("nome_do_projeto") or "").strip()

	context.title = _("Editar termo de abertura") if projeto_name else _("Novo projeto")
	context.titulo_pagina = context.title
	context.projeto_name = projeto_name
	context.titulo_projeto = titulo
	context.partes = partes
	context.parte_atual = parte_atual
	context.ajustes = ajustes
	context.ajustes_abertos = len(abertos)
	context.ods = ctx["ods"]
	context.ods_marcados = {row.get("ods") for row in pj.get("ods") or []}
	context.pj = pj
	context.coordenacao = coordenacao
	context.iniciais = _iniciais
	context.aprovacao = ctx["aprovacao"]
	context.avaliacao_tap = pj.get("avaliacao_tap") or ""
	context.url_projeto = ctx.get("url_projeto") or ""
	context.periodo = {"start": _iso(pj.get("data_de_inicio")), "end": _iso(pj.get("data_de_termino"))}
	context.cronograma = [
		{**row, "inicio": _iso(row.get("data_inicio")), "fim": _iso(row.get("data_termino"))}
		for row in pj.get("cronograma") or []
	]
	faltam = sum(1 for p in partes if "ok" in p and not p["ok"])
	context.pode_enviar = bool(projeto_name) and faltam == 0 and not abertos
	context.faltam = faltam

	# Estado que o JS precisa para montar e gravar as partes. "<" escapado: vai dentro de <script>.
	dados = {
		"projeto": projeto_name,
		"parte": parte_atual,
		"ordem": chaves,
		"coordenacao": {
			"docname": coordenacao.get("associado") or "",
			"nome": coordenacao.get("nome") or "",
		},
		"pessoas": pessoas,
		"aprovacao": ctx["aprovacao"],
		"checklist": ctx["checklist"],
		"ajustes_abertos": len(abertos),
		"periodo": context.periodo,
		"tap_gerando": context.avaliacao_tap == "Gerando avaliação...",
		"tem_projeto": cint(bool(projeto_name)),
	}
	context.dados_js = json.dumps(dados, default=str).replace("<", "\\u003c")

	if projeto_name:
		context.portal_breadcrumbs = [
			{"label": "Projetos", "url": "/projetos/visao_geral"},
			{"label": titulo or projeto_name, "url": url_projeto(projeto_name)},
			{"label": _("Editar termo de abertura")},
		]
	else:
		context.portal_breadcrumbs = [
			{"label": "Projetos", "url": "/projetos/visao_geral"},
			{"label": _("Novo projeto")},
		]
	return context
