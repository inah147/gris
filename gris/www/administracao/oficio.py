"""Ofício: /administracao/oficios/<oficio> e /administracao/oficios/novo.

Regra em hooks.website_route_rules. Três vistas na mesma página:

- ``novo`` sem ``modelo``: escolha do modelo (``?atividade=`` já vincula a atividade);
- rascunho ou em revisão (ou ``novo?modelo=``): elaboração, formulário + folha ao vivo;
- emitido, enviado ou cancelado: a folha congelada e as ações do ciclo.
"""

from urllib.parse import quote

import frappe
from frappe.utils import cint, cstr, escape_html

from gris.api.oficios import assistente, ciclo, permissoes
from gris.api.oficios.destinatario import OPCOES_DE_TRATAMENTO
from gris.api.oficios.modelos import APRESENTACOES, POR_CHAVE
from gris.api.portal_access import enrich_context

no_cache = 1


def get_context(context):
	nome = cstr(frappe.form_dict.get("oficio")).strip() or "novo"
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ciclo.ROTA}/{nome}"
		raise frappe.Redirect

	permissoes.exigir_oficios()
	context.active_link = ciclo.ROTA
	enrich_context(context, ciclo.ROTA)
	context.access_denied = False

	atividade_pedida = cstr(frappe.form_dict.get("atividade")).strip()
	if atividade_pedida and not (
		frappe.db.exists("Calendario", atividade_pedida) and permissoes.pode_mexer(atividade_pedida)
	):
		atividade_pedida = ""
	modelo_pedido = cstr(frappe.form_dict.get("modelo")).strip()

	doc = None
	if nome != "novo":
		doc = ciclo.carregar(nome)
		estado = ciclo.estado(doc)
		vista = "emitido" if estado["congelado"] else "elaborar"
	elif modelo_pedido in POR_CHAVE:
		rascunho = ciclo.normalizar(
			{"modelo": modelo_pedido, "atividade": atividade_pedida}, ciclo.rascunho_vazio(modelo_pedido)
		)
		estado = ciclo.estado(None, rascunho)
		vista = "elaborar"
	else:
		estado = None
		vista = "escolher"

	context.vista = vista
	context.estado = estado
	context.atividade_pedida = atividade_pedida
	context.titulo_atividade_pedida = (
		cstr(frappe.db.get_value("Calendario", atividade_pedida, "atividade")) if atividade_pedida else ""
	)
	context.catalogo = ciclo.catalogo_de_modelos()
	context.sem_atividade_permitido = permissoes.pode_criar_sem_atividade()

	if vista == "escolher":
		titulo = "Novo ofício"
	elif vista == "emitido":
		titulo = estado["titulo"]
	else:
		titulo = (
			"Novo ofício" if not doc else (f"Ofício nº {doc.numero}" if doc.numero else "Rascunho de ofício")
		)
	context.title = titulo
	context.titulo = titulo

	if vista == "elaborar":
		rascunho = estado["rascunho"]
		# O select do design system imprime o rótulo como HTML: nomes vindos do banco escapados.
		context.atividades = [
			*([{"value": "", "label": "Sem atividade"}] if context.sem_atividade_permitido else []),
			*(
				{"value": a["value"], "label": escape_html(a["label"])}
				for a in ciclo.atividades_para_oficio(rascunho.get("atividade") or None)
			),
		]
		context.modelos_items = [
			{
				"type": "group",
				"label": cat["titulo"],
				"items": [{"value": m["chave"], "label": m["titulo"]} for m in cat["modelos"]],
			}
			for cat in context.catalogo
		]
		context.tratamentos = [{"value": t, "label": t or "Sem pronome"} for t in OPCOES_DE_TRATAMENTO]
		config = ciclo.configuracao()
		context.apresentacoes = [
			{
				"valor": a,
				"rotulo": {"Completa": "Completa", "Resumida": "Resumida", "Sem": "Sem apresentação"}[a],
				"texto": cstr(config.get(f"apresentacao_{a.lower()}")) if a != "Sem" else "",
			}
			for a in APRESENTACOES
		]
		context.opcoes_signatarios = ciclo.opcoes_de_signatarios()
		context.signatarios_items = [
			{"value": "", "label": "Adicionar signatário…"},
			*(
				{
					"value": s["associado"],
					"label": escape_html(s["nome"] + (f" · {s['cargo']}" if s["cargo"] else "")),
				}
				for s in context.opcoes_signatarios
			),
		]
		context.exigir_revisao = cint(config.get("exigir_revisao"))
		# Assistente de IA: só com acesso à IA e o assistant "oficio" configurado; sem isso,
		# o menu nem entra na página. Não é `assistente`: esse nome é do chat do portal, que o
		# update_website_context grava depois do get_context.
		context.assistente_oficio = assistente.para_a_tela()
		# Tudo o que o oficio.js precisa para redesenhar a tela a cada `montar`.
		context.dados = {
			# Sem a folha: ela já vem no HTML, e o JS só a troca pelas respostas da API.
			"estado": {k: v for k, v in estado.items() if k != "folha"},
			"rota": ciclo.ROTA,
			"apresentacoes": context.apresentacoes,
			"modelos": {m["chave"]: m for cat in context.catalogo for m in cat["modelos"]},
			"signatarios": context.opcoes_signatarios,
			"limite_signatarios": ciclo.LIMITE_SIGNATARIOS,
			"limite_anexo": ciclo.LIMITE_ANEXO,
			"extensoes": sorted(ciclo.EXTENSOES_DE_ANEXO),
			"assistente": context.assistente_oficio,
		}
	elif vista == "emitido":
		context.dados = {
			"estado": {
				k: estado[k] for k in ("oficio", "status", "url", "acoes", "google_doc_url", "baixar")
			},
			"rota": ciclo.ROTA,
		}

	# Vindo da aba Ofícios da atividade (``?atividade=``), a trilha volta para ela.
	atividade_do_oficio = (estado or {}).get("atividade", {}).get("name") if estado else atividade_pedida
	if atividade_pedida and atividade_pedida == (atividade_do_oficio or atividade_pedida):
		volta = {
			"label": context.titulo_atividade_pedida or "Atividade",
			"url": f"/calendario/atividades/{quote(atividade_pedida)}?aba=oficios",
		}
	else:
		volta = {"label": "Ofícios", "url": ciclo.ROTA}
	context.portal_breadcrumbs = [volta, {"label": titulo, "url": None}]
	return context
