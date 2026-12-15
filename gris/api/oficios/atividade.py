"""Fatos de uma atividade do calendário para o ofício, lidos uma vez.

Cada fato é uma sugestão: os modelos põem nos próprios campos ("Quando", "Local",
"Crianças e jovens"...) e a pessoa pode trocar. O que a atividade não informa fica vazio,
nunca inventado.

Contagem: crianças e jovens (marca ``adulto`` = 0) e adultos saem dos participantes não
removidos, numa consulta agregada; sem lista, dos associados que a geração poria pelas
seções. Público: as seções viram faixas etárias (`publico`).
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, strip_html

from gris.api.oficios import publico, redacao

SEDE = "Sede"
_CEP = re.compile(r",?\s*\d{5}-?\d{3}\s*$")


def _atividade(nome: str) -> frappe._dict:
	dados = frappe.db.get_value(
		"Calendario",
		nome,
		[
			"name",
			"atividade",
			"descricao",
			"inicio",
			"termino",
			"local",
			"endereco",
			"cidade",
			"uf",
			"publico",
			"todo_o_grupo",
			"abertura_geral",
			"sem_atividade",
			"responsaveis_participam",
			"tem_participantes",
		],
		as_dict=True,
	)
	if not dados:
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	return dados


# ------------------------------------------------------------------ contagem


def contar_pela_lista(nome: str) -> dict:
	"""Crianças e jovens (marca `adulto` = 0) e total dos participantes não removidos."""
	linha = frappe.db.sql(
		"""
		SELECT COUNT(*) AS total, COALESCE(SUM(adulto = 0), 0) AS criancas
		FROM `tabParticipante da Atividade`
		WHERE atividade = %(atividade)s AND removido = 0
		""",
		{"atividade": nome},
		as_dict=True,
	)[0]
	total, criancas = cint(linha.total), cint(linha.criancas)
	return {"criancas": criancas, "adultos": total - criancas, "total": total}


def contar_pelas_secoes(atividade: frappe._dict) -> dict:
	"""Os associados que a geração da lista poria, sem gravar nada."""
	from gris.api.atividades.participantes import _esperados

	_secoes, esperados = _esperados(atividade)
	adultos = sum(1 for p in esperados if cint(p.get("adulto")))
	return {"criancas": len(esperados) - adultos, "adultos": adultos, "total": len(esperados)}


def contagem(atividade: frappe._dict) -> dict:
	"""Pela lista de participantes, se houver alguém nela; senão, pelas seções."""
	from gris.api.atividades.seguranca import usa_lista

	if usa_lista(atividade):
		pela_lista = contar_pela_lista(atividade.name)
		if pela_lista["total"]:
			return {**pela_lista, "fonte": "participantes"}
	return {**contar_pelas_secoes(atividade), "fonte": "secoes"}


# ------------------------------------------------------------------ fatos


def _ramos(atividade: frappe._dict) -> tuple[list[str], bool]:
	from gris.api.atividades.participantes import DIRETORIA, PUBLICO_ADULTOS, secoes_elegiveis
	from gris.api.calendario.atividades import catalogo_de_secoes

	if cstr(atividade.publico) == PUBLICO_ADULTOS:
		return [], True
	catalogo = catalogo_de_secoes()
	if cint(atividade.todo_o_grupo) or cint(atividade.abertura_geral):
		secoes = [c["secao"] for c in catalogo if c["secao"] != DIRETORIA]
	else:
		secoes = secoes_elegiveis(atividade.name)
	return publico.ramos_das_secoes(secoes, catalogo)


def _local(atividade: frappe._dict, uel: dict) -> str:
	"""'Museu do Ipiranga, R. dos Patriotas, 100 - Ipiranga, São Paulo - SP' (sem o CEP)."""
	nome = redacao.linha(atividade.local)
	endereco = _CEP.sub("", redacao.linha(atividade.endereco))
	if nome.lower() == SEDE.lower():
		nome = "nossa sede"
		if not endereco:
			endereco = ", ".join(p for p in (uel.get("endereco"), uel.get("cidade_uf")) if p)
	if not endereco and atividade.cidade:
		endereco = " \u2013 ".join(
			p for p in (redacao.linha(atividade.cidade), redacao.linha(atividade.uf)) if p
		)
	if nome and endereco and endereco.lower().startswith(nome.lower()):
		return endereco
	return ", ".join(p for p in (nome, endereco) if p)


def _responsavel(nome: str) -> str:
	"""'Marina Lopes, telefone (11) 99999-0000': primeiro coordenador da atividade."""
	from gris.api.atividades.seguranca import telefone_legivel

	coordenador = frappe.get_all(
		"Calendario Coordenador",
		filters={"parenttype": "Calendario", "parent": nome},
		fields=["associado", "nome"],
		order_by="idx asc",
		limit=1,
	)
	if not coordenador:
		return ""
	c = coordenador[0]
	a = (
		frappe.db.get_value("Associado", c.associado, ["nome_completo", "telefone"], as_dict=True)
		if c.associado
		else None
	)
	quem = redacao.linha((a and a.nome_completo) or c.nome)
	telefone = telefone_legivel(a.telefone) if a and a.telefone else ""
	if quem and telefone:
		return f"{quem}, telefone {telefone}"
	return quem


def fatos(nome: str, uel: dict) -> dict:
	"""Os fatos da atividade que os modelos podem usar, como texto pronto para o campo."""
	atv = _atividade(nome)
	conta = contagem(atv)
	ramos, _secao_de_adultos = _ramos(atv)
	inicio = get_datetime(atv.inicio) if atv.inicio else None
	termino = get_datetime(atv.termino) if atv.termino else inicio
	descricao = redacao.linha(strip_html(cstr(atv.descricao)))
	return {
		"name": atv.name,
		"atividade": redacao.linha(atv.atividade),
		"descricao": descricao[:600],
		"quando": redacao.quando(inicio, termino) if inicio else "",
		"data": cstr(inicio.date()) if inicio else "",
		"data_fim": cstr(termino.date()) if termino else "",
		"hora_inicio": "" if not inicio or redacao.dia_inteiro(inicio, termino) else inicio.strftime("%H:%M"),
		"hora_fim": "" if not termino or redacao.dia_inteiro(inicio, termino) else termino.strftime("%H:%M"),
		"local": _local(atv, uel),
		"qtd_jovens": str(conta["criancas"]) if conta["criancas"] else "",
		"qtd_adultos": str(conta["adultos"]) if conta["adultos"] else "",
		"qtd_total": str(conta["total"]) if conta["total"] else "",
		"publico": publico.descricao_do_publico(ramos),
		"responsavel": _responsavel(atv.name),
		"fonte_da_contagem": conta["fonte"],
	}


def texto_da_contagem(fonte: str) -> str:
	if fonte == "participantes":
		return "Quantidades pela lista de participantes da atividade."
	return "Sem lista de participantes: quantidades pelos associados ativos das seções."
