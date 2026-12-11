"""Leitura do calendário para quem consome atividades por período e por seção.

Uma atividade é um documento `Calendario` com as seções em `Calendario Secao` (ou
`todo_o_grupo`). Aqui ficam as duas consultas agregadas (atividades e linhas-seção) que
painel inicial, recepção e a página do calendário compartilham, para nenhum deles cair
em N+1 nem repetir a regra de "todo o grupo".
"""

from __future__ import annotations

import frappe
from frappe.utils import cint, getdate

CAMPOS_DA_ATIVIDADE = (
	"name",
	"atividade",
	"inicio",
	"termino",
	"local",
	"nivel",
	"publico",
	"sem_atividade",
	"abertura_geral",
	"todo_o_grupo",
	"todo_grupo_recebe_visita",
	"modified",
)


def atividades_no_periodo(inicio, fim, limite: int | None = None) -> list[frappe._dict]:
	"""Atividades que cobrem qualquer parte de [inicio, fim], comparando por dia.

	`inicio`/`termino` são Datetime: os limites viram começo e fim do dia, senão a atividade
	que começa às 08:00 do último dia fica de fora. Cada atividade volta com `secoes`
	(lista de `{secao, permite_visita}` na ordem do formulário) e `nomes_secoes`.
	"""
	atividades = frappe.get_all(
		"Calendario",
		filters={
			"inicio": ["<=", f"{getdate(fim)} 23:59:59"],
			"termino": [">=", f"{getdate(inicio)} 00:00:00"],
		},
		fields=list(CAMPOS_DA_ATIVIDADE),
		order_by="inicio asc",
		limit_page_length=limite or 0,
	)
	anexar_secoes(atividades)
	return atividades


def anexar_secoes(atividades: list) -> list:
	"""Preenche `secoes` e `nomes_secoes` de cada atividade com uma consulta só."""
	if not atividades:
		return atividades

	por_atividade: dict[str, list] = {}
	for linha in frappe.get_all(
		"Calendario Secao",
		filters={"parenttype": "Calendario", "parent": ["in", [a.name for a in atividades]]},
		fields=["parent", "secao", "permite_visita_novos_associados"],
		order_by="idx asc",
	):
		por_atividade.setdefault(linha.parent, []).append(
			frappe._dict(secao=linha.secao, permite_visita=cint(linha.permite_visita_novos_associados))
		)

	for atividade in atividades:
		atividade.todo_o_grupo = cint(atividade.get("todo_o_grupo") or atividade.get("abertura_geral"))
		atividade.secoes = [] if atividade.todo_o_grupo else por_atividade.get(atividade.name, [])
		atividade.nomes_secoes = [s.secao for s in atividade.secoes]
	return atividades


def diz_respeito(atividade, secoes: set[str]) -> bool:
	"""A atividade envolve alguma das seções (ou é do grupo todo)."""
	return bool(atividade.todo_o_grupo or set(atividade.nomes_secoes) & secoes)


def linhas_por_secao(atividades: list) -> list[frappe._dict]:
	"""Uma linha por seção participante, no formato antigo (`secao`, `permite_visita_novos_associados`).

	Atividade do grupo todo vira uma linha com `secao=None` e `todo_o_grupo=1`: quem
	consome decide se isso vale para todas as seções.
	"""
	linhas = []
	for atividade in atividades:
		base = {k: atividade.get(k) for k in CAMPOS_DA_ATIVIDADE}
		if atividade.todo_o_grupo:
			visita = 0 if cint(atividade.abertura_geral) else cint(atividade.get("todo_grupo_recebe_visita"))
			linhas.append(
				frappe._dict(base, secao=None, permite_visita_novos_associados=visita, todo_o_grupo=1)
			)
			continue
		for s in atividade.secoes:
			linhas.append(
				frappe._dict(
					base, secao=s.secao, permite_visita_novos_associados=s.permite_visita, todo_o_grupo=0
				)
			)
	return linhas
