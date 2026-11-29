from __future__ import annotations

import frappe

# As contribuições do mês seguinte passaram a ser criadas a partir do dia 20 do mês
# anterior. O campo novo nasce vazio na configuração; grava o padrão para que a tela
# mostre o que o job já faz. Quem já gravou um valor (inclusive 0) não é tocado.
DOCTYPE = "Configuracoes Contribuicao Mensal"
CAMPO = "dia_geracao_antecipada"
PADRAO = 20


def execute():
	if frappe.db.get_singles_dict(DOCTYPE).get(CAMPO) in (None, ""):
		frappe.db.set_single_value(DOCTYPE, CAMPO, PADRAO)
