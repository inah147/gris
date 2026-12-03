# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Apuração da contribuição mensal no formato das páginas do portal.

O responsável (`/responsavel/contribuicoes`) e o próprio beneficiário
(`/meu_painel/contribuicao`) veem o mesmo cartão: a apuração mês a mês de
`pagamentos_contribuicao`, o que está em aberto e o botão de pagar. O que muda entre
as duas páginas é só quem entra na lista — o recorte é problema de cada página.
"""

from __future__ import annotations

from gris.api.financeiro.contribuicao_token import url_publica
from gris.api.financeiro.pagamentos_contribuicao import (
	STATUS_ATRASADO,
	STATUS_NAO_GERADO,
	apurar_associados,
	competencias_pendentes,
)

# Janelas de apuração oferecidas no filtro das páginas.
OPCOES_PERIODO = [
	{"label": "Últimos 6 meses", "value": "6"},
	{"label": "Últimos 12 meses", "value": "12"},
	{"label": "Últimos 24 meses", "value": "24"},
]


def preparar_apuracao_para_portal(apuracao: dict) -> dict:
	"""Acrescenta à apuração de um associado o que o cartão do portal mostra."""
	pendentes = competencias_pendentes(apuracao)
	apuracao["pendentes"] = pendentes
	apuracao["total_pendente"] = round(sum(p["valor"] for p in pendentes), 2)
	apuracao["meses_em_atraso"] = len([p for p in pendentes if p["status"] == STATUS_ATRASADO])
	# O pagamento passa pela página pública do GRIS, não pelo link da InfinitePay.
	apuracao["link_pagamento"] = url_publica(apuracao["id"]) if pendentes else None
	# O mês a mês fica do mais recente para o mais antigo, sem os meses que ainda
	# não foram gerados: o que interessa a quem paga é o mês corrente.
	apuracao["linhas_recentes"] = [
		linha for linha in reversed(apuracao["linhas"]) if linha["status"] != STATUS_NAO_GERADO
	]
	return apuracao


def contexto_de_contribuicoes(context, associados: list[str], meses) -> list[dict]:
	"""Apura os associados e preenche o contexto comum às páginas de contribuição."""
	context.meses_selecionado = str(meses)
	context.opcoes_periodo = OPCOES_PERIODO

	# O mês seguinte já gerado aparece aqui como no link da família.
	apuracoes = apurar_associados(associados, meses, incluir_mes_seguinte=True) if associados else []
	for apuracao in apuracoes:
		preparar_apuracao_para_portal(apuracao)

	context.beneficiarios = apuracoes
	context.total_pendente = round(sum(a["total_pendente"] for a in apuracoes), 2)
	context.em_dia = all(a["situacao"] != STATUS_ATRASADO for a in apuracoes)
	return apuracoes
