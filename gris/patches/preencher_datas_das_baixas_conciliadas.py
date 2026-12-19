"""Preenche as datas das baixas de cobrança já conciliadas com a venda importada.

A baixa (`COBIP-…`) nasce sem `data_deposito` e sem `timestamp_transacao`, que é por onde
os painéis e relatórios acham a transação. Antes de a conciliação repassar as datas, a
venda saía dos totais e a baixa não aparecia em período nenhum. Idempotente: só preenche
data vazia.
"""

import frappe

from gris.api.financeiro.cobranca_contribuicao import PREFIXO_ID_TRANSACAO
from gris.api.financeiro.conciliacao import (
	CAMPOS_DATA_HERDAVEIS,
	herdar_datas_do_par,
	repassar_depositos_liquidados,
)


def execute():
	baixas = frappe.get_all(
		"Transacao Extrato Geral",
		filters={
			"id": ["like", f"{PREFIXO_ID_TRANSACAO}%"],
			"status_conciliacao": "Conciliada",
			"excluir_do_total": 0,
			"transacao_conciliada": ["is", "set"],
		},
		fields=["name", "transacao_conciliada"],
	)
	vendas = {
		v.name: v
		for v in frappe.get_all(
			"Transacao Extrato Geral",
			filters={"name": ["in", [b.transacao_conciliada for b in baixas]]},
			fields=["name", *CAMPOS_DATA_HERDAVEIS],
		)
	}
	preenchidas = sum(
		herdar_datas_do_par(baixa.name, vendas[baixa.transacao_conciliada], update_modified=False)
		for baixa in baixas
		if baixa.transacao_conciliada in vendas
	)
	liquidadas = repassar_depositos_liquidados()
	print(f"Baixas conciliadas: {preenchidas} com data preenchida, {liquidadas} com data de depósito nova.")
