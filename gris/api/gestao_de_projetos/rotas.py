"""Rótulos, endereços e vínculos de pessoa com projeto, compartilhados pelas páginas.

Antes ficavam copiados em `www/projetos/visao_geral.py`, `meus_projetos.py` e
`projeto.py`, e cada status abria uma página diferente. Agora todo projeto mora em
um endereço só: `/projetos/projeto?projeto=<name>`.
"""

from __future__ import annotations

from urllib.parse import quote

import frappe
from frappe.utils import cint

from gris.gestao_de_projetos.doctype.projeto import projeto as P

STATUS_LABELS = {
	P.STATUS_RASCUNHO: "Rascunho",
	P.STATUS_EM_APROVACAO: "Em aprovação",
	P.STATUS_APROVADO: "Aprovado",
	P.STATUS_EM_EXECUCAO: "Em execução",
	P.STATUS_CONCLUIDO: "Concluído",
	P.STATUS_CANCELADO: "Cancelado",
}

#: Colunas do quadro, na ordem do ciclo. Cancelado só entra quando a pessoa pede.
ETAPAS_DO_QUADRO = [
	P.STATUS_RASCUNHO,
	P.STATUS_EM_APROVACAO,
	P.STATUS_APROVADO,
	P.STATUS_EM_EXECUCAO,
	P.STATUS_CONCLUIDO,
]

#: Tom da etapa (par fundo/tinta do DESIGN.md). Azul fica só para ação.
TOM_DA_ETAPA = {
	P.STATUS_RASCUNHO: "neutro",
	P.STATUS_EM_APROVACAO: "ambar",
	P.STATUS_APROVADO: "verde-azulado",
	P.STATUS_EM_EXECUCAO: "verde",
	P.STATUS_CONCLUIDO: "neutro",
	P.STATUS_CANCELADO: "vermelho",
}

PAPEL_COORDENA = "coordena"
PAPEL_APADRINHA = "apadrinha"
PAPEL_APROVA = "aprova"
PAPEL_EQUIPE = "equipe"

#: Do mais forte para o mais fraco: o cartão mostra só o primeiro.
ORDEM_DOS_PAPEIS = [PAPEL_COORDENA, PAPEL_APADRINHA, PAPEL_APROVA, PAPEL_EQUIPE]


def rotulo_status(status: str | None) -> str:
	return STATUS_LABELS.get(status or "", status or "Sem status")


def url_projeto(name: str) -> str:
	return f"{P.URL_PROJETO}?projeto={quote(name or '')}"


def url_edicao(name: str | None = None) -> str:
	base = "/projetos/cadastrar_novo_projeto"
	return f"{base}?projeto={quote(name)}" if name else base


def projetos_do_usuario(user: str) -> dict[str, set[str]]:
	"""{projeto: papéis} de quem está logado, em consultas agregadas.

	A pessoa é o Associado (id@escoteiros ou e-mail) ou o Responsável (e-mail), como
	em `_is_user_involved_in_project`; vale também a linha de envolvido com o mesmo
	e-mail. Projetos antigos sem `envolvidos` contam pelos campos de coordenação e
	padrinho do próprio Projeto.
	"""
	if not user or user == "Guest":
		return {}

	associados = [row.get("name") for row in P._get_user_associados(user) if row.get("name")]
	responsaveis = [row.get("name") for row in P._get_user_responsaveis(user) if row.get("name")]

	or_filters = [["email", "=", user]]
	if associados:
		or_filters.append(["associado", "in", associados])
	if responsaveis:
		or_filters.append(["responsavel", "in", responsaveis])

	linhas = frappe.get_all(
		"Envolvido no Projeto",
		filters={"parenttype": "Projeto"},
		or_filters=or_filters,
		fields=["parent", "coordenador", "padrinho_orientador", "aprovador"],
		limit_page_length=0,
	)

	papeis: dict[str, set[str]] = {}
	for linha in linhas:
		conjunto = papeis.setdefault(linha.parent, set())
		if cint(linha.coordenador):
			conjunto.add(PAPEL_COORDENA)
		if cint(linha.padrinho_orientador):
			conjunto.add(PAPEL_APADRINHA)
		if cint(linha.aprovador):
			conjunto.add(PAPEL_APROVA)
		if not conjunto:
			conjunto.add(PAPEL_EQUIPE)

	legado_filtros = []
	if associados:
		legado_filtros += [["coordenador", "in", associados], ["padrinho_associado", "in", associados]]
	if responsaveis:
		legado_filtros.append(["padrinho_responsavel", "in", responsaveis])
	if legado_filtros:
		for projeto in frappe.get_all(
			"Projeto",
			or_filters=legado_filtros,
			fields=["name", "coordenador", "padrinho_associado", "padrinho_responsavel"],
			limit_page_length=0,
		):
			conjunto = papeis.setdefault(projeto.name, set())
			if projeto.coordenador in associados:
				conjunto.add(PAPEL_COORDENA)
			if projeto.padrinho_associado in associados or projeto.padrinho_responsavel in responsaveis:
				conjunto.add(PAPEL_APADRINHA)

	return papeis


def papel_principal(papeis: set[str] | None) -> str:
	for papel in ORDEM_DOS_PAPEIS:
		if papel in (papeis or set()):
			return papel
	return ""
