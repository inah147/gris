"""Leitura das páginas do módulo de Projetos no portal.

- `get_projeto_pagina_data`: a casa do projeto, em qualquer status. O servidor decide
  a fase, o próximo passo de quem está olhando, o que cada um pode fazer e quais
  abas aparecem; a página só desenha.
- `listar_projetos` e `pendencias_do_usuario`: a entrada "Projetos" (quadro/lista e
  "Precisa da sua atenção"), montadas em consultas agregadas.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, date_diff, getdate, nowdate

from gris.gestao_de_projetos.doctype.projeto import projeto as P

from .rotas import (
	ETAPAS_DO_QUADRO,
	PAPEL_APADRINHA,
	PAPEL_APROVA,
	PAPEL_COORDENA,
	PAPEL_EQUIPE,
	TOM_DA_ETAPA,
	papel_principal,
	projetos_do_usuario,
	rotulo_status,
	url_edicao,
	url_projeto,
)

TRACO = "\u2013"  # travessão entre os meses do período
TAREFA_FEITA = {"Concluido", "Cancelado"}
TAREFA_ATRASADA = "Atrasado"

#: Fases da linha do ciclo na página. "Aprovado" ainda não começou a execução, mas
#: a aprovação já terminou: a fase atual é a Execução (por começar).
FASES = ["rascunho", "aprovacao", "execucao", "encerramento", "concluido"]

ROTULO_PAPEL = {
	PAPEL_COORDENA: "Você coordena",
	PAPEL_APADRINHA: "Você apadrinha",
	PAPEL_APROVA: "Você aprova",
	PAPEL_EQUIPE: "Você está na equipe",
}


# ---------------------------------------------------------------------------
# Casa do projeto
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_projeto_pagina_data(projeto_name: str) -> dict[str, Any]:
	user = P._require_project_read_access()
	if not projeto_name:
		frappe.throw(_("Projeto não informado."))

	doc = frappe.get_doc("Projeto", projeto_name)
	if not doc.has_permission("read"):
		frappe.throw(_("Você não tem permissão para ver este projeto."), frappe.PermissionError)

	avaliacao_doc = P._get_avaliacao_for_projeto(doc.name)
	encerramento = P._situacao_encerramento(doc.name, avaliacao_doc)
	aprovacao = P._serialize_pipeline(doc, user)
	eventos = _eventos_do_projeto(doc.name)
	tarefas = _resumo_tarefas(doc.get("board_tarefas"))
	permissoes = _permissoes(user, doc, aprovacao, avaliacao_doc)
	etapa = _etapa_ui(doc.status, avaliacao_doc)
	abas = _abas(doc, avaliacao_doc, tarefas)

	return {
		"projeto": P._serialize_projeto(doc),
		"status_label": rotulo_status(doc.status),
		"tom": TOM_DA_ETAPA.get(doc.status, "neutro"),
		"etapa": etapa,
		"fase": _indice_da_fase(etapa),
		"aprovacao": aprovacao,
		"permissoes": permissoes,
		"proximo_passo": _proximo_passo(doc, etapa, permissoes, aprovacao, encerramento, tarefas, eventos),
		"encerramento": encerramento,
		"tarefas": tarefas,
		"abas": abas,
		"aba_padrao": _aba_padrao(etapa, abas),
		"historico": _historico(doc, eventos),
		"url_edicao": url_edicao(doc.name),
		"avaliacao": P._serialize_avaliacao(avaliacao_doc) if avaliacao_doc else None,
		"responsavel_options": P._get_responsavel_options(doc),
		# Listas de associados e responsáveis só para quem pode mudar a equipe.
		"opcoes_de_pessoa": _opcoes_de_pessoa() if permissoes["pode_editar_execucao"] else None,
	}


def _opcoes_de_pessoa() -> dict[str, list[dict[str, str]]]:
	opcoes = P._get_selection_options()
	return {"associados": opcoes.get("associados") or [], "responsaveis": opcoes.get("responsaveis") or []}


def _etapa_ui(status: str, avaliacao_doc) -> str:
	if status == P.STATUS_EM_EXECUCAO:
		return "encerramento" if avaliacao_doc else "execucao"
	return {
		P.STATUS_RASCUNHO: "rascunho",
		P.STATUS_EM_APROVACAO: "aprovacao",
		P.STATUS_APROVADO: "aprovado",
		P.STATUS_CONCLUIDO: "concluido",
		P.STATUS_CANCELADO: "cancelado",
	}.get(status, "rascunho")


def _indice_da_fase(etapa: str) -> int:
	if etapa == "cancelado":
		return -1
	if etapa == "aprovado":
		return FASES.index("execucao")
	return FASES.index(etapa)


def _permissoes(user: str, doc, aprovacao: dict, avaliacao_doc) -> dict[str, bool]:
	roles = set(frappe.get_roles(user))
	editor = bool({"Editor de projetos", "System Manager"} & roles)
	pode_escrever = editor and bool(doc.has_permission("write"))
	coordena = P._is_user_coordinator(user, doc)
	# Editor ativo e envolvido: a mesma regra dos endpoints de execução.
	contexto = P._can_user_edit_project_execution_context(user, doc) and pode_escrever
	status = doc.status

	return {
		"pode_editar_termo": pode_escrever and status == P.STATUS_RASCUNHO,
		"pode_resolver_ajustes": editor and coordena and status == P.STATUS_RASCUNHO,
		"pode_decidir": status == P.STATUS_EM_APROVACAO and bool(aprovacao.get("can_decide")),
		"pode_iniciar": contexto and status == P.STATUS_APROVADO,
		"pode_editar_execucao": contexto and status == P.STATUS_EM_EXECUCAO,
		"pode_encerrar": contexto and coordena and status == P.STATUS_EM_EXECUCAO and not avaliacao_doc,
		"pode_concluir": contexto and status == P.STATUS_EM_EXECUCAO,
		"pode_editar_avaliacao_geral": contexto
		and bool(avaliacao_doc)
		and status in P.STATUS_AVALIACAO_GERAL_EDITAVEL,
		"pode_reenviar_convites": contexto
		and coordena
		and bool(avaliacao_doc)
		and status == P.STATUS_EM_EXECUCAO,
		"pode_cancelar": contexto
		and status in {P.STATUS_EM_APROVACAO, P.STATUS_APROVADO, P.STATUS_EM_EXECUCAO},
		"coordena": coordena,
		"envolvido": P._is_user_involved_in_project(user, doc),
	}


def _abas(doc, avaliacao_doc, tarefas: dict) -> list[str]:
	abas = ["resumo"]
	executou = doc.status in {P.STATUS_EM_EXECUCAO, P.STATUS_CONCLUIDO} or (
		doc.status == P.STATUS_CANCELADO and (tarefas["total"] or doc.get("reunioes"))
	)
	if executou:
		abas += ["tarefas", "reunioes"]
	abas.append("pessoas")
	if avaliacao_doc:
		abas.append("avaliacao")
	abas.append("historico")
	return abas


def _aba_padrao(etapa: str, abas: list[str]) -> str:
	preferida = {"execucao": "tarefas", "encerramento": "avaliacao"}.get(etapa, "resumo")
	return preferida if preferida in abas else "resumo"


def _resumo_tarefas(board: str | None) -> dict[str, Any]:
	vazio = {"total": 0, "concluidas": 0, "atrasadas": 0}
	if not board:
		return vazio
	hoje = getdate(nowdate())
	resumo = dict(vazio)
	for tarefa in frappe.get_all(
		"Gestao de Tarefas",
		filters={"board": board, "status": ["!=", "Cancelado"]},
		fields=["status", "prazo"],
		limit_page_length=0,
	):
		resumo["total"] += 1
		if tarefa.status in TAREFA_FEITA:
			resumo["concluidas"] += 1
		elif tarefa.status == TAREFA_ATRASADA or (tarefa.prazo and getdate(tarefa.prazo) < hoje):
			resumo["atrasadas"] += 1
	return resumo


def _proxima_reuniao(doc) -> dict[str, Any] | None:
	agora = frappe.utils.now_datetime()
	futuras = sorted(
		(
			row
			for row in doc.get("reunioes") or []
			if row.data_hora and frappe.utils.get_datetime(row.data_hora) >= agora
		),
		key=lambda row: frappe.utils.get_datetime(row.data_hora),
	)
	if not futuras:
		return None
	return {"data_hora": futuras[0].data_hora, "descricao": futuras[0].descricao or ""}


def _checklist_do_termo(doc) -> list[dict[str, Any]]:
	pendencias = P._coletar_pendencias_envio(doc)
	# As regras de aprovadores também barram o envio (cadastro sem contato, padrinho fora
	# da lista): sem isso o checklist diria "tudo pronto" e o envio falharia.
	try:
		P._assert_aprovadores_rules(doc)
	except frappe.ValidationError as erro:
		pendencias.append(P._pendencia("pessoas", frappe.utils.strip_html(str(erro)) or _("aprovadores")))
	finally:
		frappe.local.message_log = []
	por_secao: dict[str, list[str]] = {}
	for item in pendencias:
		por_secao.setdefault(item["secao"], []).append(item["detalhe"])
	return [
		{"secao": secao, "rotulo": rotulo, "ok": secao not in por_secao, "faltando": por_secao.get(secao, [])}
		for secao, rotulo in P.SECOES_TERMO
	]


def _ajustes_da_rodada(doc, eventos: list[dict]) -> list[dict[str, Any]]:
	"""Pedidos de ajuste da rodada atual: os abertos e os resolvidos depois do último envio."""
	ultimo_envio = max(
		(e["quando"] for e in eventos if e["tipo"] in (P.EVENTO_ENVIO, P.EVENTO_REENVIO)),
		default=None,
	)
	ajustes = []
	for row in P._serialize_review_rows(doc.get("comentarios_revisao_aprovacao") or []):
		if row.get("tipo_revisao") != P.REVIEW_TYPE_AJUSTE:
			continue
		recente = not ultimo_envio or (
			row.get("data_da_revisao") and frappe.utils.get_datetime(row["data_da_revisao"]) >= ultimo_envio
		)
		if not row.get("resolvido") or recente:
			ajustes.append(
				{
					"name": row.get("name"),
					"aprovador": row.get("aprovador_label") or "",
					"etapa": row.get("etapa_label") or "",
					"data": row.get("data_da_revisao"),
					"comentarios": row.get("comentarios") or "",
					"resolvido": bool(row.get("resolvido")),
				}
			)
	return ajustes


def _proximo_passo(
	doc,
	etapa: str,
	permissoes: dict,
	aprovacao: dict,
	encerramento: dict,
	tarefas: dict,
	eventos: list[dict],
) -> dict[str, Any]:
	"""O que esta pessoa tem a fazer agora (`tipo`) e os dados para dizer isso."""
	atual = next((s for s in aprovacao.get("stages") or [] if s.get("is_current")), None)

	if etapa == "rascunho":
		ajustes = _ajustes_da_rodada(doc, eventos)
		abertos = [a for a in ajustes if not a["resolvido"]]
		if abertos or ajustes:
			tipo = (
				"ajustes"
				if permissoes["pode_resolver_ajustes"] or permissoes["pode_editar_termo"]
				else "ajustes_consulta"
			)
			return {"tipo": tipo, "ajustes": ajustes, "abertos": len(abertos)}
		if not permissoes["pode_editar_termo"]:
			return {"tipo": "rascunho_consulta"}
		checklist = _checklist_do_termo(doc)
		faltam = sum(1 for item in checklist if not item["ok"])
		return {"tipo": "termo", "checklist": checklist, "faltam": faltam, "pode_enviar": faltam == 0}

	if etapa == "aprovacao":
		base = {
			"etapa": (atual or {}).get("label") or "",
			"etapas": aprovacao.get("stages") or [],
			"aguardando": [a["label"] for a in (atual or {}).get("approvers") or [] if not a.get("aprovou")],
		}
		if permissoes["pode_decidir"]:
			return {"tipo": "decidir", **base}
		return {"tipo": "aguardar_aprovacao", **base}

	if etapa == "aprovado":
		return {"tipo": "iniciar" if permissoes["pode_iniciar"] else "aprovado_consulta"}

	if etapa == "execucao":
		termino = doc.get("data_de_termino")
		prazo_passou = bool(termino and getdate(termino) < getdate(nowdate()))
		return {
			"tipo": "execucao",
			"tarefas": tarefas,
			"proxima_reuniao": _proxima_reuniao(doc),
			"prazo_passou": prazo_passou,
			"termino": termino,
			"pode_encerrar": permissoes["pode_encerrar"],
		}

	if etapa == "encerramento":
		return {"tipo": "encerramento", **encerramento, "pode_concluir": permissoes["pode_concluir"]}

	quando = _quando_do_evento(eventos, P.EVENTO_CONCLUSAO if etapa == "concluido" else P.EVENTO_CANCELAMENTO)
	return {
		"tipo": etapa,
		"quando": (quando or {}).get("quando") or doc.modified,
		"por": (quando or {}).get("por") or "",
		"geral_preenchida": encerramento.get("geral_preenchida"),
		"pode_editar_avaliacao_geral": permissoes["pode_editar_avaliacao_geral"],
	}


# ---------------------------------------------------------------------------
# Histórico
# ---------------------------------------------------------------------------


def _eventos_do_projeto(projeto_name: str) -> list[dict[str, Any]]:
	linhas = frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": "Projeto",
			"reference_name": projeto_name,
			"comment_type": "Info",
			"subject": ["like", f"{P.EVENTO_PREFIXO}%"],
		},
		fields=["subject", "content", "comment_by", "creation"],
		order_by="creation desc",
		limit_page_length=0,
	)
	return [
		{
			"tipo": (linha.subject or "")[len(P.EVENTO_PREFIXO) :],
			"texto": linha.content or "",
			"por": linha.comment_by or "",
			"quando": linha.creation,
		}
		for linha in linhas
	]


def _quando_do_evento(eventos: list[dict], tipo: str) -> dict | None:
	return next((e for e in eventos if e["tipo"] == tipo), None)


def _historico(doc, eventos: list[dict]) -> list[dict[str, Any]]:
	"""Linha do tempo, do mais recente ao mais antigo.

	Os eventos gravados (Comment) são a fonte. Projetos de antes do redesign não têm
	eventos: para eles, as linhas de revisão que restaram contam a história até ali.
	"""
	itens = [dict(e) for e in eventos]
	primeiro_evento = min((e["quando"] for e in eventos), default=None)

	for row in P._serialize_review_rows(doc.get("comentarios_revisao_aprovacao") or []):
		data = row.get("data_da_revisao")
		if not data or (primeiro_evento and frappe.utils.get_datetime(data) >= primeiro_evento):
			continue
		ajuste = row.get("tipo_revisao") == P.REVIEW_TYPE_AJUSTE
		itens.append(
			{
				"tipo": P.EVENTO_AJUSTES if ajuste else P.EVENTO_APROVACAO_ETAPA,
				"texto": (
					_("{0} pediu ajustes na etapa {1}: {2}") if ajuste else _("{0} aprovou a etapa {1}")
				).format(
					row.get("aprovador_label") or "",
					row.get("etapa_label") or "",
					row.get("comentarios") or "",
				),
				"por": row.get("aprovador_label") or "",
				"quando": data,
			}
		)

	itens.append(
		{
			"tipo": "criacao",
			"texto": _("Termo de abertura criado"),
			"por": frappe.utils.get_fullname(doc.owner),
			"quando": doc.creation,
		}
	)
	itens.sort(key=lambda item: frappe.utils.get_datetime(item["quando"]), reverse=True)
	return itens


# ---------------------------------------------------------------------------
# Entrada "Projetos"
# ---------------------------------------------------------------------------


def _periodo(inicio, termino) -> str:
	meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
	if not inicio and not termino:
		return ""
	a = getdate(inicio or termino)
	b = getdate(termino or inicio)
	if (a.year, a.month) == (b.year, b.month):
		return f"{meses[a.month - 1]}/{a.year}"
	if a.year == b.year:
		return f"{meses[a.month - 1]}{TRACO}{meses[b.month - 1]}/{b.year}"
	return f"{meses[a.month - 1]}/{a.year}{TRACO}{meses[b.month - 1]}/{b.year}"


def _data_curta(valor) -> str:
	return getdate(valor).strftime("%d/%m") if valor else ""


def _carregar_contexto(user: str, nomes: list[str], projetos: list) -> dict[str, Any]:
	"""Tudo o que os cartões e as pendências precisam, em poucas consultas."""
	filtro_filho = {"parenttype": "Projeto", "parent": ["in", nomes]}
	envolvidos = frappe.get_all(
		"Envolvido no Projeto",
		filters=filtro_filho,
		fields=["parent", "nome", "associado", "coordenador"],
		limit_page_length=0,
	)
	revisoes = frappe.get_all(
		"Comentario Revisao Projeto",
		filters=filtro_filho,
		fields=["parent", "tipo_revisao", "resolvido", "data_da_revisao"],
		limit_page_length=0,
	)
	boards = [p.board_tarefas for p in projetos if p.board_tarefas]
	tarefas = (
		frappe.get_all(
			"Gestao de Tarefas",
			filters={"board": ["in", boards], "status": ["!=", "Cancelado"]},
			fields=["board", "status", "prazo", "responsavel"],
			limit_page_length=0,
		)
		if boards
		else []
	)
	avaliacoes = frappe.get_all(
		"Avaliacao de Projeto",
		filters={"projeto": ["in", nomes]},
		fields=["name", "projeto", *P.AVALIACAO_GERAL_TEXT_FIELDS],
		limit_page_length=0,
	)
	return {
		"envolvidos": envolvidos,
		"revisoes": revisoes,
		"tarefas": tarefas,
		"avaliacoes": {a.projeto: a for a in avaliacoes},
	}


def _aprovacao_resumida(projeto_name: str, user_keys: set[str]) -> dict[str, Any]:
	"""Etapa atual de um projeto em aprovação e se é a vez de quem está olhando.

	Carrega o documento: a regra das etapas (aprovadores obrigatórios, ordem) vive no
	controller e não deve ser refeita aqui. São poucos projetos em aprovação por vez.
	"""
	doc = frappe.get_doc("Projeto", projeto_name)
	pipeline = P._build_approval_pipeline(doc)
	atual = P._get_current_approval_stage(doc, pipeline)
	if not atual:
		return {"indice": len(pipeline), "total": len(pipeline), "rotulo": "", "sua_vez": False}
	aprovados = P._get_approved_keys_by_stage(doc).get(atual.get("key") or "", set())
	minha = {a.get("key") for a in atual.get("approvers") or []} & user_keys
	envio = (
		frappe.db.get_value(
			"Comment",
			{
				"reference_doctype": "Projeto",
				"reference_name": projeto_name,
				"comment_type": "Info",
				"subject": ["in", [P.EVENTO_PREFIXO + P.EVENTO_ENVIO, P.EVENTO_PREFIXO + P.EVENTO_REENVIO]],
			},
			"creation",
			order_by="creation desc",
		)
		or doc.modified
	)
	return {
		"indice": pipeline.index(atual) + 1,
		"total": len(pipeline),
		"rotulo": atual.get("label") or "",
		"sua_vez": bool(minha - aprovados),
		"desde": envio,
	}


def listar_projetos(user: str) -> dict[str, Any]:
	"""Cartões da entrada e pendências de quem está logado. Usado pelo `get_context`."""
	projetos = frappe.get_list(
		"Projeto",
		fields=[
			"name",
			"nome_do_projeto",
			"status",
			"coordenador",
			"data_de_inicio",
			"data_de_termino",
			"board_tarefas",
			"modified",
		],
		order_by="modified desc",
		limit_page_length=0,
	)
	if not projetos:
		return {"projetos": [], "pendencias": []}

	nomes = [p.name for p in projetos]
	ctx = _carregar_contexto(user, nomes, projetos)
	meus = projetos_do_usuario(user)
	user_keys = P._get_user_approver_keys(user)
	hoje = getdate(nowdate())

	coordenacao = {e.parent: e.nome for e in ctx["envolvidos"] if cint(e.coordenador) and e.nome}
	sem_nome = {p.coordenador for p in projetos if p.name not in coordenacao and p.coordenador}
	nomes_associados = P._resolve_associado_names(list(sem_nome)) if sem_nome else {}

	ajustes_abertos: dict[str, int] = {}
	aprovado_em: dict[str, Any] = {}
	for rev in ctx["revisoes"]:
		if rev.tipo_revisao == P.REVIEW_TYPE_AJUSTE and not cint(rev.resolvido):
			ajustes_abertos[rev.parent] = ajustes_abertos.get(rev.parent, 0) + 1
		if rev.tipo_revisao == P.REVIEW_TYPE_APROVACAO and rev.data_da_revisao:
			aprovado_em[rev.parent] = max(
				aprovado_em.get(rev.parent) or rev.data_da_revisao, rev.data_da_revisao
			)

	por_board: dict[str, dict[str, int]] = {}
	minhas_atrasadas: dict[str, int] = {}
	for t in ctx["tarefas"]:
		r = por_board.setdefault(t.board, {"total": 0, "concluidas": 0, "atrasadas": 0})
		r["total"] += 1
		atrasada = t.status not in TAREFA_FEITA and (
			t.status == TAREFA_ATRASADA or (t.prazo and getdate(t.prazo) < hoje)
		)
		if t.status in TAREFA_FEITA:
			r["concluidas"] += 1
		elif atrasada:
			r["atrasadas"] += 1
		if atrasada and t.responsavel == user:
			minhas_atrasadas[t.board] = minhas_atrasadas.get(t.board, 0) + 1

	cartoes: list[dict[str, Any]] = []
	pendencias: list[dict[str, Any]] = []
	for p in projetos:
		papeis = meus.get(p.name, set())
		coordena = PAPEL_COORDENA in papeis
		titulo = p.nome_do_projeto or p.name
		sub, tom_sub, sua_vez = "", "", False

		if p.status == P.STATUS_RASCUNHO:
			n = ajustes_abertos.get(p.name, 0)
			if n:
				sub, tom_sub = (
					(_("1 ajuste pedido") if n == 1 else _("{0} ajustes pedidos").format(n)),
					"vermelho",
				)
				sua_vez = coordena
				if coordena:
					pendencias.append(
						{
							"tom": "vermelho",
							"titulo": _("Ajustes pedidos em “{0}”").format(titulo),
							"detalhe": _("{0} para resolver antes de reenviar").format(sub),
							"url": url_projeto(p.name),
						}
					)
			else:
				dias = date_diff(nowdate(), p.modified)
				sub = _("Editado hoje") if dias <= 0 else _("Editado há {0} dias").format(dias)
		elif p.status == P.STATUS_EM_APROVACAO:
			etapa = _aprovacao_resumida(p.name, user_keys)
			sub = _("Etapa {0} de {1} · {2}").format(etapa["indice"], etapa["total"], etapa["rotulo"])
			sua_vez = etapa["sua_vez"]
			if sua_vez:
				dias = max(date_diff(nowdate(), etapa["desde"]), 0)
				pendencias.append(
					{
						"tom": "ambar",
						"titulo": _("Aprovar “{0}”").format(titulo),
						"detalhe": _("Etapa {0} · aguardando há {1} dias").format(etapa["rotulo"], dias)
						if dias
						else _("Etapa {0} · chegou hoje").format(etapa["rotulo"]),
						"url": url_projeto(p.name),
					}
				)
		elif p.status == P.STATUS_APROVADO:
			sub = _("Aprovado em {0} · aguardando início").format(_data_curta(aprovado_em.get(p.name)))
		elif p.status == P.STATUS_EM_EXECUCAO:
			r = por_board.get(p.board_tarefas, {"total": 0, "concluidas": 0, "atrasadas": 0})
			avaliacao = ctx["avaliacoes"].get(p.name)
			terminou = p.data_de_termino and getdate(p.data_de_termino) < hoje
			if avaliacao:
				sub, tom_sub = _("Encerrando · avaliação em andamento"), "ambar"
				geral = any((avaliacao.get(c) or "").strip() for c in P.AVALIACAO_GERAL_TEXT_FIELDS)
				if coordena and not geral:
					sua_vez = True
					pendencias.append(
						{
							"tom": "ambar",
							"titulo": _("Preencher a avaliação geral de “{0}”").format(titulo),
							"detalhe": _("Último passo antes de concluir"),
							"url": url_projeto(p.name) + "&aba=avaliacao",
						}
					)
			elif terminou:
				sub, tom_sub = _("Terminou em {0} · encerrar").format(_data_curta(p.data_de_termino)), "ambar"
				if coordena:
					sua_vez = True
					pendencias.append(
						{
							"tom": "ambar",
							"titulo": _("Encerrar “{0}”").format(titulo),
							"detalhe": _("O prazo terminou em {0}").format(_data_curta(p.data_de_termino)),
							"url": url_projeto(p.name),
						}
					)
			elif r["total"]:
				sub = _("{0} de {1} tarefas").format(r["concluidas"], r["total"])
				if r["atrasadas"]:
					sub += " · " + (
						_("1 atrasada") if r["atrasadas"] == 1 else _("{0} atrasadas").format(r["atrasadas"])
					)
					tom_sub = "vermelho"
			else:
				sub = _("Nenhuma tarefa ainda")
			minhas = minhas_atrasadas.get(p.board_tarefas, 0)
			if minhas:
				pendencias.append(
					{
						"tom": "vermelho",
						"titulo": (
							_("1 tarefa sua atrasada em “{0}”")
							if minhas == 1
							else _("{0} tarefas suas atrasadas em “{1}”")
						).format(*([titulo] if minhas == 1 else [minhas, titulo])),
						"detalhe": _("Abra o quadro do projeto"),
						"url": url_projeto(p.name) + "&aba=tarefas",
					}
				)
		elif p.status in (P.STATUS_CONCLUIDO, P.STATUS_CANCELADO):
			verbo = _("Concluído em {0}") if p.status == P.STATUS_CONCLUIDO else _("Cancelado em {0}")
			sub = verbo.format(getdate(p.modified).strftime("%d/%m/%Y"))

		papel = papel_principal(papeis)
		cartoes.append(
			{
				"name": p.name,
				"titulo": titulo,
				"status": p.status,
				"status_label": rotulo_status(p.status),
				"tom": TOM_DA_ETAPA.get(p.status, "neutro"),
				"coordenacao": coordenacao.get(p.name) or nomes_associados.get(p.coordenador) or "",
				"periodo": _periodo(p.data_de_inicio, p.data_de_termino),
				"andamento": sub,
				"tom_andamento": tom_sub,
				"meu": bool(papeis),
				"papel": ROTULO_PAPEL.get(papel, ""),
				"sua_vez": sua_vez,
				"url": url_projeto(p.name),
			}
		)

	pendencias += _minhas_avaliacoes_pendentes(user)
	return {"projetos": cartoes, "pendencias": pendencias}


def _minhas_avaliacoes_pendentes(user: str) -> list[dict[str, Any]]:
	"""Convites de avaliação individual ainda sem resposta para esta pessoa."""
	emails = {user} | {
		(a.get("email") or "").strip() for a in P._get_user_associados(user) if (a.get("email") or "").strip()
	}
	linhas = frappe.get_all(
		"Avaliacao Individual Projeto",
		filters={
			"email": ["in", list(emails)],
			"avaliacao_concluida": 0,
			"parenttype": "Avaliacao de Projeto",
		},
		fields=["parent", "token"],
		limit_page_length=0,
	)
	if not linhas:
		return []
	avaliacoes = {
		a.name: a.projeto
		for a in frappe.get_all(
			"Avaliacao de Projeto",
			filters={"name": ["in", list({linha.parent for linha in linhas})]},
			fields=["name", "projeto"],
		)
	}
	titulos = {
		p.name: p.nome_do_projeto or p.name
		for p in frappe.get_all(
			"Projeto",
			filters={"name": ["in", list(set(avaliacoes.values()))], "status": ["!=", P.STATUS_CANCELADO]},
			fields=["name", "nome_do_projeto"],
		)
	}
	return [
		{
			"tom": "ambar",
			"titulo": _("Responder a avaliação de “{0}”").format(titulos[avaliacoes[linha.parent]]),
			"detalhe": _("Leva uns 3 minutos"),
			"url": f"/projetos/avaliacao_individual?token={linha.token}",
		}
		for linha in linhas
		if avaliacoes.get(linha.parent) in titulos
	]


def colunas_do_quadro(incluir_cancelados: bool = True) -> list[dict[str, str]]:
	etapas = [*ETAPAS_DO_QUADRO, *([P.STATUS_CANCELADO] if incluir_cancelados else [])]
	return [{"status": s, "rotulo": rotulo_status(s), "tom": TOM_DA_ETAPA[s]} for s in etapas]
