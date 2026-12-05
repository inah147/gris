"""Termo de abertura escrito em partes (página /projetos/cadastrar_novo_projeto).

Cada parte grava sozinha (`salvar_parte_do_termo`), sem mandar o formulário inteiro:
o `_apply_portal_payload` do controller remonta a equipe a partir dos campos antigos
quando `envolvidos` não vem no payload, e uma gravação parcial apagaria as pessoas.
A parte "pessoas" recebe só o que a pessoa escolhe (padrinho, equipe, aprovadores a
mais); quem aprova por regra (padrinho, chefe de seção, Diretoria) é montado aqui com
as regras do controller.
"""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from gris.gestao_de_projetos.doctype.projeto import projeto as P

from .ods import imagem_ods
from .pagina import _ajustes_da_rodada, _checklist_do_termo, _eventos_do_projeto
from .rotas import url_projeto

PARTES = [
	("dados_gerais", "Dados gerais", "file-text"),
	("pessoas", "Pessoas e aprovadores", "users"),
	("sobre", "Sobre o projeto", "message-square-text"),
	("objetivos", "Objetivos", "target"),
	("impacto", "Impacto e ODS", "sparkles"),
	("cronograma", "Cronograma", "calendar-days"),
	("recursos", "Recursos", "package"),
	("riscos", "Riscos", "shield-check"),
]

CAMPOS_SIMPLES = {
	"sobre": ["justificativa", "alinhamento_com_escotismo"],
	"impacto": ["competencias", "especialidade"],
	"revisao": ["observacoes_e_comentarios"],
}
TABELAS = {
	"objetivos": ("objetivos", ["objetivo", "metrica_de_sucesso"]),
	"cronograma": ("cronograma", ["data_inicio", "data_termino", "tarefa"]),
	"recursos": ("recursos", ["recurso"]),
	"riscos": ("riscos", ["risco", "mitigacao"]),
}
ROTULO_ORIGEM = {
	P.APPROVER_ORIGIN_PADRINHO: "Padrinho ou orientador",
	P.APPROVER_ORIGIN_CHEFE_SECAO: "Chefe de seção",
	P.APPROVER_ORIGIN_DIRETOR: "Diretoria",
	P.APPROVER_ORIGIN_MANUAL: "Aprova",
}


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------


def contexto_do_termo(projeto_name: str | None) -> dict[str, Any]:
	"""Tudo o que a página mostra. Sem projeto: só a parte 1 (o rascunho nasce nela)."""
	ods = frappe.get_all(
		"ODS Projeto", fields=["name", "codigo", "titulo"], order_by="codigo asc", limit_page_length=0
	)
	for o in ods:
		o.imagem = imagem_ods(o.name)
	if not projeto_name:
		return {"projeto": None, "ods": ods, "checklist": [], "aprovacao": [], "ajustes": [], "pessoas": {}}

	doc = frappe.get_doc("Projeto", projeto_name)
	return {
		"projeto": P._serialize_projeto(doc),
		"ods": ods,
		**_estado(doc),
		"ajustes": _ajustes_da_rodada(doc, _eventos_do_projeto(doc.name)),
		"url_projeto": url_projeto(doc.name),
	}


def _estado(doc) -> dict[str, Any]:
	"""O que muda a cada gravação: checklist, aprovação e pessoas."""
	return {
		"checklist": _checklist_do_termo(doc),
		"aprovacao": _aprovacao(doc),
		"pessoas": _pessoas(doc),
	}


def _aprovacao(doc) -> list[dict[str, Any]]:
	etapas = []
	for etapa in P._build_approval_pipeline(doc):
		etapas.append(
			{
				"rotulo": etapa.get("label") or "",
				"aprovadores": [
					{
						"chave": a.get("key") or "",
						"tipo_pessoa": a.get("tipo_pessoa") or "",
						"docname": a.get("associado") or a.get("responsavel") or "",
						"nome": a.get("nome") or a.get("associado") or a.get("responsavel") or "",
						"regra": ROTULO_ORIGEM.get(a.get("origem_regra") or "", ""),
						"manual": (a.get("origem_regra") or "") == P.APPROVER_ORIGIN_MANUAL,
					}
					for a in etapa.get("approvers") or []
				],
			}
		)
	return etapas


def _pessoas(doc) -> dict[str, Any]:
	linhas = P._get_normalized_envolvidos(doc, strict=False, include_legacy=True)
	coordenacao = next((r for r in linhas if cint(r.get("coordenador"))), None)
	padrinho = next((r for r in linhas if cint(r.get("padrinho_orientador"))), None)
	resumo = lambda r: {  # noqa: E731
		"tipo_pessoa": r.get("tipo_pessoa") or "Outro",
		"associado": r.get("associado") or "",
		"responsavel": r.get("responsavel") or "",
		"nome": r.get("nome") or r.get("email") or "",
		"email": r.get("email") or "",
		"telefone": r.get("telefone") or "",
		"funcao": r.get("funcao") or "",
		"participa_avaliacao": 1 if cint(r.get("participa_avaliacao")) else 0,
	}
	equipe = [
		resumo(r)
		for r in linhas
		if not cint(r.get("aprovador"))
		and not cint(r.get("coordenador"))
		and not cint(r.get("padrinho_orientador"))
	]
	return {
		"coordenacao": resumo(coordenacao) if coordenacao else None,
		"padrinho": resumo(padrinho) if padrinho else None,
		"equipe": equipe,
	}


@frappe.whitelist()
def buscar_pessoas(texto: str, incluir_responsaveis: int = 1) -> dict[str, list[dict[str, str]]]:
	"""Associados e responsáveis pelo nome, para a busca única do termo."""
	P._require_project_editor_access()
	texto = (texto or "").strip()
	if len(texto) < 2:
		return {"associados": [], "responsaveis": []}
	termo = f"%{texto}%"
	associados = frappe.get_all(
		"Associado",
		filters={"nome_completo": ["like", termo]},
		fields=["name", "nome_completo", "categoria", "secao"],
		order_by="nome_completo asc",
		limit_page_length=8,
	)
	responsaveis = (
		frappe.get_all(
			"Responsavel",
			filters={"nome_completo": ["like", termo]},
			fields=["name", "nome_completo"],
			order_by="nome_completo asc",
			limit_page_length=6,
		)
		if cint(incluir_responsaveis)
		else []
	)
	return {
		"associados": [
			{
				"tipo_pessoa": "Associado",
				"docname": a.name,
				"nome": a.nome_completo or a.name,
				"detalhe": " · ".join(x for x in (a.categoria, a.secao) if x),
				"beneficiario": 1 if P._is_beneficiario_categoria(a.categoria) else 0,
			}
			for a in associados
		],
		"responsaveis": [
			{
				"tipo_pessoa": "Responsavel",
				"docname": r.name,
				"nome": r.nome_completo or r.name,
				"detalhe": "Responsável",
			}
			for r in responsaveis
		],
	}


# ---------------------------------------------------------------------------
# Gravação por parte
# ---------------------------------------------------------------------------


def _parse(dados: str | dict | None) -> dict[str, Any]:
	if isinstance(dados, dict):
		return dados
	try:
		valor = json.loads(dados or "{}")
	except json.JSONDecodeError:
		frappe.throw(_("Não deu para ler o que foi enviado."))
	if not isinstance(valor, dict):
		frappe.throw(_("Não deu para ler o que foi enviado."))
	return valor


def _texto(valor: Any) -> str:
	return valor.strip() if isinstance(valor, str) else ""


@frappe.whitelist()
def salvar_parte_do_termo(
	parte: str, dados: str | dict[str, Any], projeto_name: str | None = None
) -> dict[str, Any]:
	"""Grava uma parte do termo e devolve o checklist e a aprovação atualizados.

	Sem `projeto_name`, só a parte "dados_gerais" é aceita, com título e coordenação:
	é ela que cria o rascunho.
	"""
	P._require_project_editor_access()
	dados = _parse(dados)
	validas = {chave for chave, _r, _i in PARTES} | {"revisao"}
	if parte not in validas:
		frappe.throw(_("Parte do termo desconhecida."))

	if projeto_name:
		doc = frappe.get_doc("Projeto", projeto_name)
		if not doc.has_permission("write"):
			frappe.throw(_("Você não tem permissão para editar este projeto."), frappe.PermissionError)
		P._assert_termo_editavel(doc)
	else:
		if parte != "dados_gerais":
			frappe.throw(_("Comece pelos dados gerais: título e coordenação."))
		if not frappe.has_permission("Projeto", "create"):
			frappe.throw(_("Você não tem permissão para criar projetos."), frappe.PermissionError)
		doc = frappe.new_doc("Projeto")

	novo = doc.is_new()
	if parte == "dados_gerais":
		_aplicar_dados_gerais(doc, dados)
	elif parte == "pessoas":
		_aplicar_pessoas(doc, dados)
	elif parte in TABELAS or parte == "impacto":
		if parte in TABELAS:
			campo, colunas = TABELAS[parte]
			doc.set(campo, P._sanitize_rows(dados.get("linhas"), colunas))
		if parte == "impacto":
			doc.set("ods", [{"ods": o} for o in dados.get("ods") or [] if isinstance(o, str) and o])
	for campo in CAMPOS_SIMPLES.get(parte, []):
		if campo in dados:
			doc.set(campo, _texto(dados.get(campo)))

	doc.status = P.STATUS_RASCUNHO
	_gravar_rascunho(doc)
	if novo:
		# Diretoria (e chefe de seção, se a coordenação for jovem) entram por regra.
		P._bootstrap_aprovadores_if_empty(doc)
		_gravar_rascunho(doc)

	return {"ok": True, "name": doc.name, "salvo_em": str(now_datetime()), **_estado(doc)}


def _gravar_rascunho(doc) -> None:
	"""Rascunho grava pela metade: o que é obrigatório (ODS, por exemplo) só é cobrado no
	envio, pelo checklist (`_coletar_pendencias_envio`)."""
	doc.flags.portal_draft_save = True
	doc.flags.ignore_mandatory = True
	doc.save()


def _aplicar_dados_gerais(doc, dados: dict[str, Any]) -> None:
	titulo = _texto(dados.get("nome_do_projeto"))
	coordenador = _texto(dados.get("coordenador"))
	if not titulo or not coordenador:
		frappe.throw(_("Título e coordenação são obrigatórios para guardar o rascunho."))
	if not frappe.db.exists("Associado", coordenador):
		frappe.throw(_("Escolha a coordenação na lista de associados."))
	doc.nome_do_projeto = titulo
	doc.data_de_inicio = dados.get("data_de_inicio") or None
	doc.data_de_termino = dados.get("data_de_termino") or None

	if doc.is_new():
		linhas = [{"tipo_pessoa": P.APPROVER_TYPE_ASSOCIADO, "associado": coordenador, "coordenador": 1}]
		normalizadas = [r for r in (P._normalize_envolvido_row(x, strict=False) for x in linhas) if r]
		P._set_doc_envolvidos(doc, normalizadas)
		P._sync_legacy_people_from_envolvidos(doc, normalizadas)
		return

	atual = (doc.get("coordenador") or "").strip()
	if atual == coordenador:
		return
	# Troca de coordenação: a marca passa para a pessoa nova e o chefe de seção
	# (que depende da seção da coordenação) é recalculado.
	linhas = P._get_normalized_envolvidos(doc, strict=False, include_legacy=True)
	for linha in linhas:
		linha["coordenador"] = 0
	nova = next((r for r in linhas if (r.get("associado") or "") == coordenador), None)
	if nova:
		nova["coordenador"] = 1
	else:
		nova = P._normalize_envolvido_row(
			{"tipo_pessoa": P.APPROVER_TYPE_ASSOCIADO, "associado": coordenador, "coordenador": 1},
			strict=False,
		)
		linhas.insert(0, nova)
	P._set_doc_envolvidos(doc, linhas)
	P._sync_legacy_people_from_envolvidos(doc, linhas)
	_recompor_aprovadores(doc)


def _linha_de_pessoa(item: dict[str, Any]) -> dict[str, Any] | None:
	tipo = _texto(item.get("tipo_pessoa")) or "Outro"
	docname = _texto(item.get("docname")) or _texto(item.get("associado")) or _texto(item.get("responsavel"))
	linha = {
		"tipo_pessoa": tipo,
		"associado": docname if tipo == P.APPROVER_TYPE_ASSOCIADO else "",
		"responsavel": docname if tipo == P.APPROVER_TYPE_RESPONSAVEL else "",
		"nome": _texto(item.get("nome")),
		"email": _texto(item.get("email")),
		"telefone": _texto(item.get("telefone")),
		"funcao": _texto(item.get("funcao")),
		"participa_avaliacao": 1 if cint(item.get("participa_avaliacao", 1)) else 0,
	}
	return P._normalize_envolvido_row(linha, strict=False)


def _aplicar_pessoas(doc, dados: dict[str, Any]) -> None:
	anteriores = P._get_normalized_envolvidos(doc, strict=False, include_legacy=True)
	avaliacao_por_chave = {
		r.get("key"): cint(r.get("participa_avaliacao")) for r in anteriores if r.get("key")
	}
	coordenacao = next((r for r in anteriores if cint(r.get("coordenador"))), None)

	linhas: list[dict[str, Any]] = [dict(coordenacao)] if coordenacao else []
	padrinho = dados.get("padrinho")
	if isinstance(padrinho, dict) and (padrinho.get("docname") or "").strip():
		linha = _linha_de_pessoa({**padrinho, "participa_avaliacao": 1})
		if linha:
			linha["padrinho_orientador"] = 1
			linhas.append(linha)
	for item in dados.get("equipe") or []:
		if isinstance(item, dict):
			linha = _linha_de_pessoa(item)
			if linha:
				linhas.append(linha)

	extras = [
		P._normalize_aprovador_row(
			{
				"tipo_pessoa": _texto(e.get("tipo_pessoa")),
				"associado": _texto(e.get("docname"))
				if e.get("tipo_pessoa") == P.APPROVER_TYPE_ASSOCIADO
				else "",
				"responsavel": _texto(e.get("docname"))
				if e.get("tipo_pessoa") == P.APPROVER_TYPE_RESPONSAVEL
				else "",
				"origem_regra": P.APPROVER_ORIGIN_MANUAL,
				"permite_remover": 1,
			},
			strict=False,
		)
		for e in dados.get("aprovadores_extras") or []
		if isinstance(e, dict)
	]
	diretoria = [
		r
		for r in P._get_aprovadores_from_envolvidos(doc, strict=False)
		if r.get("origem_regra") == P.APPROVER_ORIGIN_DIRETOR
	]

	merged = P._merge_duplicate_envolvidos(linhas)
	P._set_doc_envolvidos(doc, merged)
	P._sync_legacy_people_from_envolvidos(doc, merged)
	_recompor_aprovadores(doc, diretoria=diretoria, extras=[e for e in extras if e])

	# Avaliação: vale o que veio da tela para a equipe; quem já estava mantém a escolha.
	pedido = {}
	for item in dados.get("equipe") or []:
		if isinstance(item, dict):
			linha = _linha_de_pessoa(item)
			if linha and linha.get("key"):
				pedido[linha["key"]] = linha["participa_avaliacao"]
	linhas_finais = P._get_normalized_envolvidos(doc, strict=False, include_legacy=True)
	for linha in linhas_finais:
		chave = linha.get("key")
		if chave in pedido:
			linha["participa_avaliacao"] = pedido[chave]
		elif chave in avaliacao_por_chave:
			linha["participa_avaliacao"] = avaliacao_por_chave[chave]
	P._set_doc_envolvidos(doc, linhas_finais)


def _recompor_aprovadores(doc, diretoria=None, extras=None) -> None:
	"""Padrinho, chefe de seção e Diretoria pelas regras; extras manuais por cima."""
	if diretoria is None:
		diretoria = [
			r
			for r in P._get_aprovadores_from_envolvidos(doc, strict=False)
			if r.get("origem_regra") == P.APPROVER_ORIGIN_DIRETOR
		]
	if extras is None:
		extras = [
			r
			for r in P._get_aprovadores_from_envolvidos(doc, strict=False)
			if r.get("origem_regra") == P.APPROVER_ORIGIN_MANUAL
		]
	aprovadores = P._get_mandatory_aprovadores(doc, strict=False) + list(diretoria) + list(extras)
	P._apply_approver_rows_to_envolvidos(doc, P._merge_duplicate_aprovadores(aprovadores))
